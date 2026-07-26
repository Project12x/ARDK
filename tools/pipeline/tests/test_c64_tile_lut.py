"""Focused synthetic coverage for deterministic C64 role-aware tile LUTs."""

from pathlib import Path
import sys

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from pipeline.c64_screen_bakeoff import C64RolePattern
from pipeline.c64_tile_lut import (
    C64_TILE_LUT_CHARSET_BYTES,
    C64_TILE_LUT_ENTRIES_PER_PROFILE,
    C64TileLutError,
    C64TileLutKey,
    C64TileLutProfile,
    C64TileLutSample,
    C64TileLutVariant,
    build_c64_tile_lut,
    sha256_bytes,
)
from pipeline.palette_converter import C64_PALETTE_COLODORE


def _source(color: int = 5) -> Image.Image:
    return Image.new("RGB", (8, 8), C64_PALETTE_COLODORE[color])


def _solid_roles(role: int = 0) -> Image.Image:
    return Image.new("L", (8, 8), role)


def _profile(profile_id: str) -> C64TileLutProfile:
    """Return four visibly distinct, fixed-global synthetic role variants."""
    variants = (
        C64TileLutVariant({0: C64RolePattern.solid(5), 1: C64RolePattern.solid(8)}),
        C64TileLutVariant({0: C64RolePattern.solid(8), 1: C64RolePattern.solid(5)}),
        C64TileLutVariant({0: C64RolePattern.solid(5), 1: C64RolePattern.solid(1)}),
        C64TileLutVariant({0: C64RolePattern.solid(1), 1: C64RolePattern.solid(8)}),
    )
    return C64TileLutProfile(
        profile_id=profile_id,
        background=0,
        shared_colors=(8, 5),
        variants=variants,
        local_candidates=(1, 6),
    )


def _coded_role_map(value: int) -> Image.Image:
    """Encode a synthetic four-color logical-pixel pattern into paired roles."""
    image = Image.new("L", (8, 8), 0)
    pixels = image.load()
    for logical_index in range(32):
        code = (value >> (logical_index * 2)) & 0x03
        y, logical_x = divmod(logical_index, 4)
        pixels[logical_x * 2, y] = code
        pixels[logical_x * 2 + 1, y] = code
    return image


def _code_profile() -> C64TileLutProfile:
    variant = C64TileLutVariant(
        {
            0: C64RolePattern.solid(0),
            1: C64RolePattern.solid(5),
            2: C64RolePattern.solid(8),
            3: C64RolePattern.solid(1),
        }
    )
    return C64TileLutProfile(
        profile_id="codes",
        background=0,
        shared_colors=(5, 8),
        variants=(variant, variant, variant, variant),
        local_candidates=(1,),
    )


def _coded_sample(attribute_role: int, tile_id: int, pattern: int) -> C64TileLutSample:
    return C64TileLutSample(
        C64TileLutKey("codes", attribute_role, tile_id),
        _source(0),
        _coded_role_map(pattern),
    )


def test_tile_lut_is_order_independent_fixed_stride_and_hashable():
    alpha = _profile("alpha")
    zeta = _profile("zeta")
    alpha_a = C64TileLutSample(C64TileLutKey("alpha", 0, 1), _source(5), _solid_roles(0))
    alpha_b = C64TileLutSample(C64TileLutKey("alpha", 1, 2), _source(8), _solid_roles(0))
    zeta_a = C64TileLutSample(C64TileLutKey("zeta", 0, 0), _source(5), _solid_roles(0))

    first = build_c64_tile_lut((zeta, alpha), (zeta_a, alpha_b, alpha_a, alpha_a))
    second = build_c64_tile_lut((alpha, zeta), (alpha_a, zeta_a, alpha_b))

    assert first == second
    assert first.sample_count == 3
    assert first.mapped_entry_count == 3
    assert [descriptor.profile_id for descriptor in first.profiles] == ["alpha", "zeta"]
    assert first.profile_descriptor_table == bytes((0, 5, 8, 0, 5, 8))
    assert len(first.charset) == C64_TILE_LUT_CHARSET_BYTES
    assert first.charset[first.character_count * 8:] == bytes(
        C64_TILE_LUT_CHARSET_BYTES - first.character_count * 8
    )
    assert len(first.character_lut) == 2 * C64_TILE_LUT_ENTRIES_PER_PROFILE
    assert len(first.color_lut) == len(first.character_lut)
    assert len(first.validity_lut) == len(first.character_lut)

    alpha_offset = 0
    zeta_offset = C64_TILE_LUT_ENTRIES_PER_PROFILE
    assert first.validity_lut[alpha_offset + 1] == 1
    assert first.validity_lut[alpha_offset + 256 + 2] == 1
    assert first.validity_lut[zeta_offset] == 1
    assert first.validity_lut[alpha_offset] == 0
    for offset in (alpha_offset + 1, alpha_offset + 256 + 2, zeta_offset):
        assert 0x08 <= first.color_lut[offset] <= 0x0F
        assert first.character_lut[offset] < first.character_count

    assert first.metadata["artifacts"]["charset.bin"]["sha256"] == sha256_bytes(first.charset)
    assert first.artifact_hashes["metadata.json"] == sha256_bytes(
        first.metadata_json.encode("utf-8")
    )
    assert ":\\" not in first.metadata_json
    assert set(first.artifacts("synthetic")) == {
        "synthetic.charset.bin",
        "synthetic.characters.lut.bin",
        "synthetic.colors.lut.bin",
        "synthetic.validity.lut.bin",
        "synthetic.profiles.bin",
        "synthetic.metadata.json",
    }


def test_tile_lut_rejects_conflicting_duplicate_keys_but_accepts_identical_samples():
    profile = _profile("only")
    first = C64TileLutSample(C64TileLutKey("only", 0, 7), _source(5), _solid_roles(0))
    identical = C64TileLutSample(C64TileLutKey("only", 0, 7), _source(5), _solid_roles(0))
    conflict = C64TileLutSample(C64TileLutKey("only", 0, 7), _source(8), _solid_roles(0))

    bundle = build_c64_tile_lut((profile,), (first, identical))
    assert bundle.sample_count == 1
    assert bundle.validity_lut[7] == 1

    with pytest.raises(C64TileLutError, match="conflicting duplicate tile sample"):
        build_c64_tile_lut((profile,), (first, conflict))


def test_tile_lut_can_mix_exact_hires_glyphs_with_multicolor_tiles():
    profile = _profile("mixed")
    roles = Image.new("L", (8, 8), 0)
    pixels = roles.load()
    for x, y in ((3, 0), (4, 0), (2, 1), (5, 1), (1, 2), (6, 2)):
        pixels[x, y] = 3
    hires = C64TileLutSample(
        C64TileLutKey("mixed", 0, 1),
        _source(1),
        roles,
        target_mode="hires",
        hires_color=1,
    )
    multicolor = C64TileLutSample(
        C64TileLutKey("mixed", 0, 2),
        _source(5),
        _solid_roles(0),
    )

    bundle = build_c64_tile_lut((profile,), (hires, multicolor))

    hires_index = bundle.character_lut[1]
    assert bundle.charset[hires_index * 8 : hires_index * 8 + 8] == bytes(
        (0x18, 0x24, 0x42, 0, 0, 0, 0, 0)
    )
    assert bundle.color_lut[1] == 1
    assert 0x08 <= bundle.color_lut[2] <= 0x0F


def test_tile_lut_uses_the_full_256_character_vic_ii_budget_not_a_legacy_64_cap():
    profile = _code_profile()
    samples = [_coded_sample(0, tile_id, tile_id) for tile_id in range(65)]

    bundle = build_c64_tile_lut((profile,), samples)

    assert bundle.character_count == 65
    assert all(bundle.validity_lut[tile_id] == 1 for tile_id in range(65))
    assert len(bundle.charset) == 2048


def test_tile_lut_rejects_more_than_256_unique_vic_ii_characters():
    profile = _code_profile()
    samples = [_coded_sample(0, tile_id, tile_id) for tile_id in range(256)]
    samples.append(_coded_sample(1, 0, 256))

    with pytest.raises(C64TileLutError, match="requires 257 unique characters"):
        build_c64_tile_lut((profile,), samples)


def test_tile_lut_validates_abi_key_ranges_and_profile_variant_count():
    with pytest.raises(C64TileLutError, match="attribute_role"):
        C64TileLutKey("profile", 4, 0)
    with pytest.raises(C64TileLutError, match="tile_id"):
        C64TileLutKey("profile", 0, 256)
    with pytest.raises(C64TileLutError, match="exactly 4"):
        C64TileLutProfile(
            profile_id="profile",
            background=0,
            shared_colors=(5, 8),
            variants=(C64TileLutVariant({0: C64RolePattern.solid(5)}),),
        )


def test_pipeline_package_exports_the_tile_lut_public_api():
    from pipeline import C64TileLutBundle, build_c64_tile_lut as exported_builder

    assert C64TileLutBundle.__name__ == "C64TileLutBundle"
    assert exported_builder is build_c64_tile_lut
