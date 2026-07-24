"""PC Engine platform-config coverage: image export through pce_format.

The legacy PCEngineConfig stub delegated background tiles to the SNES
encoder (layout-equivalent by coincidence, documented as sprites — wrong on
both counts) and had no sprite export at all. These tests pin the platform
config to the canonical ``pipeline.pce_format`` codec.
"""

from __future__ import annotations

from pathlib import Path
import random
import sys

import pytest
from PIL import Image

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.pce_format import (  # noqa: E402
    decode_palette_entry,
    encode_bg_tile,
    encode_sprite_cell,
)
from pipeline.platforms import PCEngineConfig, get_platform  # noqa: E402


def _indexed_image(width: int, height: int, seed: int = 7) -> Image.Image:
    # Random (not arithmetic) pixel values: an earlier arithmetic formula
    # here accidentally made the tile at (tx=1, ty=0) byte-identical to the
    # tile at (tx=0, ty=1) for a 16x16 image (shifting x or y by 8 each
    # added the same +8 mod 16 to every pixel), which let a tx/ty loop-order
    # mutation in generate_tile_data slip past this test undetected.
    rng = random.Random(seed)
    img = Image.new("P", (width, height))
    img.putdata([rng.randrange(16) for _ in range(width * height)])
    return img


def _pixels(img: Image.Image) -> list[list[int]]:
    data = list(img.getdata())
    w, h = img.size
    return [[data[y * w + x] & 0x0F for x in range(w)] for y in range(h)]


def test_platform_registry_resolves_pce_aliases():
    for alias in ("pce", "pcengine", "turbografx"):
        assert get_platform(alias) is PCEngineConfig


def test_identity_metadata_is_populated():
    assert PCEngineConfig.full_name == "NEC PC Engine / TurboGrafx-16"
    assert PCEngineConfig.manufacturer == "NEC"
    assert PCEngineConfig.year == 1987
    assert PCEngineConfig.screen_width == 256
    assert PCEngineConfig.screen_height == 239
    assert PCEngineConfig.max_sprites_total == 64
    assert PCEngineConfig.max_sprites_per_line == 16


def test_tile_data_matches_the_canonical_bg_codec():
    img = _indexed_image(16, 16)
    data = PCEngineConfig.generate_tile_data(img)
    assert len(data) == 4 * 32
    grid = _pixels(img)
    expected = bytearray()
    for ty in range(2):
        for tx in range(2):
            tile = [row[tx * 8 : tx * 8 + 8] for row in grid[ty * 8 : ty * 8 + 8]]
            expected.extend(encode_bg_tile(tile))
    assert data == bytes(expected)


def test_sprite_data_matches_the_canonical_cell_codec():
    # 2x2 cells (not 1 row): a cy/cx loop-order bug is invisible with only
    # one cell row, the same gap the bg-tile test fixture had.
    img = _indexed_image(32, 32, seed=3)
    data = PCEngineConfig.generate_sprite_data(img)
    assert len(data) == 4 * 128
    grid = _pixels(img)
    expected = bytearray()
    for cy in range(2):
        for cx in range(2):
            cell = [row[cx * 16 : cx * 16 + 16] for row in grid[cy * 16 : cy * 16 + 16]]
            expected.extend(encode_sprite_cell(cell))
    assert data == bytes(expected)


def test_sprite_data_rejects_non_cell_dimensions():
    with pytest.raises(ValueError, match="valid hardware sprite composite size"):
        PCEngineConfig.generate_sprite_data(_indexed_image(24, 16))


def test_valid_sprite_sizes_constant_matches_the_real_hardware_composites():
    # HuC6270 SATB encodes sprite width as 1 bit (16 or 32) and height as a
    # 2-bit field (16/32/48/64) -- exactly 8 valid single-sprite composites.
    # Not enumerated anywhere else in the codebase before this fix (was
    # prose in generate_sprite_data's docstring only).
    assert PCEngineConfig.VALID_SPRITE_SIZES == frozenset({
        (16, 16), (16, 32), (16, 48), (16, 64),
        (32, 16), (32, 32), (32, 48), (32, 64),
    })


@pytest.mark.parametrize("width,height", sorted(PCEngineConfig.VALID_SPRITE_SIZES))
def test_sprite_data_accepts_every_valid_hardware_composite_size(width, height):
    img = _indexed_image(width, height, seed=width * 100 + height)
    data = PCEngineConfig.generate_sprite_data(img)
    assert len(data) == (width // 16) * (height // 16) * 128


@pytest.mark.parametrize("width,height", [
    (48, 48),  # tiles cleanly into 16x16 cells, but width=48 is not a real hardware width
    (64, 16),  # width=64 exceeds the max hardware sprite width (32)
    (16, 80),  # height=80 is a 16-multiple but not in the valid {16,32,48,64} set
    (32, 96),  # height=96 likewise not a real hardware height
])
def test_sprite_data_rejects_16_multiple_but_hardware_invalid_composite(width, height):
    # These are the exact cases the old `width % 16 or height % 16` guard
    # silently ACCEPTED (not even a fallback -- a genuine wrong-format
    # accept), producing sprite-cell-formatted bytes for a composite size
    # no real PCE hardware sprite can be. Found by an independent Codex
    # adversarial review of the CLI-wiring commits.
    with pytest.raises(ValueError, match="valid hardware sprite composite size"):
        PCEngineConfig.generate_sprite_data(_indexed_image(width, height))


def test_palette_rgb_uses_full_range_scaling():
    # Channel value 7 must scale to 255, not the legacy 252 (7 * 36).
    white = PCEngineConfig.get_palette_rgb([0b111_111_111])[0]
    assert white == (255, 255, 255)
    # Word 0b101_011_110: g=5, r=3, b=6 -> rounded 255*v/7 per channel.
    g, r, b = decode_palette_entry(0b101_011_110)
    rgb = PCEngineConfig.get_palette_rgb([0b101_011_110])[0]
    assert rgb == (round(r * 255 / 7), round(g * 255 / 7), round(b * 255 / 7))


def test_default_palette_entries_are_valid_9bit_words():
    assert len(PCEngineConfig.default_palette) == 16
    for word in PCEngineConfig.default_palette:
        assert 0 <= word <= 511


def test_generate_sprite_or_tile_data_prefers_sprite_cell_format_for_16_multiple_sizes():
    from pipeline.processing import SpriteConverter

    img = _indexed_image(16, 16, seed=11)
    converter = SpriteConverter(platform=PCEngineConfig)

    result = converter.generate_sprite_or_tile_data(img)

    assert result == PCEngineConfig.generate_sprite_data(img)
    # Both are 128 bytes for a 16x16 image, but the sprite-cell (plane-
    # sequential) and bg-tile (row-interleaved-plane) layouts diverge in
    # content for non-degenerate pixels -- assert inequality explicitly so
    # a mutation that silently ignores the hasattr branch is caught.
    assert result != PCEngineConfig.generate_tile_data(img)


def test_generate_sprite_or_tile_data_falls_back_when_not_multiple_of_16():
    from pipeline.processing import SpriteConverter

    img = _indexed_image(24, 24, seed=12)
    converter = SpriteConverter(platform=PCEngineConfig)

    result = converter.generate_sprite_or_tile_data(img)

    assert result == PCEngineConfig.generate_tile_data(img)


def test_generate_sprite_or_tile_data_propagates_error_for_hardware_invalid_composite():
    # 48x48 tiles cleanly into 16x16 cells (so the dispatcher's own
    # width%16==0/height%16==0 check passes and it calls generate_sprite_data
    # directly), but 48 is not a real PCE hardware sprite width -- the
    # dispatcher must let generate_sprite_data's rejection propagate, not
    # silently downgrade to background-tile-format bytes labeled as a
    # sprite (the bug an independent Codex review flagged).
    from pipeline.processing import SpriteConverter

    img = _indexed_image(48, 48, seed=48)
    converter = SpriteConverter(platform=PCEngineConfig)

    with pytest.raises(ValueError, match="valid hardware sprite composite size"):
        converter.generate_sprite_or_tile_data(img)


def test_generate_sprite_or_tile_data_falls_back_for_platforms_without_sprite_cells():
    from pipeline.platforms import NESConfig
    from pipeline.processing import SpriteConverter

    img = _indexed_image(16, 16, seed=13)
    converter = SpriteConverter(platform=NESConfig)

    result = converter.generate_sprite_or_tile_data(img)

    assert result == NESConfig.generate_tile_data(img)


def test_platform_registry_resolves_pce_via_get_platform_for_all_cli_aliases():
    for alias in ("pce", "pcengine", "turbografx", "tg16"):
        assert get_platform(alias) is PCEngineConfig
