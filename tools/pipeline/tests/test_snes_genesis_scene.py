"""Exact contract coverage for the deterministic SNES-to-Genesis scene backend."""

from __future__ import annotations

import copy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys

import pytest
from PIL import Image


sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from pipeline.snes_genesis_scene import (
    MANIFEST_SCHEMA,
    SnesGenesisSceneError,
    SnesGenesisSceneLimits,
    composite_genesis_4bpp,
    convert_pinned_scene_files,
    convert_snes_to_genesis_scene,
    decode_genesis_cram_word,
    decode_genesis_tile,
    decode_snes_planar_tile,
    decode_snes_planar_tiles,
    genesis_name_word,
    load_pinned_scene_manifest,
    pack_genesis_sat_entry,
    pack_genesis_tile,
    sha256_bytes,
    snes_bgr555_to_genesis_word,
    write_scene_bundle,
)


REPO_ROOT = Path(__file__).resolve().parents[3]
CLI = REPO_ROOT / "tools" / "convert_snes_genesis_scene.py"

SNES_2BPP_VECTOR = bytes((0x55, 0x33)) + bytes(14)
SNES_3BPP_VECTOR = bytes((0x55, 0x33)) + bytes(14) + bytes((0x0F,)) + bytes(7)
SNES_4BPP_VECTOR = (
    bytes((0x55, 0x33, 0x55, 0x33))
    + bytes(12)
    + bytes((0x0F, 0x00, 0x0F, 0xFF))
    + bytes(12)
)

GENESIS_2BPP_VECTOR = bytes.fromhex("01 23 01 23") + bytes(28)
GENESIS_3BPP_VECTOR = bytes.fromhex("01 23 45 67") + bytes(28)
GENESIS_4BPP_VECTOR = bytes.fromhex("01 23 45 67 89 AB CD EF") + bytes(24)


def test_composite_genesis_4bpp_resolves_each_index_independently():
    background = bytes(range(256)) * 256
    foreground = bytes(ink for ink in range(256) for _ in range(256))
    result = composite_genesis_4bpp(background, foreground)

    def indices(data):
        return tuple(index for byte in data for index in divmod(byte, 16))

    expected = tuple(ink if ink else under
                     for under, ink in zip(indices(background), indices(foreground), strict=True))
    assert indices(result) == expected

    for base, overlay in ((b"", b""), (bytes(32), bytes(64)), (b"\x00", b"\x00")):
        with pytest.raises(SnesGenesisSceneError, match="equal buffers of whole"):
            composite_genesis_4bpp(base, overlay)


def _encode_snes_planar_tile(pixels: tuple[int, ...], bits_per_pixel: int) -> bytes:
    """Test-only inverse used to make easily inspected uniform fixtures."""

    assert len(pixels) == 64
    output = bytearray(bits_per_pixel * 8)
    for y in range(8):
        for x in range(8):
            value = pixels[y * 8 + x]
            assert 0 <= value < (1 << bits_per_pixel)
            for plane in range(bits_per_pixel):
                if not value & (1 << plane):
                    continue
                if plane < 2:
                    offset = y * 2 + plane
                elif bits_per_pixel == 3:
                    offset = 16 + y
                else:
                    offset = 16 + y * 2 + (plane - 2)
                output[offset] |= 1 << (7 - x)
    return bytes(output)


def _expected_preview_rgb() -> bytes:
    # A 2x2 hardware sprite stores tiles vertically first:
    # red, green is its left column; blue, white is its right column.
    rows = []
    for y in range(16):
        left = (255, 0, 0) if y < 8 else (0, 255, 0)
        right = (0, 0, 255) if y < 8 else (255, 255, 255)
        rows.extend((left * 8) + (right * 8))
    return bytes(rows)


EXPECTED_PREVIEW_RGB = _expected_preview_rgb()
EXPECTED_PREVIEW_SHA256 = sha256(EXPECTED_PREVIEW_RGB).hexdigest()


def _scene_inputs(*, pin_preview: bool = True) -> tuple[dict[str, bytes], dict]:
    four_bpp = SNES_4BPP_VECTOR + b"".join(
        _encode_snes_planar_tile((color,) * 64, 4) for color in range(1, 5)
    )
    palette_words = [0x0000, 0x001F, 0x03E0, 0x7C00, 0x7FFF] + [0] * 11
    sources = {
        "tiles2": SNES_2BPP_VECTOR,
        "tiles3": SNES_3BPP_VECTOR,
        "tiles4": four_bpp,
        "palette": b"".join(word.to_bytes(2, "little") for word in palette_words),
    }
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "asset": "mixed_scene",
        "sources": {
            "tiles2": {
                "format": "snes-planar-2bpp",
                "sha256": sha256_bytes(sources["tiles2"]),
            },
            "tiles3": {
                "format": "snes-planar-3bpp",
                "sha256": sha256_bytes(sources["tiles3"]),
            },
            "tiles4": {
                "format": "snes-planar-4bpp",
                "sha256": sha256_bytes(sources["tiles4"]),
            },
            "palette": {
                "format": "snes-cgram-le",
                "sha256": sha256_bytes(sources["palette"]),
            },
        },
        "requirements": {
            "tile_count": 7,
            "map_entries": 4,
            "sprite_count": 1,
            "target_preview_rgb_sha256": (
                EXPECTED_PREVIEW_SHA256 if pin_preview else None
            ),
        },
        "conversion": {
            "tile_width": 8,
            "tile_height": 8,
            "bit_order": "msb-left",
            "genesis_nibble_order": "high-left",
            "palette_quantization": "nearest-5to3",
            "snes_index_policy": "identity",
            "resize": False,
            "dither": False,
            "deduplicate": False,
        },
        "tiles": [
            {"source": "tiles2", "index": 0},
            {"source": "tiles3", "index": 0},
            {"source": "tiles4", "index": 0},
            {"source": "tiles4", "index": 1},
            {"source": "tiles4", "index": 2},
            {"source": "tiles4", "index": 3},
            {"source": "tiles4", "index": 4},
        ],
        "palettes": [
            {
                "name": "main",
                "source": "palette",
                "first_color": 0,
                "color_count": 16,
                "target_slot": 0,
            }
        ],
        "map": {
            "width": 2,
            "height": 2,
            "entries": [
                {
                    "tile": 0,
                    "palette": 0,
                    "priority": False,
                    "h_flip": False,
                    "v_flip": False,
                }
                for _ in range(4)
            ],
        },
        "sprites": [
            {
                "x": 0,
                "y": 0,
                "width_tiles": 2,
                "height_tiles": 2,
                "tile": 3,
                "palette": 0,
                "priority": False,
                "h_flip": False,
                "v_flip": False,
            }
        ],
        "target": {
            "vram_tile_base": 0,
            "horizontal_mode": "H32",
            "display_height": 224,
            "preview_width": 16,
            "preview_height": 16,
            "backdrop_cram_index": 0,
        },
    }
    return sources, manifest


def _convert(sources: dict[str, bytes], manifest: dict):
    return convert_snes_to_genesis_scene(
        sources,
        manifest,
        manifest_sha256="ab" * 32,
    )


def _sprite_entry(
    *,
    x: int = -128,
    y: int = -128,
    width_tiles: int = 1,
    height_tiles: int = 1,
    tile: int = 3,
) -> dict:
    return {
        "x": x,
        "y": y,
        "width_tiles": width_tiles,
        "height_tiles": height_tiles,
        "tile": tile,
        "palette": 0,
        "priority": False,
        "h_flip": False,
        "v_flip": False,
    }


@pytest.mark.parametrize(
    ("source", "bits_per_pixel", "pixels", "genesis"),
    [
        (
            SNES_2BPP_VECTOR,
            2,
            tuple(range(4)) * 2 + (0,) * 56,
            GENESIS_2BPP_VECTOR,
        ),
        (
            SNES_3BPP_VECTOR,
            3,
            tuple(range(8)) + (0,) * 56,
            GENESIS_3BPP_VECTOR,
        ),
        (
            SNES_4BPP_VECTOR,
            4,
            tuple(range(8)) + tuple(range(8, 16)) + (0,) * 48,
            GENESIS_4BPP_VECTOR,
        ),
    ],
)
def test_snes_planar_vectors_are_byte_exact(source, bits_per_pixel, pixels, genesis):
    assert decode_snes_planar_tile(source, bits_per_pixel) == pixels
    assert decode_snes_planar_tiles(source + source, bits_per_pixel) == (pixels, pixels)
    assert pack_genesis_tile(pixels) == genesis


def test_nonzero_high_bit_policy_preserves_transparency_and_uses_upper_bank():
    sources, manifest = _scene_inputs(pin_preview=False)
    for name in ("tiles2", "tiles4"):
        del sources[name]
        del manifest["sources"][name]
    manifest["requirements"].update({"tile_count": 1, "map_entries": 1, "sprite_count": 0})
    manifest["conversion"]["snes_index_policy"] = "nonzero-high-bit"
    manifest["tiles"] = [{"source": "tiles3", "index": 0}]
    manifest["map"] = {
        "width": 1,
        "height": 1,
        "entries": [{
            "tile": 0,
            "palette": 0,
            "priority": False,
            "h_flip": False,
            "v_flip": False,
        }],
    }
    manifest["sprites"] = []
    bundle = _convert(sources, manifest)
    assert bundle.tiles_data == bytes.fromhex("09 AB CD EF") + bytes(28)


def test_nonzero_high_bit_policy_moves_source_palette_into_the_upper_bank():
    sources, manifest = _scene_inputs(pin_preview=False)
    for name in ("tiles2", "tiles4"):
        del sources[name]
        del manifest["sources"][name]
    manifest["requirements"].update({"tile_count": 1, "map_entries": 1, "sprite_count": 0})
    manifest["conversion"]["snes_index_policy"] = "nonzero-high-bit"
    manifest["tiles"] = [{"source": "tiles3", "index": 0}]
    manifest["map"] = {
        "width": 1,
        "height": 1,
        "entries": [{
            "tile": 0,
            "palette": 0,
            "priority": False,
            "h_flip": False,
            "v_flip": False,
        }],
    }
    manifest["sprites"] = []
    bundle = _convert(sources, manifest)
    words = [int.from_bytes(bundle.cram_data[index:index + 2], "big") for index in range(0, 32, 2)]
    source_words = [
        int.from_bytes(sources["palette"][index:index + 2], "little")
        for index in range(0, 16, 2)
    ]
    assert words[0] == snes_bgr555_to_genesis_word(source_words[0], quantization="nearest-5to3")
    assert words[1:9] == [0] * 8
    assert words[9:16] == [
        snes_bgr555_to_genesis_word(word, quantization="nearest-5to3")
        for word in source_words[1:8]
    ]


def test_nonzero_high_bit_policy_rejects_four_bpp_source():
    sources, manifest = _scene_inputs(pin_preview=False)
    manifest["conversion"]["snes_index_policy"] = "nonzero-high-bit"
    with pytest.raises(SnesGenesisSceneError, match="requires 2bpp or 3bpp"):
        _convert(sources, manifest)


@pytest.mark.parametrize(
    ("bits_per_pixel", "whole_tile"),
    [(2, SNES_2BPP_VECTOR), (3, SNES_3BPP_VECTOR), (4, SNES_4BPP_VECTOR)],
)
def test_snes_planar_decoder_rejects_partial_and_empty_payloads(
    bits_per_pixel, whole_tile
):
    with pytest.raises(SnesGenesisSceneError, match="multiple"):
        decode_snes_planar_tiles(whole_tile + b"\x00", bits_per_pixel)
    with pytest.raises(SnesGenesisSceneError, match="exactly"):
        decode_snes_planar_tile(whole_tile[:-1], bits_per_pixel)
    with pytest.raises(SnesGenesisSceneError, match="must not be empty"):
        decode_snes_planar_tiles(b"", bits_per_pixel)


def test_genesis_high_nibble_pack_roundtrips_exactly():
    pixels = tuple(range(16)) * 4
    packed = bytes.fromhex("01 23 45 67 89 AB CD EF") * 4
    assert pack_genesis_tile(pixels) == packed
    assert decode_genesis_tile(packed) == pixels


@pytest.mark.parametrize("bad_value", [-1, 16, True, 1.5])
def test_genesis_tile_packer_rejects_bad_indices(bad_value):
    pixels = [0] * 64
    pixels[17] = bad_value
    with pytest.raises(SnesGenesisSceneError, match="indices"):
        pack_genesis_tile(pixels)


@pytest.mark.parametrize("length", [0, 63, 65])
def test_genesis_tile_packer_rejects_wrong_pixel_count(length):
    with pytest.raises(SnesGenesisSceneError, match="exactly 64"):
        pack_genesis_tile([0] * length)


@pytest.mark.parametrize(
    ("snes_word", "genesis_word"),
    [
        (0x0000, 0x0000),
        (0x001F, 0x000E),
        (0x03E0, 0x00E0),
        (0x7C00, 0x0E00),
        (0x7FFF, 0x0EEE),
        (0x7083, 0x0C22),
    ],
)
def test_nearest_palette_quantization_has_exact_cram_goldens(
    snes_word, genesis_word
):
    assert snes_bgr555_to_genesis_word(snes_word) == genesis_word


def test_truncate_palette_quantization_is_explicit_and_distinguishable():
    assert snes_bgr555_to_genesis_word(
        0x7083, quantization="truncate-msb"
    ) == 0x0E20
    assert decode_genesis_cram_word(0x0C22) == (36, 36, 219)
    with pytest.raises(SnesGenesisSceneError, match="quantization"):
        snes_bgr555_to_genesis_word(0, quantization="implicit")


def test_decode_genesis_cram_word_rounds_not_floors():
    # Regression pin for the floor-division bug: index 6 of the 3-bit
    # channel grid must decode to the true rounded value 219, never the
    # old floor-divided 218 -- word 0x0C22 has blue index 6
    # (round(6*255/7)=219; floor(6*255/7)=218).
    assert decode_genesis_cram_word(0x0C22) == (36, 36, 219)
    assert decode_genesis_cram_word(0x0C22) != (36, 36, 218)
    # Full grid, every index, must match the rounded reference exactly.
    expected_levels = (0, 36, 73, 109, 146, 182, 219, 255)
    for index, expected in enumerate(expected_levels):
        word = (index << 1) | (index << 5) | (index << 9)
        assert decode_genesis_cram_word(word) == (expected, expected, expected)


def test_genesis_name_word_golden_and_strict_fields():
    assert genesis_name_word(
        0x345, palette=2, priority=True, h_flip=True, v_flip=True
    ) == 0xDB45
    with pytest.raises(SnesGenesisSceneError, match="tile_index"):
        genesis_name_word(0x800)
    with pytest.raises(SnesGenesisSceneError, match="palette"):
        genesis_name_word(0, palette=4)


def test_genesis_sat_entry_basic_and_rich_goldens():
    assert pack_genesis_sat_entry(
        x=0,
        y=0,
        width_tiles=1,
        height_tiles=1,
        tile_index=0,
        palette=0,
        priority=False,
        h_flip=False,
        v_flip=False,
        link=0,
    ) == bytes.fromhex("00 80 00 00 00 00 00 80")
    assert pack_genesis_sat_entry(
        x=100,
        y=80,
        width_tiles=4,
        height_tiles=3,
        tile_index=0x345,
        palette=2,
        priority=True,
        h_flip=True,
        v_flip=True,
        link=7,
    ) == bytes.fromhex("00 D0 0E 07 DB 45 00 E4")


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"x": 384}, "sprite x"),
        ({"y": 896}, "sprite y"),
        ({"width_tiles": 5}, "width_tiles"),
        ({"link": 128}, "sprite link"),
    ],
)
def test_genesis_sat_entry_rejects_wrapping_fields(overrides, message):
    values = {
        "x": 0,
        "y": 0,
        "width_tiles": 1,
        "height_tiles": 1,
        "tile_index": 0,
        "palette": 0,
        "priority": False,
        "h_flip": False,
        "v_flip": False,
        "link": 0,
    }
    values.update(overrides)
    with pytest.raises(SnesGenesisSceneError, match=message):
        pack_genesis_sat_entry(**values)


def test_mixed_source_scene_emits_exact_payloads_and_color_target_preview():
    sources, manifest = _scene_inputs()
    bundle = _convert(sources, manifest)

    expected_tiles = (
        GENESIS_2BPP_VECTOR
        + GENESIS_3BPP_VECTOR
        + GENESIS_4BPP_VECTOR
        + bytes((0x11,)) * 32
        + bytes((0x22,)) * 32
        + bytes((0x33,)) * 32
        + bytes((0x44,)) * 32
    )
    expected_cram_words = [0x0000, 0x000E, 0x00E0, 0x0E00, 0x0EEE] + [0] * 59
    expected_cram = b"".join(word.to_bytes(2, "big") for word in expected_cram_words)
    assert bundle.tiles_data == expected_tiles
    assert bundle.cram_data == expected_cram
    assert bundle.map_data == bytes(8)
    assert bundle.sat_data == bytes.fromhex("00 80 05 00 00 03 00 80")

    with Image.open(BytesIO(bundle.preview_png)) as preview:
        preview.load()
        assert preview.mode == "RGB"
        assert preview.size == (16, 16)
        assert preview.tobytes() == EXPECTED_PREVIEW_RGB
        assert preview.getpixel((0, 0)) == (255, 0, 0)
        assert preview.getpixel((0, 8)) == (0, 255, 0)
        assert preview.getpixel((8, 0)) == (0, 0, 255)
        assert preview.getpixel((8, 8)) == (255, 255, 255)

    assert bundle.report["preview_rgb_sha256"] == EXPECTED_PREVIEW_SHA256
    assert bundle.report["preview_pin_verified"] is True
    metadata = json.loads(bundle.metadata_json)
    assert metadata["preview"] == {
        "expected_rgb_sha256": EXPECTED_PREVIEW_SHA256,
        "pin_verified": True,
        "rgb_sha256": EXPECTED_PREVIEW_SHA256,
    }
    deployment = metadata["runtime_deployment"]
    assert deployment["schema"] == "ardk.genesis-scene-deployment.v1"
    assert deployment["state"] == "runtime-ready"
    assert deployment["approval"] == {
        "method": "tracked-target-preview-rgb-sha256",
        "sha256": EXPECTED_PREVIEW_SHA256,
        "verified": True,
    }
    assert deployment["residency"]["ranges"] == [
        {
            "bank_index": 0,
            "byte_length": 32,
            "color_count": 16,
            "cram_start": 0,
            "sha256": sha256_bytes(expected_cram[:32]),
            "source_offset_bytes": 0,
        }
    ]
    assert set(
        deployment["color_effects"]["shadow_highlight"]["modes"]
    ) == {"normal", "shadow", "highlight"}
    assert bundle.metadata_json == json.dumps(metadata, indent=2, sort_keys=True) + "\n"
    assert metadata["artifacts"]["tiles"] == {
        "bytes": len(expected_tiles),
        "sha256": sha256_bytes(expected_tiles),
    }


def test_unpinned_preview_cannot_become_a_runtime_scene_deployment():
    sources, manifest = _scene_inputs(pin_preview=False)
    metadata = json.loads(_convert(sources, manifest).metadata_json)

    deployment = metadata["runtime_deployment"]
    assert deployment["state"] == "proof-only-unapproved"
    assert deployment["approval"] == {
        "method": "tracked-target-preview-rgb-sha256",
        "sha256": None,
        "verified": False,
    }


def test_plane_color_zero_is_transparent_and_does_not_claim_priority():
    sources, manifest = _scene_inputs(pin_preview=False)
    manifest["requirements"]["map_entries"] = 1
    manifest["map"] = {
        "width": 1,
        "height": 1,
        "entries": [
            {
                "tile": 0,
                "palette": 0,
                "priority": True,
                "h_flip": False,
                "v_flip": False,
            }
        ],
    }
    manifest["sprites"] = [
        {
            "x": 0,
            "y": 0,
            "width_tiles": 1,
            "height_tiles": 1,
            "tile": 6,
            "palette": 0,
            "priority": False,
            "h_flip": False,
            "v_flip": False,
        }
    ]
    manifest["target"]["preview_width"] = 8
    manifest["target"]["preview_height"] = 8

    bundle = _convert(sources, manifest)
    with Image.open(BytesIO(bundle.preview_png)) as preview:
        preview.load()
        # The low-priority white sprite shows through priority-plane zeroes,
        # while nonzero priority-plane pixels remain red, green, and blue.
        assert [preview.getpixel((x, 0)) for x in range(8)] == [
            (255, 255, 255),
            (255, 0, 0),
            (0, 255, 0),
            (0, 0, 255),
            (255, 255, 255),
            (255, 0, 0),
            (0, 255, 0),
            (0, 0, 255),
        ]
        assert all(
            preview.getpixel((x, y)) == (255, 255, 255)
            for y in range(1, 8)
            for x in range(8)
        )


@pytest.mark.parametrize(
    ("horizontal_mode", "sprite_limit"),
    [("H32", 64), ("H40", 80)],
)
def test_horizontal_modes_accept_their_exact_total_sprite_caps(
    horizontal_mode, sprite_limit
):
    sources, manifest = _scene_inputs(pin_preview=False)
    manifest["target"]["horizontal_mode"] = horizontal_mode
    manifest["requirements"]["sprite_count"] = sprite_limit
    manifest["sprites"] = [_sprite_entry() for _ in range(sprite_limit)]

    bundle = _convert(sources, manifest)
    assert len(bundle.sat_data) == sprite_limit * 8
    metadata = json.loads(bundle.metadata_json)
    assert metadata["counts"]["sprites"] == sprite_limit
    assert metadata["payload_layout"]["sat"]["logical_entries"] == sprite_limit
    assert metadata["payload_layout"]["sat"]["payload_records"] == sprite_limit


@pytest.mark.parametrize(
    ("horizontal_mode", "sprite_count", "message"),
    [
        ("H32", 65, "H32 hardware count limit"),
        ("H40", 81, "requirements.sprite_count"),
    ],
)
def test_horizontal_modes_reject_the_first_sprite_past_their_total_caps(
    horizontal_mode, sprite_count, message
):
    sources, manifest = _scene_inputs(pin_preview=False)
    manifest["target"]["horizontal_mode"] = horizontal_mode
    manifest["requirements"]["sprite_count"] = sprite_count
    manifest["sprites"] = [_sprite_entry() for _ in range(sprite_count)]
    with pytest.raises(SnesGenesisSceneError, match=message):
        _convert(sources, manifest)


@pytest.mark.parametrize(
    ("horizontal_mode", "scanline_limit"),
    [("H32", 16), ("H40", 20)],
)
def test_horizontal_modes_enforce_per_scanline_sprite_count(
    horizontal_mode, scanline_limit
):
    sources, manifest = _scene_inputs(pin_preview=False)
    manifest["target"]["horizontal_mode"] = horizontal_mode
    manifest["requirements"]["sprite_count"] = scanline_limit
    manifest["sprites"] = [
        _sprite_entry(y=0) for _ in range(scanline_limit)
    ]
    assert len(_convert(sources, manifest).sat_data) == scanline_limit * 8

    manifest["requirements"]["sprite_count"] = scanline_limit + 1
    manifest["sprites"].append(_sprite_entry(y=0))
    with pytest.raises(
        SnesGenesisSceneError,
        match=rf"{horizontal_mode} per-scanline count limit",
    ):
        _convert(sources, manifest)


@pytest.mark.parametrize(
    ("horizontal_mode", "sprites_at_pixel_limit"),
    [("H32", 8), ("H40", 10)],
)
def test_horizontal_modes_enforce_per_scanline_sprite_pixel_budget(
    horizontal_mode, sprites_at_pixel_limit
):
    sources, manifest = _scene_inputs(pin_preview=False)
    manifest["target"]["horizontal_mode"] = horizontal_mode
    manifest["requirements"]["sprite_count"] = sprites_at_pixel_limit
    manifest["sprites"] = [
        _sprite_entry(y=0, width_tiles=4)
        for _ in range(sprites_at_pixel_limit)
    ]
    assert len(_convert(sources, manifest).sat_data) == sprites_at_pixel_limit * 8

    manifest["requirements"]["sprite_count"] = sprites_at_pixel_limit + 1
    manifest["sprites"].append(_sprite_entry(y=0, width_tiles=4))
    with pytest.raises(
        SnesGenesisSceneError,
        match=rf"{horizontal_mode} per-scanline pixel limit",
    ):
        _convert(sources, manifest)


@pytest.mark.parametrize(
    ("horizontal_mode", "display_height", "preview_width"),
    [("H32", 224, 256), ("H40", 240, 320)],
)
def test_preview_accepts_mode_width_and_display_height_boundaries(
    horizontal_mode, display_height, preview_width
):
    sources, manifest = _scene_inputs(pin_preview=False)
    manifest["target"].update(
        {
            "horizontal_mode": horizontal_mode,
            "display_height": display_height,
            "preview_width": preview_width,
            "preview_height": display_height,
        }
    )
    bundle = _convert(sources, manifest)
    with Image.open(BytesIO(bundle.preview_png)) as preview:
        assert preview.size == (preview_width, display_height)


@pytest.mark.parametrize(
    ("updates", "message"),
    [
        ({"horizontal_mode": "H32", "preview_width": 257}, "target.preview_width"),
        ({"horizontal_mode": "H40", "preview_width": 321}, "target.preview_width"),
        ({"display_height": 224, "preview_height": 225}, "target.preview_height"),
        ({"display_height": 240, "preview_height": 241}, "target.preview_height"),
        ({"display_height": 225}, "target.display_height"),
        ({"horizontal_mode": "H36"}, "target.horizontal_mode"),
    ],
)
def test_preview_rejects_mode_and_display_bounds(updates, message):
    sources, manifest = _scene_inputs(pin_preview=False)
    manifest["target"].update(updates)
    with pytest.raises(SnesGenesisSceneError, match=message):
        _convert(sources, manifest)


def test_zero_logical_sprites_emit_an_offscreen_sat_terminator_and_metadata():
    sources, manifest = _scene_inputs(pin_preview=False)
    manifest["requirements"]["sprite_count"] = 0
    manifest["sprites"] = []

    bundle = _convert(sources, manifest)
    assert bundle.sat_data == bytes.fromhex("00 00 00 00 00 00 00 00")
    metadata = json.loads(bundle.metadata_json)
    assert metadata["counts"]["sprites"] == 0
    assert metadata["payload_layout"]["sat"] == {
        "index_base": 0,
        "logical_entries": 0,
        "payload_records": 1,
        "record_bytes": 8,
        "word_endian": "big",
    }
    assert metadata["artifacts"]["sat"] == {
        "bytes": 8,
        "sha256": sha256_bytes(bytes(8)),
    }
    assert bundle.report["artifacts"]["sat"] == metadata["artifacts"]["sat"]


def test_source_and_target_preview_pins_are_enforced():
    sources, manifest = _scene_inputs()
    changed_sources = dict(sources)
    changed_sources["tiles2"] = b"\x00" + sources["tiles2"][1:]
    with pytest.raises(SnesGenesisSceneError, match="source 'tiles2' SHA-256 mismatch"):
        _convert(changed_sources, manifest)

    bad_preview = copy.deepcopy(manifest)
    bad_preview["requirements"]["target_preview_rgb_sha256"] = "00" * 32
    with pytest.raises(SnesGenesisSceneError, match="target_preview_rgb_sha256 mismatch"):
        _convert(sources, bad_preview)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda manifest: manifest.update({"mystery": True}),
        lambda manifest: manifest["conversion"].update({"merge": False}),
        lambda manifest: manifest["tiles"][0].update({"address": 0x1234}),
    ],
)
def test_manifest_rejects_unknown_fields_at_every_level(mutate):
    sources, manifest = _scene_inputs()
    mutate(manifest)
    with pytest.raises(SnesGenesisSceneError, match="unsupported field"):
        _convert(sources, manifest)


@pytest.mark.parametrize(
    ("limits", "message"),
    [
        (SnesGenesisSceneLimits(max_tiles=6), "tile_count"),
        (SnesGenesisSceneLimits(max_source_bytes=31), "source file"),
        (SnesGenesisSceneLimits(max_preview_pixels=255), "preview"),
        (SnesGenesisSceneLimits(max_output_bytes=100), "generated artifacts"),
    ],
)
def test_scene_conversion_honors_resource_limits(limits, message):
    sources, manifest = _scene_inputs()
    with pytest.raises(SnesGenesisSceneError, match=message):
        convert_snes_to_genesis_scene(
            sources,
            manifest,
            manifest_sha256="ab" * 32,
            limits=limits,
        )


def test_resource_limits_cannot_exceed_hard_safety_caps():
    with pytest.raises(SnesGenesisSceneError, match="safe maximum"):
        SnesGenesisSceneLimits(max_tiles=2049)
    with pytest.raises(SnesGenesisSceneError, match="positive integer"):
        SnesGenesisSceneLimits(max_sprites=0)


def test_pinned_manifest_loader_rejects_wrong_hash_and_duplicate_keys(tmp_path):
    _sources, manifest = _scene_inputs()
    manifest_path = tmp_path / "scene.json"
    manifest_data = (json.dumps(manifest, sort_keys=True) + "\n").encode()
    manifest_path.write_bytes(manifest_data)
    expected_hash = sha256_bytes(manifest_data)

    loaded, actual_hash = load_pinned_scene_manifest(manifest_path, expected_hash)
    assert loaded == manifest
    assert actual_hash == expected_hash
    with pytest.raises(SnesGenesisSceneError, match="manifest SHA-256 mismatch"):
        load_pinned_scene_manifest(manifest_path, "00" * 32)

    duplicate_path = tmp_path / "duplicate.json"
    duplicate_data = b'{"schema":"one","schema":"two"}'
    duplicate_path.write_bytes(duplicate_data)
    with pytest.raises(SnesGenesisSceneError, match="duplicate object key"):
        load_pinned_scene_manifest(duplicate_path, sha256_bytes(duplicate_data))


def test_pinned_file_conversion_and_bundle_writes_are_deterministic(tmp_path):
    sources, manifest = _scene_inputs()
    source_paths = {}
    for name, data in sources.items():
        path = tmp_path / f"{name}.bin"
        path.write_bytes(data)
        source_paths[name] = path
    manifest_path = tmp_path / "scene.json"
    manifest_data = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    manifest_path.write_bytes(manifest_data)
    manifest_hash = sha256_bytes(manifest_data)

    first = convert_pinned_scene_files(source_paths, manifest_path, manifest_hash)
    second = convert_pinned_scene_files(source_paths, manifest_path, manifest_hash)
    assert first == second

    first_paths = write_scene_bundle(first, tmp_path / "first")
    second_paths = write_scene_bundle(second, tmp_path / "second")
    assert set(first_paths) == set(second_paths) == {
        "tiles", "cram", "map", "sat", "metadata", "preview"
    }
    for artifact in first_paths:
        assert first_paths[artifact].name == second_paths[artifact].name
        assert first_paths[artifact].read_bytes() == second_paths[artifact].read_bytes()


def _write_cli_scene(tmp_path: Path) -> tuple[list[str], Path]:
    sources, manifest = _scene_inputs()
    arguments = []
    for name in sorted(sources):
        path = tmp_path / f"{name}.bin"
        path.write_bytes(sources[name])
        arguments.extend(("--source", f"{name}={path}"))
    manifest_path = tmp_path / "scene.json"
    manifest_data = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    manifest_path.write_bytes(manifest_data)
    output_dir = tmp_path / "generated"
    arguments.extend(
        (
            "--manifest",
            str(manifest_path),
            "--manifest-sha256",
            sha256_bytes(manifest_data),
            "--output-dir",
            str(output_dir),
        )
    )
    return arguments, output_dir


def test_cli_is_dry_run_by_default_and_writes_only_when_requested(tmp_path):
    arguments, output_dir = _write_cli_scene(tmp_path)
    dry_run = subprocess.run(
        [sys.executable, str(CLI), *arguments],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert dry_run.returncode == 0, dry_run.stderr
    assert '"preview_pin_verified": true' in dry_run.stdout
    assert "DRY RUN: pass --no-dry-run" in dry_run.stdout
    assert not output_dir.exists()

    write_run = subprocess.run(
        [sys.executable, str(CLI), *arguments, "--no-dry-run"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert write_run.returncode == 0, write_run.stderr
    assert "DRY RUN" not in write_run.stdout
    assert "Wrote mixed_scene.tiles.bin" in write_run.stdout
    assert {path.name for path in output_dir.iterdir()} == {
        "mixed_scene.tiles.bin",
        "mixed_scene.cram.bin",
        "mixed_scene.map.bin",
        "mixed_scene.sat.bin",
        "mixed_scene.metadata.json",
        "mixed_scene.preview.png",
    }
