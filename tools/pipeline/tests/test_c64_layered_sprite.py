"""Exact, source-blind NES 2bpp to layered C64 hires sprite coverage."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from pipeline.c64_export import decode_hires_sprite, encode_hires_sprite
from pipeline.c64_layered_sprite import (
    MANIFEST_SCHEMA,
    MANIFEST_SCHEMA_V3,
    LayeredSpriteError,
    LayeredSpriteLimits,
    assemble_16x16_frame,
    assemble_nes_8x16_oam_records,
    assemble_nes_frame,
    c64_sprite_pointer,
    convert_nes_to_c64_layered,
    convert_pinned_files,
    decode_nes_2bpp_tile,
    decode_nes_2bpp_tiles,
    normalize_nes_ppu_tile_ids,
    reconstruct_indexed_frame,
    sha256_bytes,
    split_indexed_frame,
    write_bundle,
)


def test_nes_ppu_tile_ids_normalize_against_transferred_pattern_base():
    assert normalize_nes_ppu_tile_ids([0x9E, 0xA0, 0xB4], pattern_base=0x8E, pattern_byte_length=1824) == (16, 18, 38)


@pytest.mark.parametrize(
    ("tile_ids", "base", "length", "message"),
    [([0x8D], 0x8E, 16, "outside"), ([0x8E], 0x8E, 17, "multiple"), ([0x100], 0x8E, 16, "8-bit")],
)
def test_nes_ppu_tile_normalization_rejects_invalid_address_spaces(tile_ids, base, length, message):
    with pytest.raises(LayeredSpriteError, match=message):
        normalize_nes_ppu_tile_ids(tile_ids, pattern_base=base, pattern_byte_length=length)


def _encode_nes_tile(pixels: list[int]) -> bytes:
    assert len(pixels) == 64
    low = bytearray(8)
    high = bytearray(8)
    for y in range(8):
        for x in range(8):
            value = pixels[y * 8 + x]
            low[y] |= (value & 1) << (7 - x)
            high[y] |= ((value >> 1) & 1) << (7 - x)
    return bytes(low + high)


def _synthetic_source() -> bytes:
    tiles = []
    for phase in range(4):
        tiles.append([(x + y * 2 + phase) % 4 for y in range(8) for x in range(8)])
    return b"".join(_encode_nes_tile(tile) for tile in tiles)


def _manifest(source_data: bytes, frame_count: int = 8) -> dict:
    allocation_end = 0x5800 + frame_count * 3 * 64 - 1
    arrangements = (
        [0, 1, 2, 3], [1, 0, 3, 2], [2, 3, 0, 1], [3, 2, 1, 0],
    )
    frames = [
        {
            "name": f"frame_{index:02d}",
            "tiles": list(arrangements[index % len(arrangements)]),
            "flip_horizontal": bool(index % 2),
        }
        for index in range(frame_count)
    ]
    decoded = decode_nes_2bpp_tiles(source_data)
    for frame in frames:
        indexed = assemble_16x16_frame(
            decoded,
            frame["tiles"],
            flip_horizontal=frame["flip_horizontal"],
        )
        frame["indexed_sha256"] = sha256_bytes(bytes(indexed))

    return {
        "schema": MANIFEST_SCHEMA,
        "asset": "synthetic_actor",
        "source": {"format": "nes-2bpp", "sha256": sha256_bytes(source_data)},
        "requirements": {"exact_frame_count": frame_count},
        "conversion": {
            "tile_width": 8,
            "tile_height": 8,
            "frame_width": 16,
            "frame_height": 16,
            "transparent_index": 0,
            "opaque_indices": [1, 2, 3],
            "bit_order": "msb-left",
            "plane_order": "low-then-high",
            "resize": False,
            "dither": False,
            "merge_colors": False,
            "sprite_mode": "hires",
            "placement": "top-left",
            "padding": "transparent",
        },
        "frames": frames,
        "palette": {
            "converter": "ardk-palette-converter",
            "source_format": "nes",
            "target_format": "c64",
            "c64_palette": "vice-3.10-colodore-pal",
            "variants": {
                "variant_a": {
                    "source_values": [0x16, 0x27, 0x30],
                    "target_values": [0x02, 0x08, 0x01],
                },
                "variant_b": {
                    "source_values": [0x11, 0x1A, 0x20],
                    "target_values": [0x0E, 0x05, 0x01],
                },
            },
        },
        "target": {
            "vic_bank_start": "$4000",
            "reservation_start": "$5800",
            "reservation_end": "$67FF",
            "allocation_start": "$5800",
            "allocation_end": f"${allocation_end:04X}",
            "ca65_segment": "SPRITES",
        },
    }


def _write_inputs(tmp_path: Path, *, yaml_manifest: bool = False) -> tuple[Path, Path, str]:
    source_data = _synthetic_source()
    source_path = tmp_path / "synthetic.chr"
    source_path.write_bytes(source_data)
    manifest = _manifest(source_data)
    if yaml_manifest:
        yaml = pytest.importorskip("yaml")
        manifest_path = tmp_path / "synthetic.yaml"
        manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=True), encoding="utf-8")
    else:
        manifest_path = tmp_path / "synthetic.json"
        manifest_path.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    manifest_hash = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    return source_path, manifest_path, manifest_hash


def _write_raw_manifest(
    tmp_path: Path,
    manifest_text: str,
    *,
    suffix: str,
) -> tuple[Path, Path, str]:
    source_path = tmp_path / "synthetic.chr"
    source_path.write_bytes(_synthetic_source())
    manifest_path = tmp_path / f"synthetic{suffix}"
    manifest_path.write_text(manifest_text, encoding="utf-8")
    return source_path, manifest_path, sha256_bytes(manifest_path.read_bytes())


def test_nes_2bpp_decoder_uses_low_then_high_planes_and_bit_seven_at_left():
    data = bytes((0x81, 0, 0, 0, 0, 0, 0, 0, 0x42, 0, 0, 0, 0, 0, 0, 0))
    pixels = decode_nes_2bpp_tile(data)
    assert pixels[:8] == (1, 2, 0, 0, 0, 0, 2, 1)
    assert pixels[8:] == (0,) * 56


@pytest.mark.parametrize("data", [b"", bytes(15), bytes(17)])
def test_nes_2bpp_decoder_rejects_partial_or_empty_extracts(data):
    with pytest.raises(LayeredSpriteError, match="empty|multiple"):
        decode_nes_2bpp_tiles(data)


def test_four_tile_assembly_is_row_major_and_horizontal_flip_is_whole_frame():
    decoded = tuple(tuple([value] * 64) for value in range(4))
    normal = assemble_16x16_frame(decoded, [0, 1, 2, 3])
    flipped = assemble_16x16_frame(decoded, [0, 1, 2, 3], flip_horizontal=True)
    assert normal[:16] == (0,) * 8 + (1,) * 8
    assert normal[-16:] == (2,) * 8 + (3,) * 8
    assert flipped[:16] == (1,) * 8 + (0,) * 8
    assert flipped[-16:] == (3,) * 8 + (2,) * 8


def test_two_tile_16x8_frame_preserves_geometry_and_requires_transparent_c64_padding():
    decoded = tuple(tuple([value] * 64) for value in range(4))
    normal = assemble_nes_frame(decoded, [1, 2], frame_height=8)
    flipped = assemble_nes_frame(decoded, [1, 2], frame_height=8, flip_horizontal=True)
    assert normal == (1,) * 8 + (2,) * 8 + (1,) * 8 + (2,) * 8 + (1,) * 8 + (2,) * 8 + (1,) * 8 + (2,) * 8 + (1,) * 8 + (2,) * 8 + (1,) * 8 + (2,) * 8 + (1,) * 8 + (2,) * 8 + (1,) * 8 + (2,) * 8
    assert flipped[:16] == (2,) * 8 + (1,) * 8
    uses_all_colours = tuple((x % 3) + 1 for _ in range(8) for x in range(16))
    masks = split_indexed_frame(uses_all_colours, 0, [1, 2, 3], frame_height=8)
    blocks = tuple(encode_hires_sprite(mask) for mask in masks)
    assert reconstruct_indexed_frame(blocks, 0, [1, 2, 3], frame_height=8) == uses_all_colours
    assert all(not pixel for mask in masks for pixel in mask[8 * 24:])


def test_sparse_narrow_8x8_frame_uses_only_present_source_layers_at_exact_width():
    indexed = tuple(
        0 if x < 2 else 2 if x < 5 else 3
        for _y in range(8)
        for x in range(8)
    )
    masks = split_indexed_frame(
        indexed,
        0,
        [2, 3],
        frame_width=8,
        frame_height=8,
    )
    blocks = tuple(encode_hires_sprite(mask) for mask in masks)

    assert len(blocks) == 2
    assert reconstruct_indexed_frame(
        blocks,
        0,
        [2, 3],
        frame_width=8,
        frame_height=8,
    ) == indexed
    assert all(
        not pixel
        for mask in masks
        for y in range(21)
        for pixel in mask[y * 24 + 8:(y + 1) * 24]
    )


def test_nes_8x16_oam_records_apply_record_and_whole_object_flips_in_source_order():
    decoded = []
    for tile_index in range(4):
        decoded.append(tuple((tile_index * 2 + (x >= 4)) & 3 for _y in range(8) for x in range(8)))

    normal = assemble_nes_8x16_oam_records(decoded, [0, 2])
    mirrored = assemble_nes_8x16_oam_records(
        decoded,
        [0, 0],
        record_flip_horizontal=[False, True],
    )
    whole_flipped = assemble_nes_8x16_oam_records(decoded, [0, 2], flip_horizontal=True, flip_vertical=True)

    assert normal[:16] == (0,) * 4 + (1,) * 4 + (0,) * 4 + (1,) * 4
    assert normal[-16:] == (2,) * 4 + (3,) * 4 + (2,) * 4 + (3,) * 4
    assert mirrored[:16] == (0,) * 4 + (1,) * 8 + (0,) * 4
    assert whole_flipped[:16] == tuple(reversed(normal[-16:]))


@pytest.mark.parametrize(
    "kwargs,message",
    [
        ({"top_tile_indices": []}, "one or two"),
        ({"top_tile_indices": [0], "record_flip_horizontal": [False, True]}, "one boolean"),
        ({"top_tile_indices": [3]}, "outside the decoded"),
    ],
)
def test_nes_8x16_oam_records_reject_invalid_record_layout(kwargs, message):
    decoded = tuple(tuple([index] * 64) for index in range(4))
    with pytest.raises(LayeredSpriteError, match=message):
        assemble_nes_8x16_oam_records(decoded, **kwargs)


def test_v3_manifest_allows_16x8_frames_while_v2_remains_fixed_to_16x16():
    source_data = _synthetic_source()
    manifest = _manifest(source_data, frame_count=1)
    manifest["schema"] = MANIFEST_SCHEMA_V3
    manifest["conversion"]["frame_height"] = 8
    manifest["frames"][0]["tiles"] = [0, 1]
    indexed = assemble_nes_frame(decode_nes_2bpp_tiles(source_data), [0, 1], frame_height=8)
    manifest["frames"][0]["indexed_sha256"] = sha256_bytes(bytes(indexed))
    manifest["target"]["allocation_end"] = "$58BF"
    bundle = convert_nes_to_c64_layered(source_data, manifest, manifest_sha256="00" * 32)
    assert json.loads(bundle.metadata_json)["indexed_format"]["frame_height"] == 8
    manifest["schema"] = MANIFEST_SCHEMA
    with pytest.raises(LayeredSpriteError, match="frame_height"):
        convert_nes_to_c64_layered(source_data, manifest, manifest_sha256="00" * 32)


def test_hires_sprite_encoder_packs_leftmost_bit_and_zero_padding_byte():
    pixels = [0] * (24 * 21)
    pixels[0] = 1
    pixels[7] = 1
    pixels[8] = 1
    pixels[23] = 1
    block = encode_hires_sprite(pixels)
    assert len(block) == 64
    assert block[:3] == bytes((0x81, 0x80, 0x01))
    assert block[-1] == 0
    assert decode_hires_sprite(block) == tuple(pixels)


def test_hires_sprite_decoder_rejects_wrong_size_and_nonzero_padding():
    with pytest.raises(ValueError, match="64 bytes"):
        decode_hires_sprite(bytes(63))
    invalid = bytearray(64)
    invalid[-1] = 1
    with pytest.raises(ValueError, match="padding byte"):
        decode_hires_sprite(invalid)


def test_plane_split_is_disjoint_top_left_padded_and_reconstructs_exactly():
    indexed = assemble_16x16_frame(decode_nes_2bpp_tiles(_synthetic_source()), [0, 1, 2, 3])
    masks = split_indexed_frame(indexed, 0, [1, 2, 3])
    assert all(sum(mask[offset] for mask in masks) <= 1 for offset in range(24 * 21))
    for y in range(21):
        for x in range(24):
            if x >= 16 or y >= 16:
                assert all(mask[y * 24 + x] == 0 for mask in masks)
    blocks = tuple(encode_hires_sprite(mask) for mask in masks)
    assert reconstruct_indexed_frame(blocks, 0, [1, 2, 3]) == indexed


def test_plane_split_rejects_declared_but_absent_opaque_index():
    indexed = [0] * 256
    indexed[0] = 1
    indexed[1] = 2
    with pytest.raises(LayeredSpriteError, match="exactly the declared"):
        split_indexed_frame(indexed, 0, [1, 2, 3])


def test_reconstruction_rejects_overlapping_planes():
    occupied = bytes((0x80,)) + bytes(63)
    with pytest.raises(LayeredSpriteError, match="overlap"):
        reconstruct_indexed_frame((occupied, occupied, bytes(64)), 0, [1, 2, 3])


def test_reconstruction_rejects_nontransparent_shape_padding():
    invalid = bytearray(64)
    invalid[2] = 0x80  # x=16, y=0
    with pytest.raises(LayeredSpriteError, match="padding must be transparent"):
        reconstruct_indexed_frame((bytes(invalid), bytes(64), bytes(64)), 0, [1, 2, 3])


def test_c64_pointer_calculation_enforces_alignment_and_vic_bank():
    assert c64_sprite_pointer(0x5800, 0x4000) == 0x60
    assert c64_sprite_pointer(0x67C0, 0x4000) == 0x9F
    with pytest.raises(LayeredSpriteError, match="aligned"):
        c64_sprite_pointer(0x5801, 0x4000)
    with pytest.raises(LayeredSpriteError, match="outside VIC bank"):
        c64_sprite_pointer(0x4000, 0x0000)


def test_full_eight_frame_conversion_emits_24_verified_blocks_and_metadata():
    source = _synthetic_source()
    bundle = convert_nes_to_c64_layered(source, _manifest(source), manifest_sha256="a" * 64)
    assert len(bundle.frames) == 8
    assert len(bundle.binary_data) == 24 * 64 == 1536
    assert bundle.frames[0].addresses == (0x5800, 0x5840, 0x5880)
    assert bundle.frames[0].pointers == (0x60, 0x61, 0x62)
    assert bundle.frames[-1].addresses[-1] == 0x5DC0
    assert bundle.frames[-1].pointers[-1] == 0x77
    assert all(block[-1] == 0 for frame in bundle.frames for block in frame.blocks)
    assert bundle.report["blocks"] == 24

    metadata = json.loads(bundle.metadata_json)
    assert metadata["target"]["allocation_end"] == 0x5DFF
    assert metadata["palette_variants"]["variant_a"]["c64_indices"] == [2, 8, 1]
    assert metadata["verification"] == {
        "exact_frame_count": 8,
        "independent_indexed_references_required": True,
        "independent_indexed_references_verified": 8,
        "verified_before_plane_split": True,
    }
    assert all(
        frame["reference_indexed_sha256"]
        == frame["assembled_indexed_sha256"]
        == frame["reconstructed_indexed_sha256"]
        and frame["independent_reference_verified"]
        for frame in metadata["frames"]
    )
    assert source.hex() not in bundle.metadata_json
    assert source.hex() not in bundle.ca65_include
    assert ".segment \"SPRITES\"" in bundle.ca65_include
    assert ".assert sprite_synthetic_actor_data = $5800" in bundle.ca65_include


def test_eight_frames_can_fill_the_upper_end_of_the_declared_reservation():
    source = _synthetic_source()
    manifest = _manifest(source)
    manifest["target"]["allocation_start"] = "$6200"
    manifest["target"]["allocation_end"] = "$67FF"
    bundle = convert_nes_to_c64_layered(source, manifest, manifest_sha256="a" * 64)
    assert bundle.frames[0].addresses[0] == 0x6200
    assert bundle.frames[0].pointers[0] == 0x88
    assert bundle.frames[-1].addresses[-1] == 0x67C0
    assert bundle.frames[-1].pointers[-1] == 0x9F


def test_conversion_and_written_artifacts_are_reproducible(tmp_path):
    source_path, manifest_path, manifest_hash = _write_inputs(tmp_path)
    first = convert_pinned_files(source_path, manifest_path, manifest_hash)
    second = convert_pinned_files(source_path, manifest_path, manifest_hash)
    assert first.binary_data == second.binary_data
    assert first.ca65_include == second.ca65_include
    assert first.metadata_json == second.metadata_json
    assert first.report == second.report

    first_paths = write_bundle(first, tmp_path / "out_a")
    second_paths = write_bundle(second, tmp_path / "out_b")
    assert first_paths.keys() == second_paths.keys()
    for artifact in first_paths:
        assert first_paths[artifact].read_bytes() == second_paths[artifact].read_bytes()


@pytest.mark.parametrize("yaml_manifest", [False, True])
def test_pinned_json_and_yaml_manifests_are_supported(tmp_path, yaml_manifest):
    source_path, manifest_path, manifest_hash = _write_inputs(
        tmp_path, yaml_manifest=yaml_manifest
    )
    bundle = convert_pinned_files(source_path, manifest_path, manifest_hash.upper())
    assert bundle.report["manifest_sha256"] == manifest_hash


def test_cli_dry_run_writes_nothing_and_never_prints_source_bytes(tmp_path):
    source_path, manifest_path, manifest_hash = _write_inputs(tmp_path)
    output_dir = tmp_path / "dry_output"
    script = Path(__file__).parents[2] / "convert_nes_c64_sprites.py"
    result = subprocess.run(
        [
            sys.executable, str(script), "--input", str(source_path), "--manifest",
            str(manifest_path), "--manifest-sha256", manifest_hash,
            "--output-dir", str(output_dir),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "DRY RUN" in result.stdout
    assert not output_dir.exists()
    assert source_path.read_bytes().hex() not in result.stdout


def test_cli_writes_all_artifacts_reproducibly(tmp_path):
    source_path, manifest_path, manifest_hash = _write_inputs(tmp_path)
    script = Path(__file__).parents[2] / "convert_nes_c64_sprites.py"
    outputs = []
    for name in ("run_a", "run_b"):
        output_dir = tmp_path / name
        result = subprocess.run(
            [
                sys.executable, str(script), "--input", str(source_path), "--manifest",
                str(manifest_path), "--manifest-sha256", manifest_hash,
                "--output-dir", str(output_dir), "--no-dry-run",
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        outputs.append(output_dir)
    for filename in (
        "synthetic_actor.sprites.bin",
        "synthetic_actor.sprites.inc",
        "synthetic_actor.sprites.metadata.json",
    ):
        assert (outputs[0] / filename).read_bytes() == (outputs[1] / filename).read_bytes()


def test_cli_applies_bounded_limit_overrides(tmp_path):
    source_path, manifest_path, manifest_hash = _write_inputs(tmp_path)
    script = Path(__file__).parents[2] / "convert_nes_c64_sprites.py"
    result = subprocess.run(
        [
            sys.executable, str(script), "--input", str(source_path), "--manifest",
            str(manifest_path), "--manifest-sha256", manifest_hash,
            "--output-dir", str(tmp_path / "out"), "--max-frames", "7",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 2
    assert "configured frame limit" in result.stderr


def test_changed_source_and_manifest_hashes_are_rejected(tmp_path):
    source_path, manifest_path, manifest_hash = _write_inputs(tmp_path)
    source_path.write_bytes(source_path.read_bytes() + bytes(16))
    with pytest.raises(LayeredSpriteError, match="source SHA-256 mismatch"):
        convert_pinned_files(source_path, manifest_path, manifest_hash)

    source_path, manifest_path, _ = _write_inputs(tmp_path)
    with pytest.raises(LayeredSpriteError, match="manifest SHA-256 mismatch"):
        convert_pinned_files(source_path, manifest_path, "0" * 64)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("resize", True, "resize"),
        ("dither", True, "dither"),
        ("merge_colors", True, "merge_colors"),
        ("sprite_mode", "multicolor", "sprite_mode"),
        ("placement", "centered", "placement"),
        ("padding", "opaque", "padding"),
    ],
)
def test_lossy_or_multicolor_conversion_policies_are_rejected(field, value, message):
    source = _synthetic_source()
    manifest = _manifest(source)
    manifest["conversion"][field] = value
    with pytest.raises(LayeredSpriteError, match=message):
        convert_nes_to_c64_layered(source, manifest, manifest_sha256="a" * 64)


def test_unknown_conversion_operations_are_rejected():
    source = _synthetic_source()
    manifest = _manifest(source)
    manifest["conversion"]["crop"] = False
    with pytest.raises(LayeredSpriteError, match="unsupported field"):
        convert_nes_to_c64_layered(source, manifest, manifest_sha256="a" * 64)


def test_palette_mapping_mismatch_and_color_merge_are_rejected():
    source = _synthetic_source()
    mismatch = _manifest(source)
    mismatch["palette"]["variants"]["variant_a"]["target_values"] = [3, 8, 1]
    with pytest.raises(LayeredSpriteError, match="declared ARDK conversion"):
        convert_nes_to_c64_layered(source, mismatch, manifest_sha256="a" * 64)

    merged = _manifest(source)
    merged["palette"]["variants"]["variant_a"] = {
        "source_values": [0x0D, 0x0E, 0x0F],
        "target_values": [0, 0, 0],
    }
    with pytest.raises(LayeredSpriteError, match="merges opaque layer colors"):
        convert_nes_to_c64_layered(source, merged, manifest_sha256="a" * 64)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("allocation_start", "$5801", "aligned"),
        ("allocation_start", "$57C0", "outside the declared reservation"),
        ("reservation_end", "$683F", r"\$5800-\$67FF"),
        ("allocation_end", "$5E3F", "allocation_end"),
    ],
)
def test_invalid_target_allocations_are_rejected(field, value, message):
    source = _synthetic_source()
    manifest = _manifest(source)
    manifest["target"][field] = value
    with pytest.raises(LayeredSpriteError, match=message):
        convert_nes_to_c64_layered(source, manifest, manifest_sha256="a" * 64)


def test_invalid_frame_layout_and_duplicate_names_are_rejected():
    source = _synthetic_source()
    invalid_tile = _manifest(source)
    invalid_tile["frames"][0]["tiles"] = [0, 1, 2, 99]
    with pytest.raises(LayeredSpriteError, match="outside the decoded tile range"):
        convert_nes_to_c64_layered(source, invalid_tile, manifest_sha256="a" * 64)

    duplicate = _manifest(source)
    duplicate["frames"][1]["name"] = duplicate["frames"][0]["name"]
    with pytest.raises(LayeredSpriteError, match="collide case-insensitively"):
        convert_nes_to_c64_layered(source, duplicate, manifest_sha256="a" * 64)


def test_manifest_input_is_not_mutated():
    source = _synthetic_source()
    manifest = _manifest(source)
    original = copy.deepcopy(manifest)
    convert_nes_to_c64_layered(source, manifest, manifest_sha256="a" * 64)
    assert manifest == original


def test_manifest_declares_a_generic_exact_frame_count():
    source = _synthetic_source()
    bundle = convert_nes_to_c64_layered(
        source, _manifest(source, frame_count=1), manifest_sha256="a" * 64
    )
    assert len(bundle.frames) == 1
    assert len(bundle.binary_data) == 3 * 64


def test_exact_frame_count_rejects_missing_and_extra_frames():
    source = _synthetic_source()
    missing = _manifest(source)
    missing["frames"].pop()
    missing["target"]["allocation_end"] = "$5D3F"
    with pytest.raises(LayeredSpriteError, match="exact_frame_count"):
        convert_nes_to_c64_layered(source, missing, manifest_sha256="a" * 64)

    extra = _manifest(source)
    extra["frames"].append(copy.deepcopy(extra["frames"][0]))
    extra["frames"][-1]["name"] = "frame_08"
    extra["target"]["allocation_end"] = "$5EBF"
    with pytest.raises(LayeredSpriteError, match="exact_frame_count"):
        convert_nes_to_c64_layered(source, extra, manifest_sha256="a" * 64)


def test_exact_frame_count_and_independent_hash_fields_are_required():
    source = _synthetic_source()
    missing_requirements = _manifest(source)
    missing_requirements.pop("requirements")
    with pytest.raises(LayeredSpriteError, match="requirements"):
        convert_nes_to_c64_layered(
            source, missing_requirements, manifest_sha256="a" * 64
        )

    missing_hash = _manifest(source)
    missing_hash["frames"][0].pop("indexed_sha256")
    with pytest.raises(LayeredSpriteError, match="indexed_sha256"):
        convert_nes_to_c64_layered(source, missing_hash, manifest_sha256="a" * 64)


def test_independent_frame_hash_is_checked_before_plane_split():
    source = _synthetic_source()
    mismatch = _manifest(source)
    mismatch["frames"][0]["indexed_sha256"] = "0" * 64
    with pytest.raises(LayeredSpriteError, match=r"frames\[0\].indexed_sha256 mismatch"):
        convert_nes_to_c64_layered(source, mismatch, manifest_sha256="a" * 64)

    changed_layout = _manifest(source)
    changed_layout["frames"][0]["tiles"] = [1, 0, 2, 3]
    with pytest.raises(LayeredSpriteError, match=r"frames\[0\].indexed_sha256 mismatch"):
        convert_nes_to_c64_layered(source, changed_layout, manifest_sha256="a" * 64)


def test_case_variant_names_are_rejected_before_ca65_emission():
    source = _synthetic_source()
    frame_collision = _manifest(source)
    frame_collision["frames"][1]["name"] = frame_collision["frames"][0]["name"].upper()
    with pytest.raises(LayeredSpriteError, match="case-insensitively"):
        convert_nes_to_c64_layered(source, frame_collision, manifest_sha256="a" * 64)

    variant_collision = _manifest(source)
    variant_collision["palette"]["variants"]["VARIANT_A"] = copy.deepcopy(
        variant_collision["palette"]["variants"]["variant_a"]
    )
    with pytest.raises(LayeredSpriteError, match="case-insensitively"):
        convert_nes_to_c64_layered(source, variant_collision, manifest_sha256="a" * 64)


@pytest.mark.parametrize(
    "needle",
    [
        '"asset":"synthetic_actor"',
        '"format":"nes-2bpp"',
        '"tile_width":8',
        '"name":"frame_00"',
        '"source_values":[22,39,48]',
        '"vic_bank_start":"$4000"',
    ],
)
def test_json_duplicate_keys_are_rejected_recursively_without_echoing_values(
    tmp_path, needle
):
    source = _synthetic_source()
    text = json.dumps(_manifest(source), separators=(",", ":"))
    # Insert an exact duplicate of the selected key, with a sentinel value.
    key = needle.split(":", 1)[0]
    sentinel_duplicate = f'{key}:"PRIVATE_SENTINEL",' + needle
    assert needle in text
    text = text.replace(needle, sentinel_duplicate, 1)
    source_path, manifest_path, manifest_hash = _write_raw_manifest(
        tmp_path, text, suffix=".json"
    )
    with pytest.raises(LayeredSpriteError, match="duplicate object key") as caught:
        convert_pinned_files(source_path, manifest_path, manifest_hash)
    assert "PRIVATE_SENTINEL" not in str(caught.value)


@pytest.mark.parametrize(
    ("needle", "insertion"),
    [
        (
            "asset: synthetic_actor\n",
            "asset: PRIVATE_SENTINEL\nasset: synthetic_actor\n",
        ),
        ("source:\n", "source:\n  format: PRIVATE_SENTINEL\n"),
        ("conversion:\n", "conversion:\n  tile_width: PRIVATE_SENTINEL\n"),
        (
            "frames:\n- flip_horizontal:",
            "frames:\n- name: PRIVATE_SENTINEL\n  flip_horizontal:",
        ),
        (
            "    variant_a:\n",
            "    variant_a:\n      source_values: PRIVATE_SENTINEL\n",
        ),
        ("target:\n", "target:\n  allocation_start: PRIVATE_SENTINEL\n"),
    ],
)
def test_yaml_duplicate_keys_are_rejected_recursively_without_echoing_values(
    tmp_path, needle, insertion
):
    yaml = pytest.importorskip("yaml")
    text = yaml.safe_dump(_manifest(_synthetic_source()), sort_keys=True)
    assert needle in text
    text = text.replace(needle, insertion, 1)
    source_path, manifest_path, manifest_hash = _write_raw_manifest(
        tmp_path, text, suffix=".yaml"
    )
    with pytest.raises(LayeredSpriteError, match="duplicate object key") as caught:
        convert_pinned_files(source_path, manifest_path, manifest_hash)
    assert "PRIVATE_SENTINEL" not in str(caught.value)


def test_yaml_aliases_are_disabled_without_echoing_anchor_values(tmp_path):
    yaml = pytest.importorskip("yaml")
    text = yaml.safe_dump(_manifest(_synthetic_source()), sort_keys=True)
    text = text.replace(
        "asset: synthetic_actor\n",
        "anchor_holder: &private PRIVATE_SENTINEL\nasset: *private\n",
        1,
    )
    source_path, manifest_path, manifest_hash = _write_raw_manifest(
        tmp_path, text, suffix=".yaml"
    )
    with pytest.raises(LayeredSpriteError, match="aliases are not allowed") as caught:
        convert_pinned_files(source_path, manifest_path, manifest_hash)
    assert "PRIVATE_SENTINEL" not in str(caught.value)


def test_malformed_yaml_and_schema_errors_do_not_echo_private_values(tmp_path):
    yaml = pytest.importorskip("yaml")
    malformed = yaml.safe_dump(_manifest(_synthetic_source()), sort_keys=True)
    malformed += "private_layout: [PRIVATE_SENTINEL\n"
    source_path, manifest_path, manifest_hash = _write_raw_manifest(
        tmp_path, malformed, suffix=".yaml"
    )
    with pytest.raises(LayeredSpriteError, match="Invalid YAML manifest") as caught:
        convert_pinned_files(source_path, manifest_path, manifest_hash)
    assert "PRIVATE_SENTINEL" not in str(caught.value)

    manifest = _manifest(_synthetic_source())
    manifest["PRIVATE_SENTINEL"] = "PRIVATE_SENTINEL"
    with pytest.raises(LayeredSpriteError, match="unsupported field") as caught:
        convert_nes_to_c64_layered(
            _synthetic_source(), manifest, manifest_sha256="a" * 64
        )
    assert "PRIVATE_SENTINEL" not in str(caught.value)


def test_cli_parser_failures_do_not_echo_private_manifest_lines(tmp_path):
    yaml = pytest.importorskip("yaml")
    malformed = yaml.safe_dump(_manifest(_synthetic_source()), sort_keys=True)
    malformed += "private_layout: [PRIVATE_SENTINEL\n"
    source_path, manifest_path, manifest_hash = _write_raw_manifest(
        tmp_path, malformed, suffix=".yaml"
    )
    script = Path(__file__).parents[2] / "convert_nes_c64_sprites.py"
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--input",
            str(source_path),
            "--manifest",
            str(manifest_path),
            "--manifest-sha256",
            manifest_hash,
            "--output-dir",
            str(tmp_path / "out"),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 2
    assert "PRIVATE_SENTINEL" not in result.stdout
    assert "PRIVATE_SENTINEL" not in result.stderr


@pytest.mark.parametrize(
    ("limits", "message"),
    [
        (LayeredSpriteLimits(max_source_bytes=63), "source file"),
        (LayeredSpriteLimits(max_tile_count=3), "tile-count"),
        (LayeredSpriteLimits(max_tile_index=2), "index limit"),
        (LayeredSpriteLimits(max_manifest_depth=3), "nesting-depth"),
        (LayeredSpriteLimits(max_collection_items=7), "collection|mapping|sequence"),
        (LayeredSpriteLimits(max_string_chars=8), "string"),
        (LayeredSpriteLimits(max_manifest_nodes=20), "node"),
        (LayeredSpriteLimits(max_frames=7), "frame limit"),
        (LayeredSpriteLimits(max_palette_variants=1), "variant-count"),
        (LayeredSpriteLimits(max_output_bytes=1535), "output-size"),
    ],
)
def test_direct_conversion_enforces_configured_resource_limits(limits, message):
    source = _synthetic_source()
    with pytest.raises(LayeredSpriteError, match=message):
        convert_nes_to_c64_layered(
            source, _manifest(source), manifest_sha256="a" * 64, limits=limits
        )


def test_file_loading_enforces_manifest_byte_limit(tmp_path):
    source_path, manifest_path, manifest_hash = _write_inputs(tmp_path)
    with pytest.raises(LayeredSpriteError, match="manifest file"):
        convert_pinned_files(
            source_path,
            manifest_path,
            manifest_hash,
            limits=LayeredSpriteLimits(max_manifest_bytes=64),
        )


def test_resource_limit_configuration_cannot_exceed_safe_maxima():
    with pytest.raises(LayeredSpriteError, match="safe maximum"):
        LayeredSpriteLimits(max_frames=22)
    with pytest.raises(LayeredSpriteError, match="safe maximum"):
        LayeredSpriteLimits(max_output_bytes=4097)


def test_valid_24_block_include_assembles_and_links_with_ca65(tmp_path):
    ca65 = shutil.which("ca65")
    ld65 = shutil.which("ld65")
    if ca65 is None or ld65 is None:
        pytest.skip("ca65/ld65 are not installed")

    source = _synthetic_source()
    bundle = convert_nes_to_c64_layered(source, _manifest(source), manifest_sha256="a" * 64)
    (tmp_path / "sprites.inc").write_text(bundle.ca65_include, encoding="utf-8")
    (tmp_path / "main.s").write_text('.include "sprites.inc"\n', encoding="utf-8")
    (tmp_path / "sprites.cfg").write_text(
        "MEMORY { SPRITES: start = $5800, size = $0600, file = %O; }\n"
        "SEGMENTS { SPRITES: load = SPRITES, type = ro; }\n",
        encoding="utf-8",
    )
    assembled = subprocess.run(
        [ca65, "-o", "sprites.o", "main.s"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
    )
    assert assembled.returncode == 0, assembled.stderr
    linked = subprocess.run(
        [ld65, "-C", "sprites.cfg", "-o", "sprites.bin", "sprites.o"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
    )
    assert linked.returncode == 0, linked.stderr
    assert (tmp_path / "sprites.bin").read_bytes() == bundle.binary_data
    assert len(bundle.binary_data) == 24 * 64
