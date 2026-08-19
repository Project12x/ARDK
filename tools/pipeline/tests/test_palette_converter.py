"""Regression coverage for PaletteConverter's SNES and Genesis colour grids.

_rgb_to_snes/_rgb_to_snes_raw/snes_raw_to_rgb (5 bits per channel) and
_rgb_to_genesis/_rgb_to_genesis_raw/genesis_raw_to_rgb (3 bits per channel)
each hand-rolled the same two-sided bug: decode used a truncating
``(index << shift)``-equivalent expansion (``(value >> shift) * step``)
that undershoots every non-zero level -- most visibly at the top of the
range, where SNES index 31 reconstructed to 248 instead of the true 255,
and Genesis index 7 reconstructed to 252 instead of the true 255 -- while
encode used a floored ``value >> shift`` index selection instead of
nearest-level quantization. This is the same bug family already fixed for
SNESConfig/GameBoyColorConfig/GBAConfig in platforms.py (see
test_platforms_color_conversion.py); PaletteConverter is a separate call
site with its own independent hand-rolled copy of the formula.

These tests pin the corrected, evenly-spaced, round-based grid (see
pipeline.color_grid.channel_levels) for both platforms and assert the old
truncated/floored values are no longer produced.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.color_grid import channel_levels  # noqa: E402
from pipeline.palette_converter import PaletteConverter, PaletteFormat  # noqa: E402

FIVE_BIT_LEVELS = channel_levels(5)
THREE_BIT_LEVELS = channel_levels(3)


# =============================================================================
# SNES (15-bit BGR, 5 bits per channel)
# =============================================================================

def test_rgb_to_snes_expands_white_to_true_255_not_the_old_248():
    # Old formula: (255 >> 3) * 8 == 248. Correct: channel_levels(5)[31] == 255.
    converter = PaletteConverter()
    assert converter._rgb_to_snes((255, 255, 255)) == (255, 255, 255)
    assert converter._rgb_to_snes((255, 255, 255)) != (248, 248, 248)


def test_rgb_to_snes_uses_the_rounded_grid_across_all_indices():
    converter = PaletteConverter()
    for level in FIVE_BIT_LEVELS:
        assert converter._rgb_to_snes((level, level, level)) == (level, level, level)


def test_rgb_to_snes_raw_selects_the_nearest_index_not_the_floored_one():
    # 248 sits nearer to level 247 (index 30) than to level 255 (index 31).
    # The old `(value >> 3) & 0x1F` floor-extraction produced index 31.
    converter = PaletteConverter()
    word = converter._rgb_to_snes_raw((248, 248, 248))
    assert word == (30 | (30 << 5) | (30 << 10))
    assert word != (31 | (31 << 5) | (31 << 10))


def test_rgb_to_snes_raw_round_trips_through_the_corrected_grid():
    converter = PaletteConverter()
    for index, level in enumerate(FIVE_BIT_LEVELS):
        word = converter._rgb_to_snes_raw((level, level, level))
        assert word == index | (index << 5) | (index << 10)


def test_snes_raw_to_rgb_expands_max_index_to_true_255_not_the_old_248():
    converter = PaletteConverter()
    max_index_word = 31 | (31 << 5) | (31 << 10)
    assert converter.snes_raw_to_rgb(max_index_word) == (255, 255, 255)
    assert converter.snes_raw_to_rgb(max_index_word) != (248, 248, 248)


def test_snes_raw_to_rgb_uses_the_rounded_grid_across_all_indices():
    converter = PaletteConverter()
    for index, level in enumerate(FIVE_BIT_LEVELS):
        word = index | (index << 5) | (index << 10)
        assert converter.snes_raw_to_rgb(word) == (level, level, level)


def test_snes_round_trips_through_the_public_convert_api():
    converter = PaletteConverter()
    colors = [(255, 255, 255), (0, 0, 0), (148, 148, 148)]
    raw = converter.convert_to_raw(colors, PaletteFormat.SNES_15BIT)
    assert converter.decode_raw(raw, PaletteFormat.SNES_15BIT) == colors


# =============================================================================
# GENESIS (9-bit BGR, 3 bits per channel)
# =============================================================================

def test_rgb_to_genesis_expands_white_to_true_255_not_the_old_252():
    # Direct-execution repro from the bug report: pure white must not
    # round-trip through RGB_24BIT -> GENESIS_9BIT to (252, 252, 252).
    # Old formula: (255 >> 5) * 36 == 252. Correct: channel_levels(3)[7] == 255.
    converter = PaletteConverter()
    assert converter._rgb_to_genesis((255, 255, 255)) == (255, 255, 255)
    assert converter._rgb_to_genesis((255, 255, 255)) != (252, 252, 252)


def test_rgb_to_genesis_uses_the_rounded_grid_across_all_indices():
    converter = PaletteConverter()
    for level in THREE_BIT_LEVELS:
        assert converter._rgb_to_genesis((level, level, level)) == (level, level, level)


def test_rgb_to_genesis_raw_selects_the_nearest_index_not_the_floored_one():
    # 226 sits nearer to level 219 (index 6) than to level 255 (index 7).
    # The old `(value >> 5) & 0x07` floor-extraction produced index 7.
    converter = PaletteConverter()
    word = converter._rgb_to_genesis_raw((226, 226, 226))
    assert word == ((6 << 1) | (6 << 5) | (6 << 9))
    assert word != ((7 << 1) | (7 << 5) | (7 << 9))


def test_rgb_to_genesis_raw_round_trips_through_the_corrected_grid():
    converter = PaletteConverter()
    for index, level in enumerate(THREE_BIT_LEVELS):
        word = converter._rgb_to_genesis_raw((level, level, level))
        assert word == (index << 1) | (index << 5) | (index << 9)


def test_genesis_raw_to_rgb_expands_max_index_to_true_255_not_the_old_252():
    converter = PaletteConverter()
    max_index_word = (7 << 1) | (7 << 5) | (7 << 9)
    assert converter.genesis_raw_to_rgb(max_index_word) == (255, 255, 255)
    assert converter.genesis_raw_to_rgb(max_index_word) != (252, 252, 252)


def test_genesis_raw_to_rgb_uses_the_rounded_grid_across_all_indices():
    converter = PaletteConverter()
    for index, level in enumerate(THREE_BIT_LEVELS):
        word = (index << 1) | (index << 5) | (index << 9)
        assert converter.genesis_raw_to_rgb(word) == (level, level, level)


def test_genesis_round_trips_through_the_public_convert_api():
    converter = PaletteConverter()
    colors = [(255, 255, 255), (0, 0, 0), (146, 146, 146)]
    raw = converter.convert_to_raw(colors, PaletteFormat.GENESIS_9BIT)
    assert converter.decode_raw(raw, PaletteFormat.GENESIS_9BIT) == colors
