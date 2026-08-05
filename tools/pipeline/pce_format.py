"""PC Engine / TurboGrafx-16 native format codec.

Byte-exact encode/decode for the three PCE hardware formats named by the
console capability registry's ``pce`` target contracts:

- ``pce_4bpp_planar`` — 8x8 background tiles, 32 bytes. Bitplane pairs
  interleave per row: bytes ``y*2``/``y*2+1`` hold plane 0/plane 1 of row
  ``y`` (first 16 bytes), bytes ``16+y*2``/``16+y*2+1`` hold plane 2/
  plane 3. Bit 7 of each plane byte is the leftmost pixel.
- ``pce_sprite_16x16_4bpp_planar`` — 16x16 sprite cells, 128 bytes.
  Plane-sequential: plane ``p`` occupies bytes ``p*32 .. p*32+31``; each
  row is one 16-bit VRAM word whose bit 15 is the leftmost pixel,
  serialized little-endian (low byte = pixels 8-15, high byte = pixels
  0-7).
- ``pce_grb333`` — 9-bit VCE color words: green bits 6-8, red bits 3-5,
  blue bits 0-2 (pinned to ares 449b937 ares/pce/vdp/color.cpp,
  ISC/facts-only). CRAM stores each entry in a 16-bit little-endian word.
  Each 3-bit channel represents exactly 8 of the 256 possible 8-bit
  values, spaced evenly at ``round(index * 255 / 7)`` -- see
  ``PCE_CHANNEL_LEVELS`` and ``quantize_channel_to_pce``. Reconstructing
  a channel with floor division instead of rounding silently shifts the
  low half of every step (e.g. legalising 218 instead of the true 219).

The tile and sprite layouts match the conversions exercised end-to-end by
the zelda1-pce whole-bank port (verified in MesenCE against real gameplay),
whose converters serve as the ground-truth reference for this module.
"""

from __future__ import annotations

from typing import Iterable, Mapping, Sequence

from .color_grid import channel_levels, quantize_channel

__all__ = [
    "PCE_BG_TILE_BYTES",
    "PCE_CHANNEL_LEVELS",
    "PCE_FORMAT_CONTRACTS",
    "PCE_SPRITE_CELL_BYTES",
    "PceFormatError",
    "decode_bg_tile",
    "decode_palette_entry",
    "decode_sprite_cell",
    "encode_bg_tile",
    "encode_cram_words",
    "encode_palette_entry",
    "encode_sprite_cell",
    "quantize_channel_to_pce",
    "rgb888_to_grb333",
]

PCE_BG_TILE_BYTES = 32
PCE_SPRITE_CELL_BYTES = 128

#: Must stay in lockstep with the ``pce`` component's ``format_contracts``
#: in ``profiles/capabilities/console_registry.v1.json`` (tested).
PCE_FORMAT_CONTRACTS: Mapping[str, str] = {
    "tile": "pce_4bpp_planar",
    "sprite_cell": "pce_sprite_16x16_4bpp_planar",
    "palette": "pce_grb333",
}

#: The 8 legal 8-bit values a 3-bit VCE channel can represent, evenly
#: spaced and rounded (not floored) on the way back out to 0-255:
#: ``round(index * 255 / 7)`` for ``index`` 0-7. Any code that needs to
#: validate or snap a channel to the hardware grid should use this (or
#: :func:`quantize_channel_to_pce`) instead of hand-rolling the formula --
#: a floor-divided reconstruction silently legalises the wrong value on
#: the low side of every step. Computed via
#: :func:`pipeline.color_grid.channel_levels` -- the same formula every
#: other evenly-spaced N-bit-per-channel platform grid in this codebase
#: shares -- rather than hardcoded here a second time.
PCE_CHANNEL_LEVELS: tuple[int, ...] = channel_levels(3)


class PceFormatError(ValueError):
    """Raised for malformed pixel grids, palette values, or byte payloads."""


def _validate_pixels(
    pixels: Sequence[Sequence[int]], width: int, height: int, what: str
) -> None:
    if len(pixels) != height:
        raise PceFormatError(f"{what} requires exactly {height} rows; got {len(pixels)}")
    for y, row in enumerate(pixels):
        if len(row) != width:
            raise PceFormatError(
                f"{what} row {y} requires exactly {width} pixels; got {len(row)}"
            )
        for x, value in enumerate(row):
            if not isinstance(value, int) or not 0 <= value <= 15:
                raise PceFormatError(
                    f"{what} pixel ({x},{y}) must be an int in 0-15; got {value!r}"
                )


def encode_bg_tile(pixels: Sequence[Sequence[int]]) -> bytes:
    """Encode an 8x8 grid of 4-bit pixel values into a 32-byte PCE tile."""
    _validate_pixels(pixels, 8, 8, "background tile")
    out = bytearray(PCE_BG_TILE_BYTES)
    for y in range(8):
        planes = [0, 0, 0, 0]
        for x in range(8):
            value = pixels[y][x]
            bit = 1 << (7 - x)
            for p in range(4):
                if value & (1 << p):
                    planes[p] |= bit
        out[y * 2] = planes[0]
        out[y * 2 + 1] = planes[1]
        out[16 + y * 2] = planes[2]
        out[16 + y * 2 + 1] = planes[3]
    return bytes(out)


def decode_bg_tile(data: bytes) -> list[list[int]]:
    """Decode a 32-byte PCE tile into an 8x8 grid of 4-bit pixel values."""
    if len(data) != PCE_BG_TILE_BYTES:
        raise PceFormatError(
            f"background tile payload must be {PCE_BG_TILE_BYTES} bytes; got {len(data)}"
        )
    pixels = [[0] * 8 for _ in range(8)]
    for y in range(8):
        planes = (data[y * 2], data[y * 2 + 1], data[16 + y * 2], data[16 + y * 2 + 1])
        for x in range(8):
            bit = 7 - x
            pixels[y][x] = (
                ((planes[0] >> bit) & 1)
                | (((planes[1] >> bit) & 1) << 1)
                | (((planes[2] >> bit) & 1) << 2)
                | (((planes[3] >> bit) & 1) << 3)
            )
    return pixels


def encode_sprite_cell(pixels: Sequence[Sequence[int]]) -> bytes:
    """Encode a 16x16 grid of 4-bit pixel values into a 128-byte cell."""
    _validate_pixels(pixels, 16, 16, "sprite cell")
    out = bytearray(PCE_SPRITE_CELL_BYTES)
    for p in range(4):
        base = p * 32
        for y in range(16):
            word = 0
            for x in range(16):
                if pixels[y][x] & (1 << p):
                    word |= 1 << (15 - x)
            out[base + y * 2] = word & 0xFF
            out[base + y * 2 + 1] = word >> 8
    return bytes(out)


def decode_sprite_cell(data: bytes) -> list[list[int]]:
    """Decode a 128-byte cell into a 16x16 grid of 4-bit pixel values."""
    if len(data) != PCE_SPRITE_CELL_BYTES:
        raise PceFormatError(
            f"sprite cell payload must be {PCE_SPRITE_CELL_BYTES} bytes; got {len(data)}"
        )
    pixels = [[0] * 16 for _ in range(16)]
    for p in range(4):
        base = p * 32
        for y in range(16):
            word = data[base + y * 2] | (data[base + y * 2 + 1] << 8)
            for x in range(16):
                if word & (1 << (15 - x)):
                    pixels[y][x] |= 1 << p
    return pixels


def encode_palette_entry(*, g: int, r: int, b: int) -> int:
    """Pack 3-bit G/R/B channels into a 9-bit VCE color word."""
    for name, value in (("g", g), ("r", r), ("b", b)):
        if not isinstance(value, int) or not 0 <= value <= 7:
            raise PceFormatError(f"channel {name} must be an int in 0-7; got {value!r}")
    return (g << 6) | (r << 3) | b


def decode_palette_entry(word: int) -> tuple[int, int, int]:
    """Unpack a 9-bit VCE color word into ``(g, r, b)`` 3-bit channels."""
    if not isinstance(word, int) or not 0 <= word <= 511:
        raise PceFormatError(f"palette word must be an int in 0-511; got {word!r}")
    return ((word >> 6) & 7, (word >> 3) & 7, word & 7)


def encode_cram_words(words: Iterable[int]) -> bytes:
    """Serialize 9-bit color words as CRAM 16-bit little-endian entries."""
    out = bytearray()
    for index, word in enumerate(words):
        if not isinstance(word, int) or not 0 <= word <= 511:
            raise PceFormatError(
                f"CRAM entry {index} must be an int in 0-511; got {word!r}"
            )
        out.append(word & 0xFF)
        out.append(word >> 8)
    return bytes(out)


def quantize_channel_to_pce(value: int) -> int:
    """Snap an 8-bit channel to the nearest value the VCE can represent.

    Returns one of :data:`PCE_CHANNEL_LEVELS`, chosen by the same
    round-to-nearest-3-bit-index rule :func:`rgb888_to_grb333` uses per
    channel. Use this wherever a channel needs validating or previewing
    against the hardware grid, rather than reconstructing it by hand.
    """
    if not isinstance(value, int) or not 0 <= value <= 255:
        raise PceFormatError(f"channel must be an int in 0-255; got {value!r}")
    return quantize_channel(value, 3)


def rgb888_to_grb333(r: int, g: int, b: int) -> int:
    """Quantize an 8-bit RGB color to the nearest 9-bit GRB word."""
    for name, value in (("r", r), ("g", g), ("b", b)):
        if not isinstance(value, int) or not 0 <= value <= 255:
            raise PceFormatError(f"channel {name} must be an int in 0-255; got {value!r}")
    return encode_palette_entry(
        g=round(g * 7 / 255), r=round(r * 7 / 255), b=round(b * 7 / 255)
    )
