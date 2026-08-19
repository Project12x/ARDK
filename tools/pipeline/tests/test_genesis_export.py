"""Regression coverage for the Genesis CRAM colour-conversion bug in
``export_cram_palette``.

``export_cram_palette``'s Genesis CRAM word was built from a hand-rolled,
truncating bit-shift extraction (``(channel >> 5) & 0x7``) instead of the
round-based 3-bit-per-channel grid every other Genesis conversion in this
codebase shares via :mod:`pipeline.color_grid`
(``channel_levels``/``quantize_channel``). A raw ``>> 5`` never rounds to
the nearest legal level -- it silently selects a CRAM index one lower than
the nearest legal hardware level for a channel value in the low half of a
step (e.g. 25), and one higher for a value near the top of a step (e.g.
224). This is the same bug shape already fixed for
``palette_manager.PaletteManager.export_c_header``, independently
reintroduced in this file's own Genesis exporter -- ``export_cram_palette``
is called from ``export_vdp_ready_sprite`` and re-exported in
``pipeline/__init__.py``'s ``__all__``, so it is live, documented code, not
dead code.
"""

from __future__ import annotations

from pathlib import Path
import sys

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.color_grid import channel_levels  # noqa: E402
from pipeline.genesis_export import export_cram_palette  # noqa: E402


def _cram_word_for_index(cram_bytes: bytes, index: int) -> int:
    offset = index * 2
    return int.from_bytes(cram_bytes[offset : offset + 2], "big")


def test_genesis_levels_are_the_shared_rounded_grid():
    assert channel_levels(3) == (0, 36, 73, 109, 146, 182, 219, 255)


def test_export_cram_palette_rounds_up_low_end():
    # r=25 and b=30 sit in the low half of 3-bit step 0->1 (legal levels 0
    # and 36): round-based quantization snaps them UP to index 1, but the
    # old `(channel >> 5) & 0x7` truncation left them at index 0.
    cram = export_cram_palette([(0, 0, 0), (25, 0, 30)])
    word = _cram_word_for_index(cram, 1)

    # gr = 1 (bit 1), gg = 0, gb = 1 (bit 9) -> 0x0202
    assert word == 0x0202
    # The old truncating formula produced 0x0000 for this colour.
    assert word != 0x0000


def test_export_cram_palette_rounds_down_high_end():
    # g=224 sits in the top half of 3-bit step 6->7 (legal levels 219 and
    # 255) but closer to 219: round-based quantization snaps it DOWN to
    # index 6, while the old `>> 5` truncation floored it UP to index 7.
    cram = export_cram_palette([(0, 0, 0), (0, 224, 0)])
    word = _cram_word_for_index(cram, 1)

    # gg = 6 (bits 5-7) -> 0x00C0
    assert word == 0x00C0
    # The old truncating formula produced index 7 (0x00E0) for g=224.
    assert word != 0x00E0


def test_export_cram_palette_matches_channel_levels_index():
    # Every one of the 8 legal 3-bit levels must round-trip to its own
    # index -- a colour already on the corrected grid snaps to itself.
    levels = channel_levels(3)
    for index, level in enumerate(levels):
        cram = export_cram_palette([(0, 0, 0), (level, level, level)])
        word = _cram_word_for_index(cram, 1)
        expected = (index << 9) | (index << 5) | (index << 1)
        assert word == expected


def test_export_cram_palette_pads_to_16_entries_with_black():
    cram = export_cram_palette([(255, 255, 255)])
    assert len(cram) == 32
    assert _cram_word_for_index(cram, 15) == 0x0000
