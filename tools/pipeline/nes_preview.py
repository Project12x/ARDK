"""Contact-sheet previews for NES pattern data.

Renders decoded pixel grids (see :mod:`pipeline.nes_format`) through one NES
palette into an inspectable image. This is a review aid for enhancement
work — comparing original art against re-authored art — not part of any
export path, so it stays out of the codec module and its PIL dependency
stays optional to importers of that codec.
"""

from __future__ import annotations

from typing import Sequence

from PIL import Image

from pipeline.nes_format import NesFormatError, apply_palette

__all__ = ["build_palette_matrix", "render_sheet"]

DEFAULT_BACKGROUND = (24, 26, 24)


def build_palette_matrix(
    cells: Sequence[Sequence[Sequence[int]]],
    palettes: Sequence[Sequence[int]],
) -> tuple[list[Sequence[Sequence[int]]], list[Sequence[int]]]:
    """Repeat one set of art once per palette, as rows of a matrix.

    Returns ``(cells, cell_palettes)`` ready for :func:`render_sheet` with
    ``columns=len(cells)``, giving one row per palette. Useful for seeing
    every recolor a game defines for the same art at once — on the source
    hardware they were mutually exclusive.
    """
    if not cells:
        raise NesFormatError("build_palette_matrix requires at least one cell")
    if not palettes:
        raise NesFormatError("build_palette_matrix requires at least one palette")

    matrix_cells: list[Sequence[Sequence[int]]] = []
    matrix_palettes: list[Sequence[int]] = []
    for palette in palettes:
        for cell in cells:
            matrix_cells.append(cell)
            matrix_palettes.append(palette)
    return matrix_cells, matrix_palettes


def render_sheet(
    cells: Sequence[Sequence[Sequence[int]]],
    palette: Sequence[int] | None = None,
    *,
    cell_palettes: Sequence[Sequence[int]] | None = None,
    columns: int = 16,
    scale: int = 4,
    gutter: int = 2,
    background: tuple[int, int, int] = DEFAULT_BACKGROUND,
    transparent_index: int | None = 0,
) -> Image.Image:
    """Lay out decoded pixel grids as a scaled contact sheet.

    Pass ``palette`` to color every cell the same way, or ``cell_palettes``
    to give each cell its own — the latter shows combinations the source
    hardware could not display simultaneously.

    Cells may differ in size; every slot reserves the largest cell's
    dimensions so rows stay aligned. ``transparent_index`` follows
    :func:`pipeline.nes_format.apply_palette` — transparent pixels show the
    backdrop, which is deliberately not a NES color so it reads as "no
    pixel here" rather than as art.
    """
    if (palette is None) == (cell_palettes is None):
        raise NesFormatError(
            "render_sheet needs exactly one of palette or cell_palettes"
        )
    if not cells:
        raise NesFormatError("render_sheet requires at least one cell")
    if cell_palettes is not None and len(cell_palettes) != len(cells):
        raise NesFormatError(
            f"cell_palettes must hold one palette per cell; got "
            f"{len(cell_palettes)} for {len(cells)} cells"
        )
    if columns < 1:
        raise NesFormatError(f"columns must be at least 1; got {columns}")
    if scale < 1:
        raise NesFormatError(f"scale must be at least 1; got {scale}")
    if gutter < 0:
        raise NesFormatError(f"gutter must not be negative; got {gutter}")

    cell_width = max(len(row) for cell in cells for row in cell)
    cell_height = max(len(cell) for cell in cells)
    slot_width = cell_width * scale + gutter
    slot_height = cell_height * scale + gutter
    rows = (len(cells) + columns - 1) // columns

    image = Image.new(
        "RGB",
        (columns * slot_width + gutter, rows * slot_height + gutter),
        background,
    )

    for index, cell in enumerate(cells):
        cell_palette = palette if palette is not None else cell_palettes[index]
        rgba = apply_palette(cell, cell_palette, transparent_index=transparent_index)
        origin_x = (index % columns) * slot_width + gutter
        origin_y = (index // columns) * slot_height + gutter
        for y, row in enumerate(rgba):
            for x, (r, g, b, alpha) in enumerate(row):
                if alpha == 0:
                    continue
                left = origin_x + x * scale
                top = origin_y + y * scale
                for dy in range(scale):
                    for dx in range(scale):
                        image.putpixel((left + dx, top + dy), (r, g, b))

    return image
