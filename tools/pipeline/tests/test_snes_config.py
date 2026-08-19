"""Regression coverage for the SNES CGRAM colour-conversion bug.

``tools/configs/snes_config.py``'s ``snes_rgb_to_cgram``/``cgram_to_rgb``
independently carried the same colour-grid defect already fixed for the PC
Engine and Genesis (see ``pipeline.color_grid``, ``pipeline.pce_format``,
``pipeline.palettes.genesis_palettes``): the SNES's 5-bit-per-channel CGRAM
grid was reconstructed with a hand-rolled ``(value >> 3) & 0x1F`` /
``index * 8`` shift-and-multiply instead of the hardware-correct rounded
grid (``round(index * 255 / 31)`` per :func:`pipeline.color_grid.channel_levels`).
The shift-based encode floor-divides by 8 rather than rounding to the
nearest of the 32 legal levels, and the multiply-based decode undershoots
every level except 0 and 255 (e.g. index 31 reconstructs as 248, not the
true 255).

These tests pin the corrected values and prove they differ from the old
buggy outputs.
"""

from __future__ import annotations

from pathlib import Path
import sys

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.color_grid import channel_levels  # noqa: E402
from configs.snes_config import cgram_to_rgb, snes_rgb_to_cgram  # noqa: E402


def _old_buggy_snes_rgb_to_cgram(r: int, g: int, b: int) -> int:
    """The pre-fix formula, reproduced here only so the tests can assert
    the corrected function no longer agrees with it on inputs where they
    diverge."""
    r_5 = (r >> 3) & 0x1F
    g_5 = (g >> 3) & 0x1F
    b_5 = (b >> 3) & 0x1F
    return (b_5 << 10) | (g_5 << 5) | r_5


def _old_buggy_cgram_to_rgb(cgram_color: int) -> tuple[int, int, int]:
    """The pre-fix formula, reproduced here only so the tests can assert
    the corrected function no longer agrees with it on inputs where they
    diverge."""
    r = (cgram_color & 0x1F) * 8
    g = ((cgram_color >> 5) & 0x1F) * 8
    b = ((cgram_color >> 10) & 0x1F) * 8
    return (r, g, b)


def test_snes_rgb_to_cgram_rounds_to_the_nearest_5bit_level_not_floor_divides():
    # 200 floor-divides (>> 3) to index 25 (level 206), but is actually
    # nearer to legal level 197 (index 24). This is the exact bug: the old
    # code truncated instead of rounding to the nearest of the 32 legal
    # levels.
    assert channel_levels(5)[24] == 197
    assert channel_levels(5)[25] == 206

    word = snes_rgb_to_cgram(200, 0, 0)
    assert word == 24
    assert word != _old_buggy_snes_rgb_to_cgram(200, 0, 0)
    assert _old_buggy_snes_rgb_to_cgram(200, 0, 0) == 25


def test_snes_rgb_to_cgram_packs_channels_into_the_documented_word_layout():
    # Format: 0BBBBBGG GGGRRRRR -- b in bits 10-14, g in bits 5-9, r in
    # bits 0-4. Round-trip endpoints (0 and 255) are unaffected by the bug
    # and pin the bit layout independently of the rounding fix.
    assert snes_rgb_to_cgram(255, 0, 0) == 0x1F
    assert snes_rgb_to_cgram(0, 255, 0) == 0x1F << 5
    assert snes_rgb_to_cgram(0, 0, 255) == 0x1F << 10
    assert snes_rgb_to_cgram(0, 0, 0) == 0


def test_cgram_to_rgb_reconstructs_the_true_rounded_level_not_the_undershot_one():
    # Index 31 (0x1F) is the clearest case: the old ``index * 8`` formula
    # undershoots to 248, but the true hardware-correct top level is 255.
    assert cgram_to_rgb(0x1F) == (255, 0, 0)
    assert cgram_to_rgb(0x1F) != _old_buggy_cgram_to_rgb(0x1F)
    assert _old_buggy_cgram_to_rgb(0x1F) == (248, 0, 0)


def test_cgram_to_rgb_matches_channel_levels_at_every_5bit_index():
    levels = channel_levels(5)
    for index in range(32):
        assert cgram_to_rgb(index) == (levels[index], 0, 0)
        assert cgram_to_rgb(index << 5) == (0, levels[index], 0)
        assert cgram_to_rgb(index << 10) == (0, 0, levels[index])


def test_snes_cgram_round_trips_every_legal_5bit_level():
    # Every one of the 32 legal per-channel levels must survive an
    # encode/decode round trip unchanged -- the levels are exactly the
    # fixed points of quantize-then-reconstruct.
    levels = channel_levels(5)
    for level in levels:
        word = snes_rgb_to_cgram(level, level, level)
        assert cgram_to_rgb(word) == (level, level, level)
