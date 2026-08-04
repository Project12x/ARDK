"""NES source-format codec.

The NES is an import format for ARDK rather than an export target: these
helpers read original pattern data so it can be re-authored and re-exported
for a modern target (the PC Engine codec in :mod:`pipeline.pce_format` is
the first consumer, via the zelda1-pce port).

Formats covered:

- ``nes_2bpp_planar`` — 8x8 tiles, 16 bytes. Plane 0 (the low bit of each
  pixel) occupies bytes ``0..7``, plane 1 (the high bit) bytes ``8..15``;
  within a plane byte, bit 7 is the leftmost pixel. Pixel values are 0-3.
- 8x16 sprite pairs — the NES tall-sprite mode stacks two consecutive
  tiles, top tile over bottom tile.
- The 64-entry master palette, quantized to true RGB or straight to a PCE
  9-bit GRB word.

Pixel values carry no color: a tile is a grid of 2-bit palette *indices*,
resolved at render time against one of the PPU's four sprite or background
palettes. :func:`apply_palette` performs that resolution, honoring the
hardware rule that index 0 is transparent for sprites but the backdrop
color for backgrounds.
"""

from __future__ import annotations

from typing import Iterable, NamedTuple, Sequence

__all__ = [
    "NES_MASTER_PALETTE",
    "NES_PALETTE_COLORS",
    "NES_TILE_BYTES",
    "NesFormatError",
    "apply_palette",
    "assemble_sprite_8x16",
    "decode_tile",
    "decode_tiles",
    "encode_tile",
    "group_tiles",
    "join_horizontal",
    "TILE_LAYOUTS",
    "nes_color_to_grb333",
    "nes_color_to_rgb888",
    "NesPaletteSet",
    "PPU_PALETTE_TRANSFER_BYTES",
    "collect_palettes",
    "parse_ppu_palette_transfer",
]

NES_TILE_BYTES = 16
NES_PALETTE_COLORS = 4

# Adapted from fogleman/nes nes/palette.go at commit
# 3880f3400500b1ff2e89af4e12e90be46c73ae07 (MIT). See THIRD_PARTY_LICENSES.md.
NES_MASTER_PALETTE: tuple[int, ...] = (
    0x666666, 0x002A88, 0x1412A7, 0x3B00A4, 0x5C007E, 0x6E0040, 0x6C0600, 0x561D00,
    0x333500, 0x0B4800, 0x005200, 0x004F08, 0x00404D, 0x000000, 0x000000, 0x000000,
    0xADADAD, 0x155FD9, 0x4240FF, 0x7527FE, 0xA01ACC, 0xB71E7B, 0xB53120, 0x994E00,
    0x6B6D00, 0x388700, 0x0C9300, 0x008F32, 0x007C8D, 0x000000, 0x000000, 0x000000,
    0xFFFEFF, 0x64B0FF, 0x9290FF, 0xC676FF, 0xF36AFF, 0xFE6ECC, 0xFE8170, 0xEA9E22,
    0xBCBE00, 0x88D800, 0x5CE430, 0x45E082, 0x48CDDE, 0x4F4F4F, 0x000000, 0x000000,
    0xFFFEFF, 0xC0DFFF, 0xD3D2FF, 0xE8C8FF, 0xFBC2FF, 0xFEC4EA, 0xFECCC5, 0xF7D8A5,
    0xE4E594, 0xCFEF96, 0xBDF4AB, 0xB3F3CC, 0xB5EBF2, 0xB8B8B8, 0x000000, 0x000000,
)


class NesFormatError(ValueError):
    """Raised for malformed pixel grids, palette values, or byte payloads."""


def _validate_pixels(pixels: Sequence[Sequence[int]], width: int, height: int) -> None:
    if len(pixels) != height:
        raise NesFormatError(f"tile requires exactly {height} rows; got {len(pixels)}")
    for y, row in enumerate(pixels):
        if len(row) != width:
            raise NesFormatError(
                f"tile row {y} requires exactly {width} pixels; got {len(row)}"
            )
        for x, value in enumerate(row):
            if not isinstance(value, int) or not 0 <= value <= 3:
                raise NesFormatError(
                    f"tile pixel ({x},{y}) must be an int in 0-3; got {value!r}"
                )


def encode_tile(pixels: Sequence[Sequence[int]]) -> bytes:
    """Encode an 8x8 grid of 2-bit pixel values into a 16-byte NES tile."""
    _validate_pixels(pixels, 8, 8)
    out = bytearray(NES_TILE_BYTES)
    for y in range(8):
        for x in range(8):
            value = pixels[y][x]
            bit = 1 << (7 - x)
            if value & 1:
                out[y] |= bit
            if value & 2:
                out[8 + y] |= bit
    return bytes(out)


def decode_tile(data: bytes) -> list[list[int]]:
    """Decode a 16-byte NES tile into an 8x8 grid of 2-bit pixel values."""
    if len(data) != NES_TILE_BYTES:
        raise NesFormatError(
            f"tile payload must be {NES_TILE_BYTES} bytes; got {len(data)}"
        )
    pixels = [[0] * 8 for _ in range(8)]
    for y in range(8):
        low, high = data[y], data[8 + y]
        for x in range(8):
            bit = 7 - x
            pixels[y][x] = ((low >> bit) & 1) | (((high >> bit) & 1) << 1)
    return pixels


def decode_tiles(data: bytes) -> list[list[list[int]]]:
    """Decode a packed pattern payload into consecutive 8x8 tiles."""
    if len(data) % NES_TILE_BYTES != 0:
        raise NesFormatError(
            f"pattern payload must be a multiple of {NES_TILE_BYTES} bytes; "
            f"got {len(data)}"
        )
    return [
        decode_tile(data[offset : offset + NES_TILE_BYTES])
        for offset in range(0, len(data), NES_TILE_BYTES)
    ]


def assemble_sprite_8x16(
    top: Sequence[Sequence[int]], bottom: Sequence[Sequence[int]]
) -> list[list[int]]:
    """Stack two 8x8 tiles into one 8x16 tall-sprite grid."""
    if len(top) != 8 or len(bottom) != 8:
        raise NesFormatError(
            f"tall sprite halves must be 8 rows each; got {len(top)} and {len(bottom)}"
        )
    width = len(top[0]) if top else 0
    for row in (*top, *bottom):
        if len(row) != width:
            raise NesFormatError("tall sprite halves must share one row width")
    return [list(row) for row in (*top, *bottom)]


def join_horizontal(grids: Sequence[Sequence[Sequence[int]]]) -> list[list[int]]:
    """Concatenate equal-height pixel grids left to right."""
    if not grids:
        raise NesFormatError("join_horizontal requires at least one grid")
    height = len(grids[0])
    for index, grid in enumerate(grids):
        if len(grid) != height:
            raise NesFormatError(
                f"grid {index} has {len(grid)} rows; expected {height}"
            )
    return [
        [value for grid in grids for value in grid[y]]
        for y in range(height)
    ]


#: Tiles consumed per assembled cell, by layout name.
TILE_LAYOUTS: dict[str, int] = {
    "tiles8x8": 1,
    "sprites8x16": 2,
    "sprites16x16": 4,
}


def group_tiles(
    tiles: Sequence[Sequence[Sequence[int]]], layout: str
) -> list[list[list[int]]]:
    """Assemble decoded tiles into cells using a NES sprite convention.

    ``tiles8x8`` keeps tiles as-is. ``sprites8x16`` stacks each consecutive
    pair into one tall sprite. ``sprites16x16`` builds two tall sprites and
    joins them side by side, the usual shape of a character-sized
    metasprite; tiles arrive in left-column-then-right-column order.
    """
    if layout not in TILE_LAYOUTS:
        raise NesFormatError(
            f"unknown layout {layout!r}; expected one of "
            f"{', '.join(sorted(TILE_LAYOUTS))}"
        )
    per_cell = TILE_LAYOUTS[layout]
    if len(tiles) % per_cell != 0:
        raise NesFormatError(
            f"layout {layout!r} consumes {per_cell} tiles per cell; "
            f"{len(tiles)} tiles do not divide evenly"
        )

    cells: list[list[list[int]]] = []
    for base in range(0, len(tiles), per_cell):
        if layout == "tiles8x8":
            cells.append([list(row) for row in tiles[base]])
        elif layout == "sprites8x16":
            cells.append(assemble_sprite_8x16(tiles[base], tiles[base + 1]))
        else:
            left = assemble_sprite_8x16(tiles[base], tiles[base + 1])
            right = assemble_sprite_8x16(tiles[base + 2], tiles[base + 3])
            cells.append(join_horizontal([left, right]))
    return cells


def _validate_color_index(index: int) -> None:
    if not isinstance(index, int) or not 0 <= index < len(NES_MASTER_PALETTE):
        raise NesFormatError(
            f"NES color index must be an int in 0-{len(NES_MASTER_PALETTE) - 1}; "
            f"got {index!r}"
        )


def nes_color_to_rgb888(index: int) -> tuple[int, int, int]:
    """Look up a 6-bit NES color index as an 8-bit RGB triple."""
    _validate_color_index(index)
    rgb = NES_MASTER_PALETTE[index]
    return ((rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF)


def nes_color_to_grb333(index: int) -> int:
    """Quantize a NES color index straight to a PCE 9-bit GRB color word."""
    from pipeline.pce_format import rgb888_to_grb333

    r, g, b = nes_color_to_rgb888(index)
    return rgb888_to_grb333(r, g, b)


#: Full record length: 2 address bytes, 1 length byte, 32 colors, terminator.
PPU_PALETTE_TRANSFER_BYTES = 36


class NesPaletteSet(NamedTuple):
    """The four background and four sprite palettes held in PPU palette RAM."""

    background: tuple[tuple[int, int, int, int], ...]
    sprite: tuple[tuple[int, int, int, int], ...]


def parse_ppu_palette_transfer(
    data: bytes, *, require_terminator: bool = True
) -> NesPaletteSet:
    """Read a full-palette PPU transfer record into its eight palettes.

    Games commonly stage palette updates as VRAM transfer records — target
    address high/low, byte count, payload, terminator — and a full palette
    load is the record targeting ``$3F00`` with 32 bytes: four background
    palettes followed by four sprite palettes, four colors each. ``data``
    may be a larger block that merely *begins* with the record.

    Pass ``require_terminator=False`` for games whose transfer lists use a
    different sentinel, or when reading a bare 35-byte record.
    """
    if len(data) < PPU_PALETTE_TRANSFER_BYTES - (0 if require_terminator else 1):
        raise NesFormatError(
            f"palette transfer record is too short: got {len(data)} bytes"
        )
    if data[0] != 0x3F or data[1] != 0x00:
        raise NesFormatError(
            f"expected a transfer to PPU $3F00; got ${data[0]:02X}{data[1]:02X}"
        )
    if data[2] != 0x20:
        raise NesFormatError(
            f"expected a 32-byte palette payload; got {data[2]} bytes"
        )
    if require_terminator and data[35] != 0xFF:
        raise NesFormatError(
            f"palette transfer record is missing its $FF terminator; "
            f"got ${data[35]:02X}"
        )

    colors = data[3:35]
    for offset, value in enumerate(colors):
        if value > 0x3F:
            raise NesFormatError(
                f"palette color {offset} is outside the 6-bit range: ${value:02X}"
            )

    def rows(base: int) -> tuple[tuple[int, int, int, int], ...]:
        return tuple(
            tuple(colors[base + row * 4 + index] for index in range(4))
            for row in range(4)
        )

    return NesPaletteSet(background=rows(0), sprite=rows(16))


def collect_palettes(
    palette_sets: Iterable[NesPaletteSet], *, kind: str = "sprite"
) -> list[tuple[int, int, int, int]]:
    """Gather the distinct palettes used across several palette loads.

    NES games swap palettes per area because only four sprite and four
    background rows exist at once, so the set a game *authors* is usually
    larger than the set it can *show*. Counting the distinct rows across
    every area measures how much of that swapping a wider palette budget
    would make unnecessary. Order follows first appearance.
    """
    if kind not in ("sprite", "background"):
        raise NesFormatError(f"kind must be 'sprite' or 'background'; got {kind!r}")

    seen: dict[tuple[int, int, int, int], None] = {}
    for palettes in palette_sets:
        for row in getattr(palettes, kind):
            seen.setdefault(row, None)
    return list(seen)


def apply_palette(
    pixels: Sequence[Sequence[int]],
    palette: Sequence[int],
    *,
    transparent_index: int | None = 0,
) -> list[list[tuple[int, int, int, int]]]:
    """Resolve 2-bit pixel indices against one NES palette into RGBA.

    ``palette`` holds four 6-bit NES color indices. ``transparent_index``
    defaults to 0, matching sprite rendering; pass ``None`` for backgrounds,
    where index 0 draws the opaque backdrop color instead.
    """
    if len(palette) != NES_PALETTE_COLORS:
        raise NesFormatError(
            f"palette requires exactly {NES_PALETTE_COLORS} color indices; "
            f"got {len(palette)}"
        )
    for entry in palette:
        _validate_color_index(entry)

    rgba: list[list[tuple[int, int, int, int]]] = []
    for y, row in enumerate(pixels):
        out_row: list[tuple[int, int, int, int]] = []
        for x, value in enumerate(row):
            if not isinstance(value, int) or not 0 <= value < NES_PALETTE_COLORS:
                raise NesFormatError(
                    f"pixel ({x},{y}) must be an int in 0-{NES_PALETTE_COLORS - 1}; "
                    f"got {value!r}"
                )
            r, g, b = nes_color_to_rgb888(palette[value])
            alpha = 0 if value == transparent_index else 255
            out_row.append((r, g, b, alpha))
        rgba.append(out_row)
    return rgba
