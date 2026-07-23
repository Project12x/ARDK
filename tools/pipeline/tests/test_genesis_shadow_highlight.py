"""Exact Genesis VDP shadow/highlight capability and palette coverage."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest


TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.genesis_shadow_highlight import (  # noqa: E402
    analyze_genesis_shadow_highlight,
    genesis_shadow_highlight_capability,
    genesis_shadow_highlight_rgb,
)
from pipeline.palette_preview import PalettePreviewError  # noqa: E402


def test_exact_ares_dac_curves_and_control_indices():
    assert genesis_shadow_highlight_rgb(0x0000, "shadow") == (0, 0, 0)
    assert genesis_shadow_highlight_rgb(0x0000, "normal") == (0, 0, 0)
    assert genesis_shadow_highlight_rgb(0x0000, "highlight") == (130, 130, 130)
    assert genesis_shadow_highlight_rgb(0x0EEE, "shadow") == (130, 130, 130)
    assert genesis_shadow_highlight_rgb(0x0EEE, "normal") == (255, 255, 255)
    assert genesis_shadow_highlight_rgb(0x0EEE, "highlight") == (255, 255, 255)
    capability = genesis_shadow_highlight_capability()
    assert capability["register_control"] == {"register": 12, "bit": 3}
    assert capability["sprite_control_color_indices"] == {
        "normal": (14, 30, 46),
        "highlight": 62,
        "shadow": 63,
    }


def test_analysis_covers_only_declared_banks_and_is_deterministic():
    cram = bytearray(128)
    cram[32:34] = bytes.fromhex("0e ee")
    first = analyze_genesis_shadow_highlight(bytes(cram), (1,))
    second = analyze_genesis_shadow_highlight(bytes(cram), (1,))
    assert first == second
    assert tuple(first["modes"]) == ("shadow", "normal", "highlight")
    assert first["modes"]["normal"]["banks"][0]["bank_index"] == 1
    assert first["modes"]["normal"]["banks"][0]["rgb8"][0] == [255, 255, 255]
    assert len(first["modes"]["highlight"]["rgb8_sha256"]) == 64


def test_rejects_invalid_words_modes_and_bank_sets():
    with pytest.raises(PalettePreviewError):
        genesis_shadow_highlight_rgb(0x0001, "normal")
    with pytest.raises(PalettePreviewError):
        genesis_shadow_highlight_rgb(0, "bright")
    with pytest.raises(PalettePreviewError):
        analyze_genesis_shadow_highlight(bytes(128), (1, 1))
