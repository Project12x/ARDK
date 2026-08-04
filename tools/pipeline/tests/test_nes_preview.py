"""Coverage for the NES pattern-sheet preview renderer."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.nes_format import NesFormatError  # noqa: E402
from pipeline.nes_preview import build_palette_matrix, render_sheet  # noqa: E402

# Link's overworld sprite row: transparent, tunic green, skin, brown.
LINK_PALETTE = [0x0F, 0x29, 0x27, 0x17]
GREEN = (0x88, 0xD8, 0x00)
SKIN = (0xEA, 0x9E, 0x22)
BACKDROP = (24, 26, 24)


def _solid(value: int, width: int = 8, height: int = 8) -> list[list[int]]:
    return [[value] * width for _ in range(height)]


def test_sheet_geometry_accounts_for_scale_gutter_and_wrap():
    # 3 cells of 8x8 at scale 2 in a 2-column grid wraps to 2 rows.
    image = render_sheet(
        [_solid(1), _solid(2), _solid(3)],
        LINK_PALETTE,
        columns=2,
        scale=2,
        gutter=4,
    )
    assert image.size == (2 * (16 + 4) + 4, 2 * (16 + 4) + 4)


def test_sheet_paints_palette_colors_at_the_expected_scale():
    image = render_sheet([_solid(1)], LINK_PALETTE, columns=1, scale=3, gutter=2)
    rgb = image.convert("RGB")
    assert rgb.getpixel((2, 2)) == GREEN
    assert rgb.getpixel((2 + 23, 2 + 23)) == GREEN     # last cell pixel
    assert rgb.getpixel((0, 0)) == BACKDROP            # gutter


def test_sheet_shows_the_backdrop_through_transparent_pixels():
    image = render_sheet([_solid(0)], LINK_PALETTE, columns=1, scale=1, gutter=1)
    assert image.convert("RGB").getpixel((1, 1)) == BACKDROP


def test_sheet_renders_index_0_opaque_when_transparency_is_disabled():
    image = render_sheet(
        [_solid(0)], LINK_PALETTE, columns=1, scale=1, gutter=1,
        transparent_index=None,
    )
    # NES color $0F is black, distinct from the preview backdrop.
    assert image.convert("RGB").getpixel((1, 1)) == (0, 0, 0)


def test_sheet_accepts_mixed_cell_sizes_by_reserving_the_largest():
    tall = [[2] * 8 for _ in range(16)]
    image = render_sheet([_solid(1), tall], LINK_PALETTE, columns=2, scale=1, gutter=0)
    assert image.size == (16, 16)
    rgb = image.convert("RGB")
    assert rgb.getpixel((0, 0)) == GREEN
    assert rgb.getpixel((8, 15)) == SKIN    # tall cell reaches the last row
    assert rgb.getpixel((0, 15)) == BACKDROP  # short cell does not


def test_sheet_uses_a_custom_backdrop_color():
    image = render_sheet(
        [_solid(0)], LINK_PALETTE, columns=1, scale=1, gutter=1,
        background=(255, 0, 255),
    )
    assert image.convert("RGB").getpixel((0, 0)) == (255, 0, 255)


def test_sheet_paints_each_cell_with_its_own_palette():
    # The whole point of a wider palette budget: colors that the source
    # hardware could only show one at a time, shown together.
    blue = [0x0F, 0x02, 0x22, 0x30]
    image = render_sheet(
        [_solid(1), _solid(1)],
        cell_palettes=[LINK_PALETTE, blue],
        columns=2, scale=1, gutter=0,
    )
    rgb = image.convert("RGB")
    assert rgb.getpixel((0, 0)) == GREEN
    assert rgb.getpixel((8, 0)) == (0x14, 0x12, 0xA7)


def test_sheet_requires_exactly_one_palette_source():
    with pytest.raises(NesFormatError, match="palette"):
        render_sheet([_solid(1)])
    with pytest.raises(NesFormatError, match="palette"):
        render_sheet([_solid(1)], LINK_PALETTE, cell_palettes=[LINK_PALETTE])


def test_sheet_requires_one_palette_per_cell():
    with pytest.raises(NesFormatError, match="one palette per cell"):
        render_sheet([_solid(1), _solid(2)], cell_palettes=[LINK_PALETTE])


def test_palette_matrix_repeats_the_art_once_per_palette():
    blue = [0x0F, 0x02, 0x22, 0x30]
    cells = [_solid(1), _solid(2)]
    matrix_cells, matrix_palettes = build_palette_matrix(cells, [LINK_PALETTE, blue])
    # One row per palette, in palette order, art order preserved within a row.
    assert len(matrix_cells) == 4 and len(matrix_palettes) == 4
    assert matrix_cells[0] == cells[0] and matrix_cells[1] == cells[1]
    assert matrix_palettes[:2] == [LINK_PALETTE, LINK_PALETTE]
    assert matrix_palettes[2:] == [blue, blue]


def test_palette_matrix_row_width_drives_the_sheet_layout():
    blue = [0x0F, 0x02, 0x22, 0x30]
    cells = [_solid(1), _solid(1)]
    matrix_cells, matrix_palettes = build_palette_matrix(cells, [LINK_PALETTE, blue])
    image = render_sheet(
        matrix_cells, cell_palettes=matrix_palettes,
        columns=len(cells), scale=1, gutter=0,
    )
    rgb = image.convert("RGB")
    assert image.size == (16, 16)
    assert rgb.getpixel((0, 0)) == GREEN                  # row 0, palette 0
    assert rgb.getpixel((0, 8)) == (0x14, 0x12, 0xA7)     # row 1, palette 1


def test_palette_matrix_rejects_empty_inputs():
    with pytest.raises(NesFormatError):
        build_palette_matrix([], [LINK_PALETTE])
    with pytest.raises(NesFormatError):
        build_palette_matrix([_solid(1)], [])


def test_sheet_rejects_an_empty_cell_list():
    with pytest.raises(NesFormatError):
        render_sheet([], LINK_PALETTE)


def test_sheet_rejects_non_positive_columns_and_scale():
    with pytest.raises(NesFormatError):
        render_sheet([_solid(1)], LINK_PALETTE, columns=0)
    with pytest.raises(NesFormatError):
        render_sheet([_solid(1)], LINK_PALETTE, scale=0)


def test_sheet_propagates_palette_validation():
    with pytest.raises(NesFormatError):
        render_sheet([_solid(1)], [0x0F, 0x29, 0x27])
