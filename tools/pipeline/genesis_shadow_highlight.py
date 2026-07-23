"""Exact Genesis VDP shadow/highlight palette analysis.

Reference/reuse record
----------------------
The mode-selection and DAC curves are a facts-only adaptation from
ares-emulator/ares commit ``449b93716fb162632de2fd43bf2eba2064fa43f2``
(ISC), files ``ares/md/vdp/color.cpp`` and ``ares/md/vdp/dac.cpp``. No source
is copied. Capability data is read from ARDK's canonical console registry.
"""

from __future__ import annotations

from hashlib import sha256
from typing import Any, Mapping, Sequence

if __package__.startswith("tools."):
    from ..configs.console_registry import get_console_target
else:
    from configs.console_registry import get_console_target

from .palette_preview import PalettePreviewError


GENESIS_SHADOW_HIGHLIGHT_MODES = ("shadow", "normal", "highlight")
GENESIS_SHADOW_HIGHLIGHT_ANALYSIS = "genesis-vdp-shadow-highlight-analysis.v1"


def genesis_shadow_highlight_capability() -> Mapping[str, Any]:
    target = get_console_target("genesis")
    graphics = target.get_display_domain("genesis.vdp").capabilities["graphics"]
    effects = graphics.get("color_effects", {})
    capability = effects.get("shadow_highlight")
    if not isinstance(capability, Mapping) or capability.get("supported") is not True:
        raise PalettePreviewError(
            "canonical Genesis VDP shadow/highlight capability is unavailable"
        )
    return capability


def genesis_shadow_highlight_rgb(
    cram_word: int,
    mode: str,
) -> tuple[int, int, int]:
    """Decode one Genesis CRAM word through the selected hardware DAC curve."""

    if (
        isinstance(cram_word, bool)
        or not isinstance(cram_word, int)
        or not 0 <= cram_word <= 0xFFFF
        or cram_word & ~0x0EEE
    ):
        raise PalettePreviewError("CRAM word must use only Genesis RGB333 bits")
    if mode not in GENESIS_SHADOW_HIGHLIGHT_MODES:
        raise PalettePreviewError("shadow/highlight mode is unsupported")
    capability = genesis_shadow_highlight_capability()
    lookup = capability["channel_lut_rgb8"][mode]
    red = (cram_word >> 1) & 7
    green = (cram_word >> 5) & 7
    blue = (cram_word >> 9) & 7
    return int(lookup[red]), int(lookup[green]), int(lookup[blue])


def analyze_genesis_shadow_highlight(
    cram_data: bytes,
    occupied_banks: Sequence[int],
) -> Mapping[str, Any]:
    """Return deterministic per-mode RGB palettes for occupied CRAM banks."""

    if not isinstance(cram_data, bytes) or len(cram_data) != 128:
        raise PalettePreviewError("shadow/highlight analysis requires 128 CRAM bytes")
    banks = tuple(occupied_banks)
    if (
        not banks
        or any(isinstance(bank, bool) or not isinstance(bank, int) for bank in banks)
        or banks != tuple(sorted(set(banks)))
        or any(not 0 <= bank < 4 for bank in banks)
    ):
        raise PalettePreviewError(
            "occupied shadow/highlight banks must be sorted unique values 0 through 3"
        )
    capability = genesis_shadow_highlight_capability()
    modes: dict[str, Any] = {}
    for mode in GENESIS_SHADOW_HIGHLIGHT_MODES:
        mode_banks = []
        raw = bytearray()
        for bank in banks:
            colors = []
            for index in range(bank * 16, bank * 16 + 16):
                word = int.from_bytes(cram_data[index * 2:index * 2 + 2], "big")
                rgb = genesis_shadow_highlight_rgb(word, mode)
                colors.append(list(rgb))
                raw.extend(rgb)
            mode_banks.append({"bank_index": bank, "rgb8": colors})
        modes[mode] = {
            "banks": mode_banks,
            "rgb8_sha256": sha256(bytes(raw)).hexdigest(),
        }
    return {
        "schema": GENESIS_SHADOW_HIGHLIGHT_ANALYSIS,
        "supported": True,
        "activation": "consumer-owned-disabled-by-default",
        "register_control": {
            "register": int(capability["register_control"]["register"]),
            "bit": int(capability["register_control"]["bit"]),
        },
        "sprite_control_color_indices": {
            "normal": [
                int(value)
                for value in capability["sprite_control_color_indices"]["normal"]
            ],
            "highlight": int(
                capability["sprite_control_color_indices"]["highlight"]
            ),
            "shadow": int(capability["sprite_control_color_indices"]["shadow"]),
        },
        "modes": modes,
    }


__all__ = [
    "GENESIS_SHADOW_HIGHLIGHT_MODES",
    "GENESIS_SHADOW_HIGHLIGHT_ANALYSIS",
    "genesis_shadow_highlight_capability",
    "genesis_shadow_highlight_rgb",
    "analyze_genesis_shadow_highlight",
]
