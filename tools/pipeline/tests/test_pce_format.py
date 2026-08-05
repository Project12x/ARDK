"""Byte-exact coverage for the PC Engine tile/sprite/palette codec.

Format ground truth:
- Background tiles and sprite cells match the layouts exercised end-to-end
  by the zelda1-pce port's converters (nes-2bpp-to-pce-bg-4bpp-v1 and the
  sprite carrier builder), which are byte-verified against MesenCE.
- The 9-bit GRB palette channel layout (G bits 6-8, R bits 3-5, B bits 0-2)
  is pinned to ares 449b937 ares/pce/vdp/color.cpp (ISC, facts-only).
"""

from __future__ import annotations

import random
from pathlib import Path
import sys

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from configs.console_registry import get_console_registry  # noqa: E402
from pipeline.pce_format import (  # noqa: E402
    PCE_BG_TILE_BYTES,
    PCE_CHANNEL_LEVELS,
    PCE_FORMAT_CONTRACTS,
    PCE_SPRITE_CELL_BYTES,
    PceFormatError,
    decode_bg_tile,
    decode_palette_entry,
    decode_sprite_cell,
    encode_bg_tile,
    encode_cram_words,
    encode_palette_entry,
    encode_sprite_cell,
    quantize_channel_to_pce,
    rgb888_to_grb333,
)


def _random_pixels(width: int, height: int, seed: int) -> list[list[int]]:
    rng = random.Random(seed)
    return [[rng.randrange(16) for _ in range(width)] for _ in range(height)]


def test_bg_tile_round_trips_and_is_32_bytes():
    pixels = _random_pixels(8, 8, seed=1)
    data = encode_bg_tile(pixels)
    assert len(data) == PCE_BG_TILE_BYTES == 32
    assert decode_bg_tile(data) == pixels


def test_bg_tile_plane_layout_is_word_interleaved_pairs():
    # One pixel of value 0b1010 at (x=0, y=0): plane 1 and plane 3 bit 7 of
    # row 0. Plane 0/1 rows interleave in the first 16 bytes (plane 0 at
    # even offsets, plane 1 at odd); planes 2/3 interleave in the second 16.
    pixels = [[0] * 8 for _ in range(8)]
    pixels[0][0] = 0b1010
    data = encode_bg_tile(pixels)
    expected = bytearray(32)
    expected[1] = 0x80    # plane 1, row 0
    expected[17] = 0x80   # plane 3, row 0
    assert data == bytes(expected)


def test_bg_tile_matches_nes_2bpp_conversion_semantics():
    # A NES 2bpp tile converted to PCE places its two planes at the
    # plane 0/1 slots with planes 2/3 zero, exactly like the zelda1-pce
    # converter's Background8x8 mode.
    nes_plane0 = [0x3C, 0x42, 0x81, 0x81, 0x81, 0x81, 0x42, 0x3C]
    nes_plane1 = [0x00, 0x3C, 0x7E, 0x7E, 0x7E, 0x7E, 0x3C, 0x00]
    pixels = [
        [
            ((nes_plane0[y] >> (7 - x)) & 1) | (((nes_plane1[y] >> (7 - x)) & 1) << 1)
            for x in range(8)
        ]
        for y in range(8)
    ]
    data = encode_bg_tile(pixels)
    for y in range(8):
        assert data[y * 2] == nes_plane0[y]
        assert data[y * 2 + 1] == nes_plane1[y]
        assert data[16 + y * 2] == 0
        assert data[16 + y * 2 + 1] == 0


def test_sprite_cell_round_trips_and_is_128_bytes():
    pixels = _random_pixels(16, 16, seed=2)
    data = encode_sprite_cell(pixels)
    assert len(data) == PCE_SPRITE_CELL_BYTES == 128
    assert decode_sprite_cell(data) == pixels


def test_sprite_cell_plane_layout_is_plane_sequential_right_byte_first():
    # One pixel of value 0b0001 at (x=0, y=0): plane 0 row 0 word bit 15.
    # Rows serialize as right byte (pixels 8-15) then left byte (pixels
    # 0-7), so the leftmost pixel lands in byte offset 1 bit 7. Plane p
    # occupies bytes p*32 .. p*32+31.
    pixels = [[0] * 16 for _ in range(16)]
    pixels[0][0] = 0b0001
    data = encode_sprite_cell(pixels)
    expected = bytearray(128)
    expected[1] = 0x80    # plane 0, row 0, left byte
    assert data == bytes(expected)

    # And the rightmost pixel of the same row lands in byte offset 0 bit 0.
    pixels2 = [[0] * 16 for _ in range(16)]
    pixels2[0][15] = 0b1000
    data2 = encode_sprite_cell(pixels2)
    expected2 = bytearray(128)
    expected2[3 * 32 + 0] = 0x01    # plane 3, row 0, right byte
    assert data2 == bytes(expected2)


def test_palette_entry_grb333_layout_matches_ares_color_decode():
    # G bits 6-8, R bits 3-5, B bits 0-2 (ares color.cpp).
    assert encode_palette_entry(g=7, r=0, b=0) == 0b111_000_000
    assert encode_palette_entry(g=0, r=7, b=0) == 0b000_111_000
    assert encode_palette_entry(g=0, r=0, b=7) == 0b000_000_111
    assert decode_palette_entry(0b101_011_110) == (5, 3, 6)  # (g, r, b)


def test_palette_round_trips_all_512_colors():
    for word in range(512):
        g, r, b = decode_palette_entry(word)
        assert encode_palette_entry(g=g, r=r, b=b) == word


def test_cram_words_serialize_little_endian():
    data = encode_cram_words([0x01A0, 0x0007])
    assert data == bytes([0xA0, 0x01, 0x07, 0x00])


def test_rgb888_quantizer_rounds_to_nearest_3bit_channel():
    assert rgb888_to_grb333(0, 0, 0) == encode_palette_entry(g=0, r=0, b=0)
    assert rgb888_to_grb333(255, 255, 255) == encode_palette_entry(g=7, r=7, b=7)
    # 128/255 * 7 = 3.51... rounds to 4.
    assert rgb888_to_grb333(128, 0, 0) == encode_palette_entry(g=0, r=4, b=0)
    assert rgb888_to_grb333(0, 128, 0) == encode_palette_entry(g=4, r=0, b=0)


def test_pce_channel_levels_are_the_rounded_not_floored_grid():
    # The exact grid this bug was about: floor division on reconstruction
    # legalises {0,36,72,109,145,182,218,255}; rounding gives the true
    # hardware grid below.
    assert PCE_CHANNEL_LEVELS == (0, 36, 73, 109, 146, 182, 219, 255)


def test_pce_channel_levels_delegates_to_the_shared_color_grid_primitive():
    # PCE_CHANNEL_LEVELS must be *computed from* pipeline.color_grid's
    # shared primitive, not merely equal to it by coincidence of two
    # independently maintained formulas -- that duplication is exactly
    # what let the Genesis side of this bug happen independently.
    from pipeline.color_grid import channel_levels

    assert PCE_CHANNEL_LEVELS == channel_levels(3)


def test_quantize_channel_to_pce_snaps_to_the_nearest_legal_level():
    for level in PCE_CHANNEL_LEVELS:
        assert quantize_channel_to_pce(level) == level
    # 145 sits nearer to legal 146 than to 109, and must not resolve to
    # the old floor-divided 145.
    assert quantize_channel_to_pce(145) == 146
    assert quantize_channel_to_pce(0) == 0
    assert quantize_channel_to_pce(255) == 255


def test_quantize_channel_to_pce_rejects_out_of_range_values():
    with pytest.raises(PceFormatError, match="0-255"):
        quantize_channel_to_pce(256)
    with pytest.raises(PceFormatError, match="0-255"):
        quantize_channel_to_pce(-1)


def test_format_contracts_agree_with_the_console_registry():
    target = get_console_registry().resolve_target("pce")
    assert dict(target.format_contracts) == dict(PCE_FORMAT_CONTRACTS)
    graphics = target.get_display_domain("pce.vdc").capabilities["graphics"]
    assert graphics["tiles"]["bytes_per_tile"] == PCE_BG_TILE_BYTES
    assert graphics["palettes"]["encoding"] == PCE_FORMAT_CONTRACTS["palette"]


@pytest.mark.parametrize(
    "pixels, message",
    [
        ([[0] * 8] * 7, "8 rows"),
        ([[0] * 7] * 8, "8 pixels"),
        ([[16] + [0] * 7] + [[0] * 8] * 7, "0-15"),
    ],
)
def test_bg_tile_rejects_bad_input(pixels, message):
    with pytest.raises(PceFormatError, match=message):
        encode_bg_tile(pixels)


def test_sprite_cell_rejects_bad_input():
    with pytest.raises(PceFormatError, match="16 rows"):
        encode_sprite_cell([[0] * 16] * 15)
    with pytest.raises(PceFormatError, match="0-15"):
        encode_sprite_cell([[16] + [0] * 15] + [[0] * 16] * 15)


def test_palette_entry_rejects_out_of_range_channels():
    with pytest.raises(PceFormatError, match="0-7"):
        encode_palette_entry(g=8, r=0, b=0)
    with pytest.raises(PceFormatError, match="0-511"):
        decode_palette_entry(512)


def test_decoders_reject_bad_lengths():
    with pytest.raises(PceFormatError, match="32"):
        decode_bg_tile(b"\x00" * 31)
    with pytest.raises(PceFormatError, match="128"):
        decode_sprite_cell(b"\x00" * 129)
