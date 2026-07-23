"""Exact public-contract coverage for ARDK's console capability registry."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import FrozenInstanceError, asdict, replace
from hashlib import sha256
from itertools import permutations
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from configs.console_registry import (  # noqa: E402
    SCHEMA_ID,
    AmbiguousDisplayDomainError,
    ConsoleRegistry,
    ConsoleRegistryError,
    ConsoleTarget,
    DisplayDomain,
    InvalidConsoleTargetError,
    PlaneMapCapabilities,
    PlaneMapFragmentLayout,
    UnknownConsoleError,
    canonical_json,
    compose_console_target,
    get_console_registry,
    get_console_target,
    get_plane_map_capabilities,
    normalize_console_token,
)


REPO_ROOT = Path(__file__).resolve().parents[3]


def _domain_ids(domains) -> tuple[str, ...]:
    return tuple(domain.domain_id for domain in domains)


def _graphics(target_name: str):
    return get_console_target(target_name).get_display_domain().capabilities["graphics"]


def _default_mode(graphics):
    mode_id = graphics["resolution"]["default_mode"]
    return mode_id, next(
        mode
        for mode in graphics["resolution"]["modes"]
        if mode["id"] == mode_id
    )


def _mutable_registry_graphics(data, component_id: str = "genesis"):
    component = _mutable_component(data, component_id)
    return component["hardware_envelope"]["display_domains"][0]["capabilities"][
        "graphics"
    ]


def _mutable_component(data, component_id: str):
    return next(item for item in data["components"] if item["id"] == component_id)


def test_genesis_plane_map_capabilities_are_shared_by_base_and_addon_workflows():
    base = get_plane_map_capabilities("genesis")
    sega_cd = get_plane_map_capabilities("Sega CD", "genesis.vdp")
    sega_32x = get_plane_map_capabilities("32X", "genesis.vdp")

    assert isinstance(base, PlaneMapCapabilities)
    assert base == sega_cd == sega_32x
    assert base.domain_id == "genesis.vdp"
    assert base.scrolling_planes == 2
    assert base.window_planes == 1
    assert base.plane_names == ("plane_a", "plane_b", "window")
    assert base.legal_cell_geometries == (
        (32, 32),
        (64, 32),
        (32, 64),
        (64, 64),
        (128, 32),
        (32, 128),
    )
    assert base.max_cells == 4096
    assert base.name_word_bits == 16
    assert base.name_word_bytes == 2
    assert base.name_word_byte_order == "big"
    assert base.name_word_encoding == "genesis_vdp_name_word"
    assert get_console_target("genesis").plane_map_capabilities() == base


def test_genesis_shadow_highlight_capability_is_shared_by_composed_targets():
    base = _graphics("genesis")["color_effects"]["shadow_highlight"]
    sega_cd = get_console_target("sega cd").get_display_domain(
        "genesis.vdp"
    ).capabilities["graphics"]["color_effects"]["shadow_highlight"]
    sega_32x = get_console_target("32x").get_display_domain(
        "genesis.vdp"
    ).capabilities["graphics"]["color_effects"]["shadow_highlight"]
    assert base == sega_cd == sega_32x
    assert base["register_control"] == {"register": 12, "bit": 3}
    assert base["sprite_control_color_indices"] == {
        "normal": (14, 30, 46),
        "highlight": 62,
        "shadow": 63,
    }


@pytest.mark.parametrize(
    "mutate",
    [
        lambda effect: effect["channel_lut_rgb8"]["shadow"].__setitem__(1, 0),
        lambda effect: effect["register_control"].__setitem__("bit", 2),
        lambda effect: effect["sprite_control_color_indices"].__setitem__(
            "highlight", 61
        ),
    ],
)
def test_registry_rejects_shadow_highlight_capability_drift(mutate):
    data = deepcopy(get_console_registry().to_dict())
    effect = _mutable_registry_graphics(data)["color_effects"]["shadow_highlight"]
    mutate(effect)
    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)
    assert caught.value.code == "invalid_shadow_highlight"


def test_plane_map_fragment_layout_derives_hardware_geometry_and_byte_strides():
    capabilities = get_plane_map_capabilities("genesis")
    layout = capabilities.fragment_layout(40, 28)

    assert isinstance(layout, PlaneMapFragmentLayout)
    assert capabilities.smallest_geometry_for(40, 28) == (64, 32)
    assert layout.to_dict() == {
        "fragment_columns": 40,
        "fragment_rows": 28,
        "fragment_bytes": 2240,
        "plane_columns": 64,
        "plane_rows": 32,
        "plane_bytes": 4096,
        "name_word_bytes": 2,
        "source_row_stride_bytes": 80,
        "destination_row_stride_bytes": 128,
        "row_copy_bytes": 80,
        "requires_row_stride_copy": True,
        "upload_contract": "row-stride-aware-rectangular-copy-required",
    }
    assert capabilities.smallest_geometry_for(32, 33) == (32, 64)
    assert capabilities.smallest_geometry_for(80, 20) == (128, 32)
    assert capabilities.fragment_layout(64, 20).requires_row_stride_copy is False

    with pytest.raises(InvalidConsoleTargetError) as caught:
        capabilities.fragment_layout(40, 28, plane_geometry=(32, 64))
    assert caught.value.code == "plane_fragment_overflow"

    with pytest.raises(InvalidConsoleTargetError) as caught:
        capabilities.fragment_layout(80, 40)
    assert caught.value.code == "plane_fragment_overflow"


@pytest.mark.parametrize(
    ("mutate", "expected_code"),
    [
        (
            lambda plane_map: plane_map["legal_cell_geometries"].append([32, 32]),
            "duplicate_plane_geometry",
        ),
        (
            lambda plane_map: plane_map.__setitem__("max_cells", 2048),
            "plane_cell_limit_mismatch",
        ),
        (
            lambda plane_map: plane_map["name_word"].__setitem__(
                "byte_order", "middle"
            ),
            "invalid_plane_name_word_byte_order",
        ),
        (
            lambda plane_map: plane_map["rectangular_fragments"].__setitem__(
                "destination_row_stride", "fragment_columns"
            ),
            "invalid_plane_fragment_contract",
        ),
    ],
)
def test_registry_validation_rejects_invalid_plane_map_contracts(
    mutate, expected_code
):
    data = deepcopy(get_console_registry().to_dict())
    plane_map = _mutable_registry_graphics(data)["planes"]["map"]
    mutate(plane_map)

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == expected_code


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (" Genesis ", "genesis"),
        ("MEGA DRIVE", "mega_drive"),
        ("mega-drive", "mega_drive"),
        ("mega__drive", "mega_drive"),
        (" Sega CD ", "sega_cd"),
        ("Super-32X", "super_32x"),
        (" Game Boy ", "game_boy"),
    ],
)
def test_console_token_normalization_is_exact_and_non_fuzzy(value, expected):
    assert normalize_console_token(value) == expected


@pytest.mark.parametrize(
    ("alias", "target_id"),
    [
        ("genesis", "genesis"),
        ("Genesis", "genesis"),
        ("Mega Drive", "genesis"),
        ("mega-drive", "genesis"),
        ("mega_drive", "genesis"),
        ("megadrive", "genesis"),
        ("MD", "genesis"),
        ("sega_genesis", "genesis"),
        ("Sega CD", "genesis+sega_cd"),
        ("sega-cd", "genesis+sega_cd"),
        ("segacd", "genesis+sega_cd"),
        ("Mega CD", "genesis+sega_cd"),
        ("megacd", "genesis+sega_cd"),
        ("MCD", "genesis+sega_cd"),
        ("32X", "genesis+sega_32x"),
        ("Sega 32X", "genesis+sega_32x"),
        ("sega-32x", "genesis+sega_32x"),
        ("sega32x", "genesis+sega_32x"),
        ("Super 32X", "genesis+sega_32x"),
        ("famicom", "nes"),
        ("SFC", "snes"),
        ("GB", "game_boy"),
        ("Game Boy", "game_boy"),
        ("DMG", "game_boy"),
    ],
)
def test_every_public_alias_resolves_to_one_canonical_target(alias, target_id):
    assert get_console_target(alias).target_id == target_id


def test_unknown_console_names_fail_instead_of_falling_back_to_another_machine():
    with pytest.raises(UnknownConsoleError, match="unknown console target") as caught:
        get_console_target("genessis")

    assert caught.value.code == "unknown_console"


def test_composite_component_order_and_alias_spelling_do_not_affect_identity():
    expected_id = "genesis+sega_cd+sega_32x"
    expected_components = ("genesis", "sega_cd", "sega_32x")
    canonical = compose_console_target(*expected_components)

    for order in permutations(expected_components):
        target = compose_console_target(*order)
        assert target.target_id == expected_id
        assert target.component_ids == expected_components
        assert canonical_json(target) == canonical_json(canonical)

    friendly = get_console_target("32x + Mega CD + Mega Drive")
    assert friendly.target_id == expected_id
    assert friendly.component_ids == expected_components
    assert canonical_json(friendly) == canonical_json(canonical)


def test_composite_digest_is_the_canonical_payload_hash_for_every_permutation():
    components = ("genesis", "sega_cd", "sega_32x")
    canonical = compose_console_target(*components)
    expected_digest = sha256(canonical_json(canonical).encode("ascii")).hexdigest()

    assert canonical.digest == expected_digest
    assert len(canonical.digest) == 64
    for order in permutations(components):
        assert compose_console_target(*order).digest == expected_digest
    assert get_console_target("sega cd 32x").digest == expected_digest


def test_direct_addon_names_resolve_targets_but_invalid_compositions_are_rejected():
    assert get_console_target("sega_cd").component_ids == ("genesis", "sega_cd")
    assert get_console_target("sega_32x").component_ids == ("genesis", "sega_32x")

    with pytest.raises(InvalidConsoleTargetError) as duplicate:
        compose_console_target("genesis", "md")
    assert duplicate.value.code == "duplicate_component"

    with pytest.raises(InvalidConsoleTargetError) as incompatible:
        compose_console_target("nes", "sega_cd")
    assert incompatible.value.code == "unsupported_composition"


def test_sega_cd_preserves_the_genesis_vdp_and_adds_no_display_domain():
    genesis = get_console_target("genesis")
    sega_cd = get_console_target("sega_cd")

    assert genesis.display_domain_ids == ("genesis.vdp",)
    assert sega_cd.display_domain_ids == ("genesis.vdp",)
    assert sega_cd.get_display_domain().to_dict() == genesis.get_display_domain().to_dict()
    assert "sega_cd" in {domain.owner_id for domain in sega_cd.resource_domains}
    assert "sega_cd" in {domain.owner_id for domain in sega_cd.compute_domains}
    assert "sega_cd" in {domain.owner_id for domain in sega_cd.audio_domains}
    assert all(domain.owner_id != "sega_cd" for domain in sega_cd.display_domains)


def test_32x_display_remains_separate_and_requires_an_explicit_selection():
    target = get_console_target("32x")

    assert target.display_domain_ids == ("genesis.vdp", "sega_32x.framebuffer")
    assert target.composition_policy is not None
    assert target.default_display_domain is None

    with pytest.raises(AmbiguousDisplayDomainError) as caught:
        target.get_display_domain()
    assert caught.value.code == "ambiguous_display_domain"

    genesis_vdp = target.get_display_domain("genesis.vdp")
    framebuffer = target.get_display_domain("sega_32x.framebuffer")
    assert genesis_vdp.to_dict() == get_console_target("genesis").get_display_domain().to_dict()
    assert framebuffer.owner_id == "sega_32x"
    assert framebuffer.kind != genesis_vdp.kind

    with pytest.raises(UnknownConsoleError) as unknown:
        target.get_display_domain("sega_cd.display")
    assert unknown.value.code == "unknown_display_domain"


def test_32x_rle_is_a_variable_rate_indexed_run_record():
    framebuffer = get_console_target("32x").get_display_domain(
        "sega_32x.framebuffer"
    )
    graphics = framebuffer.capabilities["graphics"]
    formats = {
        item["id"]: item
        for item in graphics["pixel_formats"]
    }

    assert (
        graphics["framebuffer_word_bits"],
        graphics["line_table_words_per_bank"],
        graphics["line_table_bytes_per_bank"],
        graphics["payload_words_per_bank"],
    ) == (16, 256, 512, 65280)
    assert formats["indexed8"]["words_per_scanline"] == {
        "h40_224": 160,
        "pal_h40_240": 160,
    }
    assert formats["indexed8"]["full_frame_coverage"] == {
        "h40_224": "fits",
        "pal_h40_240": "fits",
    }
    assert formats["direct_rgb555"]["through_bit"] is True
    assert formats["direct_rgb555"]["max_unique_scanlines_per_bank"] == {
        "h40_224": 204,
        "pal_h40_240": 204,
    }
    assert set(formats["direct_rgb555"]["full_frame_coverage"].values()) == {
        "does_not_fit"
    }
    assert "bits_per_pixel" not in formats["rle_indexed8"]
    rle = formats["rle_indexed8"]
    assert (
        rle["bits_per_run"],
        rle["run_length_bits"],
        rle["run_length_lsb"],
        rle["palette_index_bits"],
        rle["palette_index_lsb"],
        rle["max_pixels_per_run"],
        rle["max_records_per_bank"],
    ) == (16, 8, 8, 8, 0, 256, 65280)
    assert rle["run_length_interpretation"] == "stored_plus_one"
    assert set(rle["full_frame_coverage"].values()) == {"content_dependent"}


def test_sega_cd_disc_domain_is_seekable_high_latency_media():
    target = get_console_target("Sega CD")
    disc = next(
        domain for domain in target.resource_domains if domain.domain_id == "sega_cd.disc"
    )

    assert disc.kind == "optical_storage"
    assert disc.capabilities["seekable"] is True
    assert disc.capabilities["access_latency"] == "high"


def test_every_legacy_32x_path_requires_an_explicit_compatible_display_domain():
    from configs.platform_limits import get_platform_limits
    from pipeline.art_profiles import SystemCapabilityProfile

    target = get_console_target("32X")

    with pytest.raises(AmbiguousDisplayDomainError) as legacy_implicit:
        target.legacy_tile_graphics()
    assert legacy_implicit.value.code == "ambiguous_display_domain"

    with pytest.raises(InvalidConsoleTargetError) as framebuffer:
        target.legacy_tile_graphics("sega_32x.framebuffer")
    assert framebuffer.value.code == "incompatible_display_domain"

    with pytest.raises(ValueError, match="composite"):
        get_platform_limits("Sega 32X")

    with pytest.raises(AmbiguousDisplayDomainError) as profile_implicit:
        SystemCapabilityProfile.from_console_registry("32X")
    assert profile_implicit.value.code == "ambiguous_display_domain"

    explicit = SystemCapabilityProfile.from_console_registry(
        "32X", "genesis.vdp"
    )
    assert explicit.capability_target == "genesis+sega_32x"
    assert explicit.display_domain == "genesis.vdp"
    assert explicit.validate() == []


def test_cd_32x_composite_has_32x_display_and_all_three_resource_owners():
    target = get_console_target("genesis+sega_cd+sega_32x")

    assert target.component_ids == ("genesis", "sega_cd", "sega_32x")
    assert target.display_domain_ids == ("genesis.vdp", "sega_32x.framebuffer")
    assert {domain.owner_id for domain in target.resource_domains} == {
        "genesis",
        "sega_cd",
        "sega_32x",
    }
    assert {domain.owner_id for domain in target.compute_domains} == {
        "genesis",
        "sega_cd",
        "sega_32x",
    }
    assert {domain.owner_id for domain in target.audio_domains} == {
        "genesis",
        "sega_cd",
        "sega_32x",
    }

    for domains in (
        target.display_domains,
        target.resource_domains,
        target.compute_domains,
        target.audio_domains,
    ):
        ids = _domain_ids(domains)
        assert len(ids) == len(set(ids))
        assert all(
            domain.domain_id.startswith(f"{domain.owner_id}.")
            and domain.owner_id in target.component_ids
            for domain in domains
        )


def test_targets_and_nested_capabilities_are_immutable_and_to_dict_is_defensive():
    target = get_console_target("genesis")
    display = target.get_display_domain()
    graphics = display.capabilities["graphics"]
    before = canonical_json(target)

    with pytest.raises(FrozenInstanceError):
        target.target_id = "changed"
    with pytest.raises(TypeError):
        graphics["vram_bytes"] = 1
    with pytest.raises(TypeError):
        graphics["tiles"]["width"] = 16

    exported = target.to_dict()
    exported["component_ids"].append("sega_cd")
    exported["domains"]["display"][0]["capabilities"]["graphics"]["tiles"][
        "width"
    ] = 16

    assert target.component_ids == ("genesis",)
    assert display.capabilities["graphics"]["tiles"]["width"] == 8
    assert canonical_json(target) == before


def test_cached_registry_public_state_cannot_be_reassigned():
    registry = ConsoleRegistry.from_dict(deepcopy(get_console_registry().to_dict()))
    before = canonical_json(registry)

    for attribute, replacement in (
        ("registry_version", 99),
        ("components", ()),
        ("targets", ()),
        ("sources", {}),
        ("source_path", None),
    ):
        with pytest.raises(AttributeError, match="immutable"):
            setattr(registry, attribute, replacement)

    assert canonical_json(registry) == before


def test_registry_and_target_serialization_are_canonical_and_round_trip_to_dicts():
    registry = get_console_registry()
    target = get_console_target("genesis+sega_cd+sega_32x")

    assert SCHEMA_ID == "ardk.console-registry.v1"
    assert isinstance(registry, ConsoleRegistry)
    assert isinstance(target, ConsoleTarget)
    assert isinstance(target.display_domains[0], DisplayDomain)

    for value in (registry, target):
        serialized = canonical_json(value)
        assert serialized == canonical_json(value)
        assert serialized == json.dumps(
            value.to_dict(), indent=2, sort_keys=True, ensure_ascii=True
        ) + "\n"
        assert json.loads(serialized) == value.to_dict()
        serialized.encode("ascii")

    assert json.loads(canonical_json(registry))["schema"] == SCHEMA_ID
    assert json.loads(canonical_json(target))["schema"] == "ardk.console-target.v1"


def test_registry_to_dict_reconstructs_the_exact_canonical_registry():
    registry = get_console_registry()
    reconstructed = ConsoleRegistry.from_dict(deepcopy(registry.to_dict()))

    assert reconstructed.to_dict() == registry.to_dict()
    assert canonical_json(reconstructed) == canonical_json(registry)


def test_registry_validation_rejects_normalized_alias_collisions():
    data = deepcopy(get_console_registry().to_dict())
    snes = next(component for component in data["components"] if component["id"] == "snes")
    snes["aliases"].append(" MEGA--DRIVE ")

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == "alias_collision"


def test_registry_validation_rejects_tile_byte_geometry_mismatch():
    data = deepcopy(get_console_registry().to_dict())
    genesis = next(
        component for component in data["components"] if component["id"] == "genesis"
    )
    tiles = genesis["hardware_envelope"]["display_domains"][0]["capabilities"][
        "graphics"
    ]["tiles"]
    tiles["bytes_per_tile"] = 31

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == "tile_byte_size_mismatch"


@pytest.mark.parametrize(
    ("mutate", "expected_code"),
    [
        (
            lambda data: _mutable_registry_graphics(data).__setitem__(
                "vram_resource", "genesis.work_ram"
            ),
            "invalid_vram_resource_kind",
        ),
        (
            lambda data: next(
                domain
                for domain in _mutable_component(data, "genesis")[
                    "hardware_envelope"
                ]["resource_domains"]
                if domain["id"] == "genesis.vram"
            )["capabilities"].__setitem__("bytes", 1),
            "vram_resource_size_mismatch",
        ),
        (
            lambda data: next(
                domain
                for domain in _mutable_component(data, "genesis")[
                    "hardware_envelope"
                ]["resource_domains"]
                if domain["id"] == "genesis.cram"
            )["capabilities"].__setitem__("entries", 63),
            "palette_resource_entry_mismatch",
        ),
        (
            lambda data: next(
                domain
                for domain in _mutable_component(data, "genesis")[
                    "hardware_envelope"
                ]["resource_domains"]
                if domain["id"] == "genesis.cram"
            )["capabilities"].__setitem__("color_bits", 8),
            "palette_resource_color_geometry_mismatch",
        ),
        (
            lambda data: _mutable_registry_graphics(data, "sega_32x")[
                "pixel_formats"
            ][0]["color_model"].__setitem__(
                "palette_resource", "sega_32x.framebuffer_ram"
            ),
            "pixel_format_palette_resource_mismatch",
        ),
        (
            lambda data: _mutable_registry_graphics(data, "sega_32x")[
                "pixel_formats"
            ][1]["color_model"].__setitem__("master_colors", 32767),
            "direct_color_geometry_mismatch",
        ),
    ],
)
def test_registry_validation_rejects_broken_display_resource_links(
    mutate, expected_code
):
    data = deepcopy(get_console_registry().to_dict())
    mutate(data)

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == expected_code


@pytest.mark.parametrize(
    ("mutate", "expected_code"),
    [
        (
            lambda data: _mutable_registry_graphics(data).pop("tiles"),
            "missing_graphics_capability",
        ),
        (
            lambda data: _mutable_registry_graphics(data, "sega_32x").__setitem__(
                "pixel_formats", []
            ),
            "missing_pixel_formats",
        ),
    ],
)
def test_registry_validation_requires_each_display_kind_core_contract(
    mutate, expected_code
):
    data = deepcopy(get_console_registry().to_dict())
    mutate(data)

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == expected_code


def test_registry_validation_rejects_unknown_display_domain_kinds():
    data = deepcopy(get_console_registry().to_dict())
    _mutable_component(data, "genesis")["hardware_envelope"]["display_domains"][
        0
    ]["kind"] = "mystery_display"

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == "invalid_display_domain_kind"


@pytest.mark.parametrize("replacement", ["4", [], [2, 2], [2, 3]])
def test_registry_validation_rejects_invalid_supported_tile_depths(replacement):
    data = deepcopy(get_console_registry().to_dict())
    _mutable_registry_graphics(data, "snes")["tiles"][
        "supported_bits_per_pixel"
    ] = replacement

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == "invalid_supported_tile_depths"


@pytest.mark.parametrize(
    ("mutate", "expected_code"),
    [
        (
            lambda graphics: graphics.__setitem__("framebuffer_bytes_per_bank", 131071),
            "framebuffer_vram_mismatch",
        ),
        (
            lambda graphics: graphics["pixel_formats"].append(
                deepcopy(graphics["pixel_formats"][0])
            ),
            "duplicate_pixel_format",
        ),
        (
            lambda graphics: graphics["pixel_formats"][2].__setitem__(
                "run_length_bits", 7
            ),
            "pixel_format_run_width_mismatch",
        ),
        (
            lambda graphics: graphics["pixel_formats"][2].__setitem__(
                "run_length_lsb", 0
            ),
            "pixel_format_run_layout_mismatch",
        ),
        (
            lambda graphics: graphics["pixel_formats"][1][
                "full_frame_coverage"
            ].__setitem__("h40_224", "fits"),
            "pixel_format_coverage_mismatch",
        ),
        (
            lambda graphics: graphics.update(
                {"line_table_words_per_bank": 200, "line_table_bytes_per_bank": 400}
            ),
            "line_table_scanline_underflow",
        ),
    ],
)
def test_registry_validation_rejects_inconsistent_framebuffer_contracts(
    mutate, expected_code
):
    data = deepcopy(get_console_registry().to_dict())
    graphics = _mutable_registry_graphics(data, "sega_32x")
    mutate(graphics)

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == expected_code


@pytest.mark.parametrize(
    ("mutate", "expected_code"),
    [
        (
            lambda graphics: graphics["resolution"]["modes"][0].__setitem__(
                "id", ""
            ),
            "invalid_display_mode_id",
        ),
        (
            lambda graphics: graphics["sprites"]["modes"].__setitem__(
                "not_a_mode", deepcopy(graphics["sprites"]["default"])
            ),
            "unknown_sprite_display_mode",
        ),
        (
            lambda graphics: graphics["sprites"]["modes"].pop("h32_224"),
            "missing_sprite_display_mode",
        ),
    ],
)
def test_registry_validation_rejects_display_and_sprite_mode_drift(
    mutate, expected_code
):
    data = deepcopy(get_console_registry().to_dict())
    graphics = _mutable_registry_graphics(data)
    mutate(graphics)

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == expected_code


def test_registry_validation_rejects_non_string_display_mode_ids():
    data = deepcopy(get_console_registry().to_dict())
    _mutable_registry_graphics(data)["resolution"]["modes"][0]["id"] = 7

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == "invalid_display_mode_id"


def test_registry_validation_rejects_target_ids_that_do_not_match_components():
    data = deepcopy(get_console_registry().to_dict())
    genesis = next(target for target in data["targets"] if target["id"] == "genesis")
    genesis["id"] = "not_genesis"

    with pytest.raises(InvalidConsoleTargetError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == "target_id_component_mismatch"


def test_framebuffer_format_contract_exactly_matches_display_format_ids():
    data = deepcopy(get_console_registry().to_dict())
    mars = next(component for component in data["components"] if component["id"] == "sega_32x")
    mars["format_contracts"]["framebuffer"] = ["not_a_pixel_format"]

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == "framebuffer_format_contract_mismatch"


def test_addon_cannot_override_a_base_format_contract_during_composition():
    data = deepcopy(get_console_registry().to_dict())
    sega_cd = next(
        component for component in data["components"] if component["id"] == "sega_cd"
    )
    sega_cd["format_contracts"]["tile"] = "wrong_format"

    with pytest.raises(InvalidConsoleTargetError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == "format_contracts_collision"


def test_registry_serialization_preserves_raw_target_policy_overrides():
    targets = {
        target["id"]: target["policy_defaults"]
        for target in get_console_registry().to_dict()["targets"]
    }

    assert targets["genesis"] == {}
    assert targets["genesis+sega_cd"] == {}
    assert targets["genesis+sega_32x"] == {}
    assert targets["genesis+sega_cd+sega_32x"] == {
        "maturity": "experimental",
        "toolchain_and_emulator_support": "must_be_proven_per_workflow",
    }


def test_composite_target_policy_tiers_preserve_display_and_runtime_distinctions():
    sega_cd = get_console_target("sega_cd")
    sega_32x = get_console_target("32x")
    combined = get_console_target("sega_cd_32x")

    assert (
        sega_cd.policy_defaults["asset_generation_tier"],
        sega_cd.policy_defaults["runtime_hal_tier"],
    ) == ("STANDARD", "STANDARD_PLUS")
    assert (
        sega_32x.policy_defaults["asset_generation_tier"],
        sega_32x.policy_defaults["runtime_hal_tier"],
    ) == ("STANDARD_PLUS", "STANDARD_PLUS")
    assert combined.policy_defaults["asset_generation_tier"] == "STANDARD_PLUS"
    assert combined.policy_defaults["runtime_hal_tier"] == "STANDARD_PLUS"
    assert "display_owner" not in combined.policy_defaults


@pytest.mark.parametrize(
    ("mutate", "expected_code"),
    [
        (
            lambda data: _mutable_component(data, "genesis")[
                "policy_defaults"
            ].pop("asset_generation_tier"),
            "missing_policy_tier",
        ),
        (
            lambda data: _mutable_component(data, "genesis")[
                "policy_defaults"
            ].__setitem__("runtime_hal_tier", {}),
            "invalid_policy_tier",
        ),
        (
            lambda data: _mutable_component(data, "genesis")[
                "policy_defaults"
            ].__setitem__("practical_art_tile_budget", "1600"),
            "invalid_positive_integer",
        ),
        (
            lambda data: next(
                target for target in data["targets"] if target["id"] == "genesis"
            )["policy_defaults"].__setitem__("practical_art_tile_budget", 2049),
            "policy_tile_budget_overflow",
        ),
        (
            lambda data: next(
                target for target in data["targets"] if target["id"] == "genesis"
            )["policy_defaults"].__setitem__("default_tile_bits_per_pixel", 99),
            "unsupported_policy_tile_depth",
        ),
    ],
)
def test_registry_validation_rejects_invalid_or_impossible_policy(
    mutate, expected_code
):
    data = deepcopy(get_console_registry().to_dict())
    mutate(data)

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == expected_code


@pytest.mark.parametrize(
    "path",
    [
        ("tiles", "addressable_tiles"),
        ("palettes", "master_colors"),
        ("sprites", "max_width"),
        ("sprites", "max_height"),
        ("sprites", "default", "max_on_screen"),
        ("sprites", "default", "max_per_scanline"),
    ],
)
def test_registry_validation_rejects_negative_display_limits(path):
    data = deepcopy(get_console_registry().to_dict())
    value = _mutable_registry_graphics(data)
    for key in path[:-1]:
        value = value[key]
    value[path[-1]] = -1

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == "invalid_positive_integer"


def test_registry_loader_rejects_recursive_duplicate_json_keys_without_echoing_values(
    tmp_path,
):
    path = tmp_path / "duplicate-console-registry.json"
    path.write_text(
        '{"schema":"ardk.console-registry.v1",'
        '"nested":{"id":"first","id":"PRIVATE_SENTINEL"}}',
        encoding="utf-8",
    )

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.load(path)

    assert caught.value.code == "duplicate_json_key"
    assert "PRIVATE_SENTINEL" not in str(caught.value)


@pytest.mark.parametrize(
    ("mutate", "expected_code"),
    [
        (
            lambda data: data["sources"]["ares-449b937"].__setitem__(
                "license", "   "
            ),
            "invalid_source_record",
        ),
        (
            lambda data: data["sources"]["ares-449b937"].__setitem__("files", []),
            "invalid_source_record",
        ),
        (
            lambda data: _mutable_component(data, "genesis")["provenance"].append(
                "unknown-source"
            ),
            "unknown_provenance",
        ),
    ],
)
def test_registry_validation_rejects_incomplete_or_unknown_provenance(
    mutate, expected_code
):
    data = deepcopy(get_console_registry().to_dict())
    mutate(data)

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == expected_code


def test_registry_and_canonical_json_reject_non_finite_numbers(tmp_path):
    data = deepcopy(get_console_registry().to_dict())
    data["registry_version"] = float("nan")

    with pytest.raises(ConsoleRegistryError) as from_mapping:
        ConsoleRegistry.from_dict(data)
    assert from_mapping.value.code == "non_finite_json_number"

    path = tmp_path / "non-finite-console-registry.json"
    path.write_text(
        '{"schema":"ardk.console-registry.v1","registry_version":NaN}',
        encoding="utf-8",
    )
    with pytest.raises(ConsoleRegistryError) as from_file:
        ConsoleRegistry.load(path)
    assert from_file.value.code == "non_finite_json_number"

    with pytest.raises(ValueError):
        canonical_json({"value": float("nan")})


@pytest.mark.parametrize(
    ("mutate", "expected_code"),
    [
        (
            lambda data: _mutable_component(data, "genesis").__setitem__(
                "aliases", "mega drive"
            ),
            "invalid_component_aliases",
        ),
        (
            lambda data: _mutable_component(data, "genesis")["aliases"].append(
                "---"
            ),
            "invalid_component_aliases",
        ),
        (
            lambda data: next(
                target for target in data["targets"] if target["id"] == "genesis"
            ).__setitem__("aliases", {}),
            "invalid_target_aliases",
        ),
        (
            lambda data: next(
                target for target in data["targets"] if target["id"] == "genesis"
            )["aliases"].append(" _ "),
            "invalid_target_aliases",
        ),
        (
            lambda data: next(
                target
                for target in data["targets"]
                if target["id"] == "genesis+sega_cd"
            ).__setitem__("composition_policy", {}),
            "invalid_composition_policy",
        ),
        (
            lambda data: next(
                target
                for target in data["targets"]
                if target["id"] == "genesis+sega_cd"
            ).__setitem__("composition_policy", "   "),
            "invalid_composition_policy",
        ),
    ],
)
def test_registry_validation_rejects_malformed_aliases_and_composition_policy(
    mutate, expected_code
):
    data = deepcopy(get_console_registry().to_dict())
    mutate(data)

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == expected_code


def test_platform_limits_resolves_aliases_without_fallback_or_composite_flattening():
    from configs.platform_limits import GENESIS_LIMITS, get_platform_limits

    assert get_platform_limits("Mega Drive") is GENESIS_LIMITS
    assert get_platform_limits("sega_genesis") is GENESIS_LIMITS
    assert get_platform_limits("megadrive") is GENESIS_LIMITS

    with pytest.raises(ValueError, match="Unknown platform"):
        get_platform_limits("genessis")
    with pytest.raises(ValueError, match="composite"):
        get_platform_limits("Sega CD")


def test_legacy_platform_registry_uses_canonical_aliases_and_target_links():
    from configs.platform_registry import PLATFORM_REGISTRY, resolve_platform

    assert resolve_platform("Mega Drive") == "genesis"
    assert resolve_platform("mega-drive") == "genesis"
    assert resolve_platform("SEGA GENESIS") == "genesis"
    assert resolve_platform("Super Nintendo") == "snes"
    assert resolve_platform("super-nintendo") == "snes"
    assert resolve_platform("Nintendo") == "nes"

    assert {
        platform_id: entry.capability_target
        for platform_id, entry in PLATFORM_REGISTRY.items()
    } == {
        "nes": "nes",
        "genesis": "genesis",
        "snes": "snes",
    }


def test_platform_entry_preserves_legacy_mutable_dataclass_contract():
    from configs.platform_registry import PlatformEntry, get_asset_config

    entry = PlatformEntry("Custom", ["custom_alias"], "MINIMAL", 0, object(), {})
    entry.aliases = ["changed"]
    entry.tier = "EXTENDED"
    entry.tier_id = 4
    payload = asdict(entry)
    cloned = replace(entry, tier="STANDARD", tier_id=2)

    assert payload["aliases"] == ["changed"]
    assert payload["tier"] == "EXTENDED"
    assert payload["tier_id"] == 4
    assert (cloned.tier, cloned.tier_id) == ("STANDARD", 2)
    assert get_asset_config("genesis")["tier"] == "STANDARD"


def test_get_asset_config_preserves_registered_mutable_dictionary_identity():
    script = (
        "from tools.configs.platform_registry import "
        "PLATFORM_REGISTRY, get_asset_config; "
        "config = get_asset_config('genesis'); "
        "assert config is PLATFORM_REGISTRY['genesis'].asset_config; "
        "config['compatibility_probe'] = 1; "
        "assert get_asset_config('megadrive')['compatibility_probe'] == 1; "
        "assert config['tier'] == 'STANDARD' and config['tier_id'] == 2"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr


def test_cross_platform_genesis_spec_is_the_canonical_legacy_projection():
    from pipeline.cross_platform import PLATFORM_SPECS, Platform, PlatformSpec

    legacy = get_console_target("genesis").legacy_tile_graphics()

    assert PLATFORM_SPECS[Platform.GENESIS] == PlatformSpec(
        name="Sega Genesis",
        bits_per_pixel=legacy.bits_per_pixel,
        palette_size=legacy.colors_per_palette,
        num_palettes=legacy.num_palettes,
        total_colors=legacy.total_system_colors,
        tile_width=legacy.tile_width,
        tile_height=legacy.tile_height,
        color_format=legacy.color_format,
        max_sprites=legacy.max_sprites,
        max_sprite_size=max(legacy.max_sprite_width, legacy.max_sprite_height),
    )


def test_pipeline_platform_specs_load_and_share_canonical_genesis_facts():
    import importlib

    legacy_platforms = importlib.import_module("pipeline.platforms")
    specs = legacy_platforms.PLATFORM_SPECS
    raw_specs = legacy_platforms._load_legacy_platform_specs()
    canonical = get_console_target("genesis").legacy_tile_graphics()

    assert specs
    assert "genesis" in specs
    genesis = specs["genesis"]
    assert genesis["resolution"] == {
        "width": canonical.native_width,
        "height": canonical.native_height,
    }
    assert genesis["tiles"] == {
        "size": canonical.tile_width,
        "max_per_bank": canonical.max_unique_tiles,
        "format": f"{canonical.bits_per_pixel}bpp",
    }
    assert genesis["palettes"] == {
        "count": canonical.num_palettes,
        "colors_per_palette": canonical.colors_per_palette,
        "transparent_index": canonical.transparent_index,
    }
    assert genesis["constraints"] == {
        "sprites_per_scanline": canonical.max_sprites_per_scanline,
        "max_sprites": canonical.max_sprites,
    }
    # json.dumps() bypasses dict-subclass access hooks in CPython. Pin the raw
    # compatibility backing data too, so first-use JSON cannot expose drift.
    assert {
        key: raw_specs["genesis"][key]
        for key in ("resolution", "tiles", "palettes", "constraints")
    } == {
        key: genesis[key]
        for key in ("resolution", "tiles", "palettes", "constraints")
    }


def test_checked_in_and_generated_genesis_art_profiles_match_canonical_core_limits():
    from pipeline.art_profiles import SystemCapabilityProfile

    checked_in = SystemCapabilityProfile.load(
        REPO_ROOT / "profiles" / "systems" / "genesis.json"
    )
    generated = SystemCapabilityProfile.from_console_registry("genesis")

    assert checked_in.validate() == []
    assert generated.validate() == []
    assert checked_in.capability_target == generated.capability_target == "genesis"
    assert checked_in.display_domain == generated.display_domain == "genesis.vdp"

    for field_name, keys in {
        "resolution": (
            "common_width",
            "common_height",
            "alternate_resolutions",
            "tile_width",
            "tile_height",
        ),
        "color": ("master_colors", "encoding"),
        "palettes": (
            "count",
            "colors_per_palette",
            "usable_colors_per_palette",
            "transparent_index",
            "total_entries",
        ),
        "tiles": (
            "tile_width",
            "tile_height",
            "bits_per_pixel",
            "bytes_per_tile",
            "max_unique_tiles",
            "practical_art_tile_budget",
            "supports_h_flip",
            "supports_v_flip",
        ),
        "sprites": (
            "max_sprites",
            "sprites_per_scanline",
            "max_sprite_width",
            "max_sprite_height",
            "sprite_pixels_per_scanline",
        ),
        "transfer": ("vram_kb", "ntsc_dma_budget_bytes_per_vblank"),
    }.items():
        checked_values = getattr(checked_in, field_name)
        generated_values = getattr(generated, field_name)
        assert {key: checked_values[key] for key in keys} == {
            key: generated_values[key] for key in keys
        }
    expected_planes = get_plane_map_capabilities("genesis").to_dict()
    assert generated.planes == expected_planes
    assert {
        key: checked_in.planes[key] for key in expected_planes
    } == expected_planes
    assert checked_in.planes["plane_sizes_tiles"] == expected_planes["map"][
        "legal_cell_geometries"
    ]


def test_registry_backed_system_profile_projects_and_validates_plane_map_limits():
    from pipeline.art_profiles import SystemCapabilityProfile

    profile = SystemCapabilityProfile.from_console_registry(
        "genesis+sega_cd", display_domain="genesis.vdp"
    )

    assert profile.planes == get_plane_map_capabilities(
        "genesis+sega_cd", "genesis.vdp"
    ).to_dict()
    profile.planes["map"]["name_word"]["byte_order"] = "little"
    warnings = profile.validate()
    assert len(warnings) == 1
    assert warnings[0].startswith("planes.canonical drifts from canonical capability")


@pytest.mark.parametrize(
    ("section", "key", "replacement"),
    [
        ("tiles", "practical_art_tile_budget", 1599),
        ("transfer", "ntsc_dma_budget_bytes_per_vblank", 7499),
    ],
)
def test_art_profile_validation_reports_legacy_policy_projection_drift(
    section, key, replacement
):
    from pipeline.art_profiles import SystemCapabilityProfile

    profile = SystemCapabilityProfile.from_console_registry("genesis")
    getattr(profile, section)[key] = replacement

    warnings = profile.validate()
    assert len(warnings) == 1
    assert warnings[0].startswith(f"{section}.{key} drifts from canonical policy")


def test_registry_backed_policy_is_authoritative_with_legacy_fallback_for_custom_profiles():
    from pipeline.art_profiles import SystemCapabilityProfile

    canonical = SystemCapabilityProfile.from_console_registry("genesis")
    canonical.tiles["practical_art_tile_budget"] = 1
    canonical.optimization_defaults["practical_art_tile_budget"] = 2
    assert canonical.policy_default("practical_art_tile_budget") == 1600

    custom = SystemCapabilityProfile(
        "custom",
        "Custom",
        tiles={"practical_art_tile_budget": 77},
    )
    assert custom.policy_default("practical_art_tile_budget") == 77


def test_optimizer_uses_canonical_policy_when_legacy_budget_fields_drift(tmp_path):
    from PIL import Image

    from pipeline.art_optimizer import ArtOptimizer
    from pipeline.art_profiles import (
        ArtOptimizationContract,
        GameArtDirectionProfile,
        SystemCapabilityProfile,
    )

    profile = SystemCapabilityProfile.from_console_registry("genesis")
    profile.tiles["practical_art_tile_budget"] = 1
    profile.optimization_defaults["practical_art_tile_budget"] = 2
    direction = GameArtDirectionProfile(
        game_id="policy_bridge",
        display_name="Policy Bridge",
        target_system="genesis",
    )
    optimizer = ArtOptimizer(ArtOptimizationContract(profile, direction))

    image_path = tmp_path / "two_tiles.png"
    image = Image.new("RGBA", (16, 8), (0, 0, 0, 255))
    for x in range(8, 16):
        for y in range(8):
            image.putpixel((x, y), (255, 255, 255, 255))
    image.save(image_path)

    report = optimizer.analyze_assets([image_path])
    issue_codes = {
        issue.code for issue in report.issues
    } | {
        issue.code for analysis in report.assets for issue in analysis.issues
    }

    assert report.totals["unique_tiles_with_flips"] == 2
    assert report.totals["practical_art_tile_budget"] == 1600
    assert "ASSET_TILE_BUDGET_PRESSURE" not in issue_codes
    assert "SCENE_TILE_BUDGET_PRESSURE" not in issue_codes


@pytest.mark.parametrize(
    ("target_id", "display_domain"),
    [
        ("Sega CD", None),
        ("32X", "genesis.vdp"),
    ],
)
def test_composite_genesis_vdp_profiles_use_genesis_color_snapping(
    target_id, display_domain
):
    from pipeline.art_optimizer import ArtOptimizer, snap_to_genesis_color
    from pipeline.art_profiles import (
        ArtOptimizationContract,
        GameArtDirectionProfile,
        SystemCapabilityProfile,
    )

    profile = SystemCapabilityProfile.from_console_registry(
        target_id, display_domain=display_domain
    )
    direction = GameArtDirectionProfile(
        game_id="composite_snap",
        display_name="Composite Snap",
        target_system=target_id,
    )
    optimizer = ArtOptimizer(ArtOptimizationContract(profile, direction))

    assert optimizer._snap_color((123, 45, 210)) == snap_to_genesis_color(
        123, 45, 210
    )


def test_system_profile_preserves_legacy_positional_constructor_order():
    from pipeline.art_profiles import SystemCapabilityProfile

    profile = SystemCapabilityProfile("custom", "Custom", 3, ["legacy_alias"])

    assert profile.profile_version == 3
    assert profile.aliases == ["legacy_alias"]
    assert profile.capability_target is None
    assert profile.display_domain is None


def test_system_profile_validation_warns_instead_of_raising_for_bad_reference_types():
    from pipeline.art_profiles import SystemCapabilityProfile

    profile = SystemCapabilityProfile(
        "custom",
        "Custom",
        capability_target=123,
        display_domain=[],
        palette_access_group={},
        palettes={"count": 1, "colors_per_palette": 1},
    )

    warnings = profile.validate()
    assert "capability_target should be a non-empty string or null" in warnings
    assert "display_domain should be a non-empty string or null" in warnings
    assert "palette_access_group should be a non-empty string or null" in warnings


def test_checked_in_genesis_profile_matches_every_canonical_alias():
    from pipeline.art_profiles import SystemCapabilityProfile

    profile = SystemCapabilityProfile.load(
        REPO_ROOT / "profiles" / "systems" / "genesis.json"
    )
    target = get_console_target("genesis")

    for name in (target.target_id, target.display_name, *target.aliases):
        assert profile.matches(name), name
    assert not profile.matches("genessis")


@pytest.mark.parametrize(
    ("section", "key", "replacement", "warning_path"),
    [
        ("resolution", "alternate_resolutions", [], "resolution.alternate_resolutions"),
        ("resolution", "tile_width", 16, "resolution.tile_width"),
        ("resolution", "tile_height", 16, "resolution.tile_height"),
        ("resolution", "alternate_width", 999, "resolution.alternate_width"),
        ("resolution", "pal_height", 999, "resolution.pal_height"),
        ("color", "encoding", "rgb888", "color.encoding"),
        ("color", "channel_bits", 4, "color.channel_bits"),
        ("palettes", "total_entries", 63, "palettes.total_entries"),
        ("palettes", "total_cram_entries", 1, "palettes.total_cram_entries"),
        ("tiles", "supports_h_flip", False, "tiles.supports_h_flip"),
        ("tiles", "supports_v_flip", False, "tiles.supports_v_flip"),
        ("sprites", "max_sprite_width", 31, "sprites.max_sprite_width"),
        ("sprites", "max_sprite_height", 31, "sprites.max_sprite_height"),
        (
            "sprites",
            "sprite_pixels_per_scanline",
            319,
            "sprites.sprite_pixels_per_scanline",
        ),
    ],
)
def test_art_profile_validation_reports_each_canonical_drift_field(
    section, key, replacement, warning_path
):
    from pipeline.art_profiles import SystemCapabilityProfile

    profile = SystemCapabilityProfile.from_console_registry("genesis")
    getattr(profile, section)[key] = replacement

    warnings = profile.validate()
    assert len(warnings) == 1
    assert warnings[0].startswith(f"{warning_path} drifts from canonical capability")


def test_genesis_core_display_limits_are_exact():
    graphics = _graphics("genesis")
    default_mode_id, default_mode = _default_mode(graphics)
    tiles = graphics["tiles"]
    palettes = graphics["palettes"]
    sprites = graphics["sprites"]
    sprite_limits = sprites["modes"].get(default_mode_id, sprites["default"])

    assert [
        (mode["id"], mode["width"], mode["height"], tuple(mode["regions"]))
        for mode in graphics["resolution"]["modes"]
    ] == [
        ("h40_224", 320, 224, ("ntsc", "pal")),
        ("h32_224", 256, 224, ("ntsc", "pal")),
        ("pal_h32_240", 256, 240, ("pal",)),
        ("pal_h40_240", 320, 240, ("pal",)),
    ]
    assert default_mode_id == "h40_224"
    assert (default_mode["width"], default_mode["height"]) == (320, 224)
    assert tuple(default_mode["regions"]) == ("ntsc", "pal")
    assert (
        tiles["width"],
        tiles["height"],
        tiles["bits_per_pixel"],
        tiles["bytes_per_tile"],
        tiles["addressable_tiles"],
        tiles["supports_h_flip"],
        tiles["supports_v_flip"],
    ) == (8, 8, 4, 32, 2048, True, True)
    assert (
        palettes["banks"],
        palettes["colors_per_bank"],
        palettes["usable_colors_per_bank"],
        palettes["transparent_index"],
        palettes["entries"],
        palettes["master_colors"],
        palettes["encoding"],
    ) == (4, 16, 15, 0, 64, 512, "bgr333")
    assert [
        (
            group["id"],
            tuple(group["roles"]),
            tuple(group["bank_indices"]),
            group["usable_colors_per_bank"],
            group["transparent_index"],
        )
        for group in palettes["access_groups"]
    ] == [
        ("background", ("background",), (0, 1, 2, 3), 15, 0),
        ("sprite", ("sprite",), (0, 1, 2, 3), 15, 0),
    ]
    assert (
        sprites["max_width"],
        sprites["max_height"],
        sprite_limits["max_on_screen"],
        sprite_limits["max_per_scanline"],
        sprite_limits["max_pixels_per_scanline"],
    ) == (32, 32, 80, 20, 320)
    assert graphics["vram_bytes"] == 65536


def test_32x_core_display_envelope_and_color_models_are_exact():
    target = get_console_target("32x")
    graphics = target.get_display_domain("sega_32x.framebuffer").capabilities[
        "graphics"
    ]
    palettes = graphics["palettes"]
    formats = {item["id"]: item for item in graphics["pixel_formats"]}

    assert [
        (mode["id"], mode["width"], mode["height"], tuple(mode["regions"]))
        for mode in graphics["resolution"]["modes"]
    ] == [
        ("h40_224", 320, 224, ("ntsc", "pal")),
        ("pal_h40_240", 320, 240, ("pal",)),
    ]
    assert (
        graphics["vram_bytes"],
        graphics["framebuffer_banks"],
        graphics["framebuffer_bytes_per_bank"],
    ) == (262144, 2, 131072)
    assert (
        palettes["entries"],
        palettes["banks"],
        palettes["colors_per_bank"],
        palettes["master_colors"],
        tuple(palettes["applies_to_pixel_formats"]),
    ) == (256, 1, 256, 32768, ("indexed8", "rle_indexed8"))
    assert formats["indexed8"]["bits_per_pixel"] == 8
    assert formats["indexed8"]["through_source"] == "selected_cram_entry_bit15"
    assert formats["rle_indexed8"]["through_source"] == "selected_cram_entry_bit15"
    assert formats["direct_rgb555"]["bits_per_pixel"] == 16
    assert formats["direct_rgb555"]["color_model"] == {
        "kind": "direct_color",
        "encoding": "rgb555_through",
        "channel_bits": (5, 5, 5),
        "color_bits": 15,
        "master_colors": 32768,
        "palette_required": False,
    }


def test_nes_pattern_memory_and_palette_roles_are_not_flattened():
    graphics = _graphics("nes")
    tiles = graphics["tiles"]
    palettes = graphics["palettes"]
    target = get_console_target("nes")

    assert graphics["vram_bytes"] == 8192
    assert (tiles["addressable_tiles"], tiles["resident_tile_patterns"]) == (256, 512)
    assert (palettes["master_colors"], palettes["addressable_color_codes"]) == (54, 64)
    assert [
        (
            group["id"],
            tuple(group["bank_indices"]),
            group["usable_colors_per_bank"],
            group["transparent_index"],
        )
        for group in palettes["access_groups"]
    ] == [
        ("background", (0, 1, 2, 3), 3, None),
        ("sprite", (4, 5, 6, 7), 3, 0),
    ]
    chr_space = next(
        domain for domain in target.resource_domains
        if domain.domain_id == "nes.chr_address_space"
    )
    assert chr_space.capabilities["bytes"] == 8192


def test_game_boy_core_display_limits_are_exact():
    graphics = _graphics("game_boy")
    default_mode_id, default_mode = _default_mode(graphics)
    tiles = graphics["tiles"]
    palettes = graphics["palettes"]
    sprites = graphics["sprites"]
    sprite_limits = sprites["modes"].get(default_mode_id, sprites["default"])

    assert default_mode_id == "dmg_160x144"
    assert (default_mode["width"], default_mode["height"]) == (160, 144)
    assert (
        tiles["width"],
        tiles["height"],
        tiles["bits_per_pixel"],
        tiles["bytes_per_tile"],
        tiles["addressable_tiles"],
        tiles["resident_tile_patterns"],
    ) == (8, 8, 2, 16, 256, 384)
    assert (
        palettes["banks"],
        palettes["colors_per_bank"],
        palettes["usable_colors_per_bank"],
        palettes["transparent_index"],
        palettes["entries"],
        palettes["master_colors"],
        palettes["encoding"],
    ) == (3, 4, 4, None, 12, 4, "dmg_shade")
    assert [
        (
            group["id"],
            tuple(group["bank_indices"]),
            group["usable_colors_per_bank"],
            group["transparent_index"],
        )
        for group in palettes["access_groups"]
    ] == [
        ("background", (0,), 4, None),
        ("sprite", (1, 2), 3, 0),
    ]
    assert (
        sprites["max_width"],
        sprites["max_height"],
        sprite_limits["max_on_screen"],
        sprite_limits["max_per_scanline"],
    ) == (8, 16, 40, 10)
    assert graphics["vram_bytes"] == 8192


def test_pce_core_display_palette_and_sprite_facts_are_exact():
    # Verified against ares 449b937 (ISC, facts-only): vdc.hpp (32K-word
    # VRAM, 256-word SATB, 16-object scanline array), vce.hpp/vce.cpp
    # (512 x 9-bit CRAM), color.cpp (GRB 3-3-3: G=6-8, R=3-5, B=0-2),
    # psg.hpp (6 channels, 32 x 5-bit waveforms, noise on two channels).
    graphics = _graphics("pce")
    default_mode_id, default_mode = _default_mode(graphics)
    tiles = graphics["tiles"]
    palettes = graphics["palettes"]
    sprites = graphics["sprites"]
    target = get_console_target("pce")

    assert default_mode_id == "low_256x239"
    assert (default_mode["width"], default_mode["height"]) == (256, 239)
    assert graphics["vram_bytes"] == 65536
    assert (tiles["bits_per_pixel"], tiles["bytes_per_tile"]) == (4, 32)
    assert (tiles["addressable_tiles"], tiles["resident_tile_patterns"]) == (4096, 2048)
    assert tiles["flip_support"] == {"background": False, "sprites": True}

    assert (palettes["entries"], palettes["banks"], palettes["colors_per_bank"]) == (512, 32, 16)
    assert tuple(palettes["channel_bits"]) == (3, 3, 3)
    assert palettes["encoding"] == "pce_grb333"
    assert [
        (
            group["id"],
            group["bank_indices"][0],
            group["bank_indices"][-1],
            group["transparent_index"],
            group["index_zero_behavior"],
        )
        for group in palettes["access_groups"]
    ] == [
        ("background", 0, 15, None, "shared_universal_background"),
        ("sprite", 16, 31, 0, "transparent"),
    ]

    assert (sprites["max_width"], sprites["max_height"]) == (32, 64)
    assert sprites["default"] == {"max_on_screen": 64, "max_per_scanline": 16}

    cram = next(
        domain for domain in target.resource_domains
        if domain.domain_id == "pce.cram"
    )
    assert cram.capabilities["entries"] == 512
    assert cram.capabilities["color_bits"] == 9
    satb = next(
        domain for domain in target.resource_domains
        if domain.domain_id == "pce.satb"
    )
    assert satb.capabilities["bytes"] == 512
    psg = next(
        domain for domain in target.audio_domains
        if domain.domain_id == "pce.psg"
    )
    assert psg.capabilities["channels"] == 6
    assert psg.capabilities["wavetable_samples"] == 32
    assert psg.capabilities["wavetable_sample_bits"] == 5


@pytest.mark.parametrize("target_id", ["nes", "snes", "game_boy", "pce"])
def test_heterogeneous_tile_targets_require_a_palette_access_group(target_id):
    from pipeline.art_profiles import SystemCapabilityProfile

    target = get_console_target(target_id)
    with pytest.raises(InvalidConsoleTargetError) as caught:
        target.legacy_tile_graphics()
    assert caught.value.code == "ambiguous_palette_access_group"

    with pytest.raises(InvalidConsoleTargetError):
        SystemCapabilityProfile.from_console_registry(target_id)


def test_game_boy_role_projections_preserve_palette_transparency_and_tile_flips():
    from pipeline.art_profiles import SystemCapabilityProfile

    target = get_console_target("game_boy")
    background = target.legacy_tile_graphics(palette_access_group="background")
    sprite = target.legacy_tile_graphics(palette_access_group="sprite")

    assert (
        background.palette_access_group,
        background.num_palettes,
        background.usable_colors_per_palette,
        background.transparent_index,
        background.supports_h_flip,
        background.supports_v_flip,
    ) == ("background", 1, 4, None, False, False)
    assert (
        sprite.palette_access_group,
        sprite.num_palettes,
        sprite.usable_colors_per_palette,
        sprite.transparent_index,
        sprite.supports_h_flip,
        sprite.supports_v_flip,
    ) == ("sprite", 2, 3, 0, True, True)

    profile = SystemCapabilityProfile.from_console_registry(
        "game_boy", palette_access_group="sprite"
    )
    assert profile.palette_access_group == "sprite"
    assert profile.validate() == []


def test_genesis_implicit_projection_is_safe_and_snes_groups_are_explicit():
    genesis = get_console_target("genesis").legacy_tile_graphics()
    snes = get_console_target("snes")
    background = snes.legacy_tile_graphics(
        palette_access_group="background_4bpp_default"
    )
    sprite = snes.legacy_tile_graphics(palette_access_group="sprite")

    assert genesis.palette_access_group is None
    assert genesis.num_palettes == 4
    assert (background.num_palettes, background.total_palette_entries) == (8, 128)
    assert (sprite.num_palettes, sprite.total_palette_entries) == (8, 128)


def test_legacy_projection_rejects_an_unknown_palette_access_group():
    with pytest.raises(InvalidConsoleTargetError) as caught:
        get_console_target("nes").legacy_tile_graphics(
            palette_access_group="not_a_group"
        )

    assert caught.value.code == "unknown_palette_access_group"


@pytest.mark.parametrize(
    ("mutate", "expected_code"),
    [
        (
            lambda groups: groups[1].__setitem__("id", groups[0]["id"]),
            "duplicate_palette_access_group",
        ),
        (
            lambda groups: groups[1]["bank_indices"].__setitem__(0, 8),
            "palette_bank_index_out_of_range",
        ),
        (
            lambda groups: groups[0]["bank_indices"].pop(),
            "incomplete_palette_bank_coverage",
        ),
    ],
)
def test_registry_validation_rejects_invalid_palette_access_groups(
    mutate, expected_code
):
    data = deepcopy(get_console_registry().to_dict())
    groups = _mutable_registry_graphics(data, "nes")["palettes"]["access_groups"]
    mutate(groups)

    with pytest.raises(ConsoleRegistryError) as caught:
        ConsoleRegistry.from_dict(data)

    assert caught.value.code == expected_code


def test_console_registry_is_exposed_by_the_public_pipeline_api():
    import pipeline

    expected = {
        "ConsoleRegistry",
        "ConsoleTarget",
        "DisplayDomain",
        "PlaneMapCapabilities",
        "PlaneMapFragmentLayout",
        "UnknownConsoleError",
        "InvalidConsoleTargetError",
        "AmbiguousDisplayDomainError",
        "get_console_registry",
        "get_console_target",
        "compose_console_target",
        "get_plane_map_capabilities",
        "normalize_console_token",
        "canonical_console_json",
    }

    assert expected <= set(pipeline.__all__)
    assert pipeline.ConsoleRegistry is ConsoleRegistry
    assert pipeline.ConsoleTarget is ConsoleTarget
    assert pipeline.get_console_target is get_console_target
    assert pipeline.PlaneMapCapabilities is PlaneMapCapabilities
    assert pipeline.get_plane_map_capabilities is get_plane_map_capabilities
    assert pipeline.canonical_console_json is canonical_json


def test_registry_supports_documented_tools_pipeline_import_path():
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            "import tools.pipeline as p; "
            "assert p.get_console_target('Sega CD').target_id == "
            "'genesis+sega_cd'",
        ],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr


def test_both_pipeline_import_paths_share_registry_types_instances_and_packages():
    import configs
    import pipeline
    import tools
    import tools.configs
    import tools.pipeline as tools_pipeline

    assert pipeline.ConsoleRegistry is tools_pipeline.ConsoleRegistry is ConsoleRegistry
    assert pipeline.get_console_registry() is tools_pipeline.get_console_registry()
    assert pipeline.get_console_target("genesis") is tools_pipeline.get_console_target(
        "genesis"
    )
    assert configs is tools.configs
    assert configs.console_registry is tools.configs.console_registry


@pytest.mark.parametrize(
    "script",
    [
        (
            "import sys; sys.path.insert(0, 'tools'); "
            "import configs.console_registry; import tools.configs.console_registry; "
            "import tools; assert tools.configs.console_registry is "
            "configs.console_registry"
        ),
        (
            "import sys; sys.path.insert(0, 'tools'); "
            "import tools.configs.console_registry; import configs.console_registry; "
            "import configs; assert configs.console_registry is "
            "tools.configs.console_registry"
        ),
    ],
)
def test_qualified_console_registry_imports_work_in_both_orders(script):
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr


@pytest.mark.parametrize(
    "script",
    [
        (
            "import sys; sys.path.insert(0, 'tools'); import pipeline; "
            "import tools.pipeline; import pipeline.art_profiles; "
            "import tools.pipeline.art_profiles; "
            "assert pipeline is tools.pipeline; "
            "assert pipeline.art_profiles is tools.pipeline.art_profiles"
        ),
        (
            "import sys; sys.path.insert(0, 'tools'); import tools.pipeline; "
            "import pipeline; import tools.pipeline.art_profiles; "
            "import pipeline.art_profiles; assert pipeline is tools.pipeline; "
            "assert pipeline.art_profiles is tools.pipeline.art_profiles"
        ),
        (
            "import sys; sys.path.insert(0, 'tools'); import configs; "
            "import tools.configs; import configs.platform_limits; "
            "import tools.configs.platform_limits; assert configs is tools.configs; "
            "assert configs.platform_limits is tools.configs.platform_limits"
        ),
        (
            "import sys; sys.path.insert(0, 'tools'); import tools.configs; "
            "import configs; import tools.configs.platform_limits; "
            "import configs.platform_limits; assert configs is tools.configs; "
            "assert configs.platform_limits is tools.configs.platform_limits"
        ),
    ],
)
def test_package_and_stateful_leaf_imports_are_singular_in_both_orders(script):
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr


def test_pipeline_import_does_not_read_the_console_registry_artifact():
    script = (
        "import pathlib; original = pathlib.Path.open; "
        "pathlib.Path.open = lambda self, *args, **kwargs: "
        "(_ for _ in ()).throw(AssertionError('registry I/O during import')) "
        "if self.name == 'console_registry.v1.json' else "
        "original(self, *args, **kwargs); import tools.pipeline"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr


def test_platform_limits_script_entry_point_remains_directly_invocable():
    completed = subprocess.run(
        [sys.executable, "tools/configs/platform_limits.py", "nes"],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    assert "NES (MINIMAL)" in completed.stdout


def test_platform_specs_import_is_independent_of_the_process_working_directory(
    tmp_path,
):
    environment = os.environ.copy()
    python_paths = [str(REPO_ROOT), str(REPO_ROOT / "tools")]
    if environment.get("PYTHONPATH"):
        python_paths.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            "import tools.pipeline.platforms as p; "
            "assert p.PLATFORM_SPECS; "
            "assert p.PLATFORM_SPECS['genesis']['tiles']['max_per_bank'] == 2048",
        ],
        cwd=tmp_path,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr


def test_legacy_platform_spec_dicts_materialize_on_first_membership_and_json_use():
    script = (
        "import json; "
        "from tools.pipeline.cross_platform import "
        "PLATFORM_SPECS as c, Platform, PlatformSpec; "
        "materialized = dict(c); "
        "assert isinstance(materialized[Platform.GENESIS], PlatformSpec); "
        "assert tuple(materialized)[0] is Platform.GENESIS; "
        "assert isinstance(c, dict); assert Platform.GENESIS in c; "
        "assert Platform.GENESIS in c.copy(); "
        "from tools.pipeline.platforms import PLATFORM_SPECS as p; "
        "assert isinstance(p, dict); assert 'genesis' in p; "
        "assert 'genesis' in p.copy(); "
        "assert 'genesis' in json.loads(json.dumps(p))"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr


def test_cross_platform_lazy_dict_preserves_first_use_mutation_semantics():
    script = (
        "from tools.pipeline.cross_platform import "
        "_PlatformSpecRegistry, Platform; "
        "p = _PlatformSpecRegistry(); "
        "assert tuple(p)[0] is Platform.GENESIS; "
        "assert p.popitem()[0] is Platform.GAME_GEAR; "
        "p = _PlatformSpecRegistry(); "
        "removed = p.pop(Platform.GENESIS); "
        "assert removed.name == 'Sega Genesis'; "
        "assert Platform.GENESIS not in p; "
        "p = _PlatformSpecRegistry(); del p[Platform.GENESIS]; "
        "assert Platform.GENESIS not in p; "
        "p = _PlatformSpecRegistry(); p.clear(); "
        "assert not p; assert Platform.GENESIS not in p"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
