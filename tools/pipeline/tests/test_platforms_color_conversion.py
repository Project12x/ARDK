"""Regression coverage for the BGR555 colour-grid bug in platforms.py.

SNESConfig, GameBoyColorConfig, and GBAConfig all reconstruct/encode the
same 5-bit-per-channel 0BBBBBGGGGGRRRRR format, and each independently
hand-rolled the reconstruction as a truncating left shift
(``index << 3``) instead of the hardware-correct evenly-spaced rounded
grid (:func:`pipeline.color_grid.channel_levels`). That undershoots every
non-zero channel level -- most visibly the top of the range, where index
31 reconstructs to 248 instead of the true 255 -- and SNESConfig's encode
direction (``_rgb_to_snes``) had the mirror-image bug: a floored
``value >> 3`` index selection instead of nearest-level quantization.

These tests pin the corrected grid for all three call sites and assert
the old truncated/floored values are no longer produced.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.color_grid import channel_levels  # noqa: E402
from pipeline.platforms import (  # noqa: E402
    GameBoyColorConfig,
    GBAConfig,
    SNESConfig,
)

FIVE_BIT_LEVELS = channel_levels(5)


def test_snes_to_rgb_reconstructs_top_index_as_255_not_248():
    # Old formula: (0x1F << 3) == 248. Correct: channel_levels(5)[31] == 255.
    assert SNESConfig._snes_to_rgb(0x1F) == (255, 0, 0)
    assert SNESConfig._snes_to_rgb(0x1F << 5) == (0, 255, 0)
    assert SNESConfig._snes_to_rgb(0x1F << 10) == (0, 0, 255)
    assert SNESConfig._snes_to_rgb(0x1F) != (248, 0, 0)


def test_snes_to_rgb_uses_the_rounded_grid_across_all_indices():
    for index, level in enumerate(FIVE_BIT_LEVELS):
        assert SNESConfig._snes_to_rgb(index) == (level, 0, 0)


def test_rgb_to_snes_quantizes_to_nearest_level_not_floored_index():
    # r=30 is closer to level index 4 (33) than index 3 (25), so the
    # correct nearest-level index is 4. The old floor formula (30 >> 3)
    # produced index 3 -- one step low.
    word = SNESConfig._rgb_to_snes(30, 0, 0)
    assert (word & 0x1F) == 4
    assert (word & 0x1F) != 3


def test_rgb_to_snes_round_trips_through_the_corrected_grid():
    for index, level in enumerate(FIVE_BIT_LEVELS):
        word = SNESConfig._rgb_to_snes(level, level, level)
        assert word == index | (index << 5) | (index << 10)
        assert SNESConfig._snes_to_rgb(word) == (level, level, level)


def test_gbc_to_rgb_reconstructs_top_index_as_255_not_248():
    assert GameBoyColorConfig._gbc_to_rgb(0x1F) == (255, 0, 0)
    assert GameBoyColorConfig._gbc_to_rgb(0x1F) != (248, 0, 0)


def test_gbc_to_rgb_uses_the_rounded_grid_across_all_indices():
    for index, level in enumerate(FIVE_BIT_LEVELS):
        assert GameBoyColorConfig._gbc_to_rgb(index) == (level, 0, 0)


def test_gba_to_rgb_reconstructs_top_index_as_255_not_248():
    assert GBAConfig._gba_to_rgb(0x1F) == (255, 0, 0)
    assert GBAConfig._gba_to_rgb(0x1F) != (248, 0, 0)


def test_gba_to_rgb_uses_the_rounded_grid_across_all_indices():
    for index, level in enumerate(FIVE_BIT_LEVELS):
        assert GBAConfig._gba_to_rgb(index) == (level, 0, 0)


@pytest.mark.parametrize(
    "config", [SNESConfig, GameBoyColorConfig, GBAConfig], ids=lambda c: c.name
)
def test_get_palette_rgb_delegates_to_the_corrected_decode(config):
    # get_palette_rgb() is the public entry point every platform's decode
    # site feeds into -- confirm the fix is actually reachable through it,
    # not just through the private conversion helper directly.
    assert config.get_palette_rgb([0x1F]) == [(255, 0, 0)]
