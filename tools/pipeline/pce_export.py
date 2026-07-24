"""PC Engine background-screen export.

Turns a designed :class:`pipeline.pce_screen.PceBackgroundScreen` (banks,
per-tile bank assignment, per-tile local-palette pixel indices) into raw
PCE-native bytes. Mirrors ``c64_export.py``'s role for the C64 multicolor
screen optimizer: pure functions, no file I/O -- writing to disk is a
caller responsibility (see ``core/pipeline.py``).
"""

from __future__ import annotations

from typing import NamedTuple

from .pce_format import encode_bg_tile, encode_cram_words, rgb888_to_grb333
from .pce_screen import PCE_BG_BANK_COUNT, PCE_BG_COLORS_PER_BANK, PceBackgroundScreen

__all__ = [
    "PCE_BG_CRAM_BYTES",
    "PceBackgroundExport",
    "encode_pce_background_bank_table",
    "encode_pce_background_cram",
    "encode_pce_background_screen",
    "encode_pce_background_tiles",
]

#: One CRAM word (2 bytes) per color, 16 colors/bank, 16 banks -- a fixed
#: layout regardless of how many banks a given screen actually used.
PCE_BG_CRAM_BYTES = PCE_BG_BANK_COUNT * PCE_BG_COLORS_PER_BANK * 2


class PceBackgroundExport(NamedTuple):
    """Byte-exact PCE background export bundle."""

    chr_data: bytes
    tile_bank_table: bytes
    cram_data: bytes
    width_tiles: int
    height_tiles: int
    bank_count: int


def encode_pce_background_cram(screen: PceBackgroundScreen) -> bytes:
    """Encode every bank's palette into a fixed 512-byte CRAM blob.

    Bank ``i``'s 16 colors occupy bytes ``[i*32, i*32+32)`` regardless of
    ``screen.bank_count`` -- slots for banks the optimizer never used stay
    zero-filled, so a tile's ``tile_bank`` index is always a valid direct
    offset into this blob.
    """
    out = bytearray(PCE_BG_CRAM_BYTES)
    for bank in screen.banks:
        words = (rgb888_to_grb333(*color) for color in bank.colors)
        encoded = encode_cram_words(words)
        offset = bank.index * PCE_BG_COLORS_PER_BANK * 2
        out[offset:offset + len(encoded)] = encoded
    return bytes(out)


def encode_pce_background_tiles(screen: PceBackgroundScreen) -> bytes:
    """Concatenate every tile's ``pce_4bpp_planar`` bytes in screen order.

    ``screen.tile_pixels`` is already row-major by construction
    (``pce_screen.optimize_pce_background_screen``), so this is a direct
    per-tile encode with no re-ordering.
    """
    out = bytearray()
    for grid in screen.tile_pixels:
        out.extend(encode_bg_tile(grid))
    return bytes(out)


def encode_pce_background_bank_table(screen: PceBackgroundScreen) -> bytes:
    """One byte per tile (row-major): that tile's bank index into CRAM."""
    return bytes(bytearray(screen.tile_bank))


def encode_pce_background_screen(screen: PceBackgroundScreen) -> PceBackgroundExport:
    """Bundle the three encodings plus screen geometry into one export."""
    return PceBackgroundExport(
        chr_data=encode_pce_background_tiles(screen),
        tile_bank_table=encode_pce_background_bank_table(screen),
        cram_data=encode_pce_background_cram(screen),
        width_tiles=screen.width_tiles,
        height_tiles=screen.height_tiles,
        bank_count=screen.bank_count,
    )
