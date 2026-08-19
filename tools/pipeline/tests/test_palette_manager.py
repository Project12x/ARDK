"""Regression coverage for the Genesis CRAM colour-conversion bug in
``PaletteManager.export_c_header``.

``export_c_header``'s Genesis CRAM word was built from a hand-rolled,
truncating bit-shift extraction (``(channel >> 5) & 0x7``) instead of the
round-based 3-bit-per-channel grid every other Genesis conversion in this
codebase shares via :mod:`pipeline.color_grid`
(``channel_levels``/``quantize_channel``). A raw ``>> 5`` is a coarser,
purely truncating index extraction -- it never rounds to the nearest legal
level at all, unlike the floor-division bug fixed separately for
``genesis_palettes.py`` and ``pce_format.py``. For a channel value in the
low half of a step (e.g. 25) it silently selects a CRAM index one lower
than the nearest legal hardware level; for a value near the top of the
range (e.g. 224) it selects one higher.
"""

from __future__ import annotations

from pathlib import Path
import re
import sys

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.color_grid import channel_levels  # noqa: E402
from pipeline.palette_manager import PaletteManager  # noqa: E402


def _export_single_color_header(tmp_path, color):
    """Build a minimal Genesis palette with `color` at index 1 and export it."""
    manager = PaletteManager(platform="genesis")
    colors = [(0, 0, 0), color]  # index 0 stays transparent/black
    manager.define_slot(0, "test_slot", colors)
    out = tmp_path / "palettes.h"
    return manager.export_c_header(str(out))


def _cram_word_for_index(content: str, index: int) -> int:
    """Extract the CRAM u16 emitted for palette entry `index` from the header."""
    match = re.search(rf"0x([0-9A-Fa-f]{{4}}),  // {index}:", content)
    assert match, f"no CRAM entry found for palette index {index} in:\n{content}"
    return int(match.group(1), 16)


def test_genesis_levels_are_the_shared_rounded_grid():
    # Sanity: the 3-bit grid this fix relies on is the rounded one, not the
    # floor-divided one fixed separately for genesis_palettes.py.
    assert channel_levels(3) == (0, 36, 73, 109, 146, 182, 219, 255)


def test_export_c_header_genesis_cram_rounds_up_low_end(tmp_path):
    # r=25 and b=30 sit in the low half of 3-bit step 0->1 (legal levels 0
    # and 36): round-based quantization snaps them UP to index 1, but the
    # old `(channel >> 5) & 0x7` truncation left them at index 0.
    content = _export_single_color_header(tmp_path, (25, 0, 30))
    cram = _cram_word_for_index(content, 1)

    # gr = 1 (bit 1), gg = 0, gb = 1 (bit 9) -> 0x0202
    assert cram == 0x0202
    # The old truncating formula produced 0x0000 for this colour (both
    # channels floored to index 0).
    assert cram != 0x0000


def test_export_c_header_genesis_cram_rounds_down_high_end(tmp_path):
    # g=224 sits in the top half of 3-bit step 6->7 (legal levels 219 and
    # 255) but closer to 219: round-based quantization snaps it DOWN to
    # index 6, while the old `>> 5` truncation floored it UP to index 7.
    content = _export_single_color_header(tmp_path, (0, 224, 0))
    cram = _cram_word_for_index(content, 1)

    # gg = 6 (bits 5-7) -> 0x00C0
    assert cram == 0x00C0
    # The old truncating formula produced index 7 (0x00E0) for g=224.
    assert cram != 0x00E0


def test_export_c_header_genesis_cram_matches_channel_levels_index(tmp_path):
    # Every one of the 8 legal 3-bit levels must round-trip to its own
    # index -- a colour already on the corrected grid snaps to itself.
    levels = channel_levels(3)
    for index, level in enumerate(levels):
        content = _export_single_color_header(tmp_path, (level, level, level))
        cram = _cram_word_for_index(content, 1)
        expected = (index << 9) | (index << 5) | (index << 1)
        assert cram == expected
