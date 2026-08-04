"""Byte-exact coverage for the NES source-format codec.

Format ground truth:
- The 2bpp planar tile layout (plane 0 in bytes 0-7, plane 1 in bytes 8-15,
  bit 7 leftmost) is the NES PPU pattern-table encoding, cross-checked
  against the zelda1-pce port's convert-nes2bpp.ps1, whose output is
  byte-verified in MesenCE against real gameplay.
- The 64-entry master palette is pinned to fogleman/nes
  3880f3400500b1ff2e89af4e12e90be46c73ae07 nes/palette.go (MIT); the same
  table backs zelda1-pce's tools/lib/nes-palette.ps1.
"""

from __future__ import annotations

import random
from pathlib import Path
import sys

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.nes_format import (  # noqa: E402
    NES_MASTER_PALETTE,
    NES_TILE_BYTES,
    NesFormatError,
    apply_palette,
    assemble_sprite_8x16,
    decode_tile,
    decode_tiles,
    encode_tile,
    group_tiles,
    join_horizontal,
    nes_color_to_grb333,
    nes_color_to_rgb888,
    collect_palettes,
    parse_ppu_palette_transfer,
)
from pipeline.pce_format import rgb888_to_grb333  # noqa: E402


def _random_pixels(width: int, height: int, seed: int) -> list[list[int]]:
    rng = random.Random(seed)
    return [[rng.randrange(4) for _ in range(width)] for _ in range(height)]


def test_tile_round_trips_and_is_16_bytes():
    pixels = _random_pixels(8, 8, seed=1)
    data = encode_tile(pixels)
    assert len(data) == NES_TILE_BYTES == 16
    assert decode_tile(data) == pixels


def test_tile_planes_are_split_low_eight_then_high_eight():
    # Plane 0 (low bit) occupies bytes 0-7, plane 1 (high bit) bytes 8-15.
    # Row 0 mixes every 2-bit value reachable from these two bytes.
    data = bytearray(16)
    data[0] = 0x41   # plane 0, row 0
    data[8] = 0x22   # plane 1, row 0
    data[1] = 0x80   # plane 0, row 1
    data[9] = 0x80   # plane 1, row 1
    pixels = decode_tile(bytes(data))
    assert pixels[0] == [0, 1, 2, 0, 0, 0, 2, 1]
    assert pixels[1] == [3, 0, 0, 0, 0, 0, 0, 0]
    assert pixels[2] == [0] * 8


def test_tile_bit7_is_the_leftmost_pixel():
    pixels = [[0] * 8 for _ in range(8)]
    pixels[0][0] = 1
    assert encode_tile(pixels)[0] == 0x80


def test_decode_tiles_splits_a_multi_tile_payload():
    first = _random_pixels(8, 8, seed=2)
    second = _random_pixels(8, 8, seed=3)
    data = encode_tile(first) + encode_tile(second)
    assert decode_tiles(data) == [first, second]


def test_decode_tiles_rejects_a_partial_trailing_tile():
    # Rejected up front on the whole payload, not by a downstream per-tile
    # length error that would misreport the caller's actual input size.
    with pytest.raises(NesFormatError, match="multiple of 16 bytes"):
        decode_tiles(bytes(24))


def test_decode_tile_rejects_wrong_payload_length():
    with pytest.raises(NesFormatError):
        decode_tile(bytes(15))


def test_encode_tile_rejects_out_of_range_pixel_values():
    pixels = [[0] * 8 for _ in range(8)]
    pixels[3][4] = 4
    with pytest.raises(NesFormatError):
        encode_tile(pixels)


def test_encode_tile_rejects_wrong_grid_shape():
    with pytest.raises(NesFormatError):
        encode_tile([[0] * 8 for _ in range(7)])


def test_assemble_sprite_8x16_stacks_top_over_bottom():
    top = [[1] * 8 for _ in range(8)]
    bottom = [[2] * 8 for _ in range(8)]
    grid = assemble_sprite_8x16(top, bottom)
    assert len(grid) == 16
    assert grid[:8] == top
    assert grid[8:] == bottom
    # The source grids must not be aliased into the result.
    grid[0][0] = 3
    assert top[0][0] == 1


def test_assemble_sprite_8x16_rejects_mismatched_halves():
    with pytest.raises(NesFormatError):
        assemble_sprite_8x16([[0] * 8 for _ in range(8)], [[0] * 8 for _ in range(4)])


def test_join_horizontal_concatenates_rows_left_to_right():
    left = [[1, 1], [2, 2]]
    right = [[3, 3], [4, 4]]
    assert join_horizontal([left, right]) == [[1, 1, 3, 3], [2, 2, 4, 4]]


def test_join_horizontal_rejects_unequal_heights():
    with pytest.raises(NesFormatError):
        join_horizontal([[[0], [0]], [[0]]])


def _numbered_tiles(count: int) -> list[list[list[int]]]:
    # Tile n is filled with (n % 4) so grouping order is readable.
    return [[[n % 4] * 8 for _ in range(8)] for n in range(count)]


def test_group_tiles_8x8_keeps_each_tile_separate():
    tiles = _numbered_tiles(3)
    assert group_tiles(tiles, "tiles8x8") == tiles


def test_group_tiles_8x16_stacks_consecutive_pairs():
    cells = group_tiles(_numbered_tiles(4), "sprites8x16")
    assert len(cells) == 2
    assert len(cells[0]) == 16 and len(cells[0][0]) == 8
    assert cells[0][0][0] == 0 and cells[0][8][0] == 1
    assert cells[1][0][0] == 2 and cells[1][8][0] == 3


def test_group_tiles_16x16_joins_two_tall_columns():
    cells = group_tiles(_numbered_tiles(4), "sprites16x16")
    assert len(cells) == 1
    assert len(cells[0]) == 16 and len(cells[0][0]) == 16
    # Left column is tiles 0/1, right column tiles 2/3.
    assert cells[0][0][0] == 0 and cells[0][0][8] == 2
    assert cells[0][8][0] == 1 and cells[0][8][8] == 3


def test_group_tiles_rejects_a_count_that_does_not_fill_the_layout():
    with pytest.raises(NesFormatError, match="sprites8x16"):
        group_tiles(_numbered_tiles(3), "sprites8x16")
    with pytest.raises(NesFormatError, match="sprites16x16"):
        group_tiles(_numbered_tiles(6), "sprites16x16")


def test_group_tiles_rejects_an_unknown_layout():
    with pytest.raises(NesFormatError, match="layout"):
        group_tiles(_numbered_tiles(2), "sprites32x32")


def test_master_palette_has_64_entries_with_known_colors():
    assert len(NES_MASTER_PALETTE) == 64
    # Link's overworld sprite row: black, tunic green, skin, brown.
    assert nes_color_to_rgb888(0x0F) == (0x00, 0x00, 0x00)
    assert nes_color_to_rgb888(0x29) == (0x88, 0xD8, 0x00)
    assert nes_color_to_rgb888(0x27) == (0xEA, 0x9E, 0x22)
    assert nes_color_to_rgb888(0x17) == (0x99, 0x4E, 0x00)
    assert nes_color_to_rgb888(0x30) == (0xFF, 0xFE, 0xFF)


def test_nes_color_rejects_indices_outside_the_6_bit_range():
    with pytest.raises(NesFormatError):
        nes_color_to_rgb888(0x40)
    with pytest.raises(NesFormatError):
        nes_color_to_rgb888(-1)


def test_nes_color_to_grb333_agrees_with_the_pce_quantizer():
    # Link's tunic green quantizes to G=6 R=4 B=0.
    assert nes_color_to_grb333(0x29) == (6 << 6) | (4 << 3) | 0
    for index in range(64):
        r, g, b = nes_color_to_rgb888(index)
        assert nes_color_to_grb333(index) == rgb888_to_grb333(r, g, b)


def _palette_transfer_record() -> bytes:
    # $3F00 target, 32 bytes, 16 background indices then 16 sprite indices,
    # $FF terminator -- the standard shape of a NES palette transfer record.
    background = [
        0x0F, 0x30, 0x00, 0x12,
        0x0F, 0x16, 0x27, 0x36,
        0x0F, 0x1A, 0x37, 0x12,
        0x0F, 0x17, 0x37, 0x12,
    ]
    sprite = [
        0x0F, 0x29, 0x27, 0x17,
        0x0F, 0x02, 0x22, 0x30,
        0x0F, 0x16, 0x27, 0x30,
        0x0F, 0x0C, 0x1C, 0x2C,
    ]
    return bytes([0x3F, 0x00, 0x20, *background, *sprite, 0xFF])


def test_palette_transfer_splits_background_and_sprite_rows():
    palettes = parse_ppu_palette_transfer(_palette_transfer_record())
    assert len(palettes.background) == 4 and len(palettes.sprite) == 4
    assert palettes.background[0] == (0x0F, 0x30, 0x00, 0x12)
    assert palettes.background[2] == (0x0F, 0x1A, 0x37, 0x12)
    assert palettes.sprite[0] == (0x0F, 0x29, 0x27, 0x17)
    assert palettes.sprite[3] == (0x0F, 0x0C, 0x1C, 0x2C)


def test_palette_transfer_reads_a_record_embedded_in_a_larger_block():
    block = _palette_transfer_record() + bytes(200)
    palettes = parse_ppu_palette_transfer(block)
    assert palettes.sprite[0] == (0x0F, 0x29, 0x27, 0x17)


def test_palette_transfer_rejects_a_record_targeting_another_ppu_address():
    record = bytearray(_palette_transfer_record())
    record[0] = 0x20
    with pytest.raises(NesFormatError, match=r"\$3F00"):
        parse_ppu_palette_transfer(bytes(record))


def test_palette_transfer_rejects_a_non_32_byte_length():
    record = bytearray(_palette_transfer_record())
    record[2] = 0x10
    with pytest.raises(NesFormatError, match="32"):
        parse_ppu_palette_transfer(bytes(record))


def test_palette_transfer_rejects_a_truncated_record():
    with pytest.raises(NesFormatError, match="too short"):
        parse_ppu_palette_transfer(_palette_transfer_record()[:20])


def test_palette_transfer_rejects_a_missing_terminator():
    record = bytearray(_palette_transfer_record())
    record[35] = 0x00
    with pytest.raises(NesFormatError, match="terminator"):
        parse_ppu_palette_transfer(bytes(record))


def test_palette_transfer_can_skip_the_terminator_for_other_conventions():
    record = bytearray(_palette_transfer_record())
    record[35] = 0x00
    palettes = parse_ppu_palette_transfer(bytes(record), require_terminator=False)
    assert palettes.sprite[0] == (0x0F, 0x29, 0x27, 0x17)


def test_palette_transfer_rejects_color_indices_above_the_6_bit_range():
    record = bytearray(_palette_transfer_record())
    record[4] = 0x40
    with pytest.raises(NesFormatError):
        parse_ppu_palette_transfer(bytes(record))


def test_collect_palettes_dedupes_across_sources_preserving_order():
    # Two "levels" that share a first row but differ in the last: the shape
    # of a game that reserves most rows and varies one per area.
    first = parse_ppu_palette_transfer(_palette_transfer_record())
    second_record = bytearray(_palette_transfer_record())
    second_record[31:35] = bytes([0x0F, 0x0A, 0x1A, 0x2A])
    second = parse_ppu_palette_transfer(bytes(second_record))

    collected = collect_palettes([first, second])
    assert collected[0] == (0x0F, 0x29, 0x27, 0x17)
    assert (0x0F, 0x0C, 0x1C, 0x2C) in collected
    assert (0x0F, 0x0A, 0x1A, 0x2A) in collected
    # 4 rows each, 3 shared, so 5 distinct rather than 8.
    assert len(collected) == 5
    assert len(set(collected)) == len(collected)


def test_collect_palettes_reads_the_background_half_on_request():
    palettes = parse_ppu_palette_transfer(_palette_transfer_record())
    collected = collect_palettes([palettes], kind="background")
    assert collected[0] == (0x0F, 0x30, 0x00, 0x12)


def test_collect_palettes_rejects_an_unknown_kind():
    palettes = parse_ppu_palette_transfer(_palette_transfer_record())
    with pytest.raises(NesFormatError, match="kind"):
        collect_palettes([palettes], kind="sprites")


def test_collect_palettes_of_nothing_is_empty():
    assert collect_palettes([]) == []


def test_apply_palette_maps_indices_and_makes_index_0_transparent():
    pixels = [[0, 1], [2, 3]]
    rgba = apply_palette(pixels, [0x0F, 0x29, 0x27, 0x17])
    assert rgba[0][0] == (0, 0, 0, 0)
    assert rgba[0][1] == (0x88, 0xD8, 0x00, 255)
    assert rgba[1][0] == (0xEA, 0x9E, 0x22, 255)
    assert rgba[1][1] == (0x99, 0x4E, 0x00, 255)


def test_apply_palette_keeps_index_0_opaque_for_backgrounds():
    rgba = apply_palette([[0]], [0x0F, 0x29, 0x27, 0x17], transparent_index=None)
    assert rgba[0][0] == (0, 0, 0, 255)


def test_apply_palette_rejects_a_palette_of_the_wrong_size():
    with pytest.raises(NesFormatError):
        apply_palette([[0]], [0x0F, 0x29, 0x27])


def test_apply_palette_rejects_pixel_values_outside_the_palette():
    with pytest.raises(NesFormatError):
        apply_palette([[4]], [0x0F, 0x29, 0x27, 0x17])
