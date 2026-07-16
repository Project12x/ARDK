"""Constrained conversion of RGB artwork to VIC-II multicolor character screens.

Unlike independent palette conversion, a multicolor character screen has three
screen-wide colors and one color-RAM color per cell.  This module solves those
constraints together, then packs and deduplicates the resulting characters.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from itertools import combinations
from typing import Iterable, Sequence

from PIL import Image

from .c64_export import C64_MAX_CHARACTERS, encode_multicolor_character
from .palette_converter import C64_PALETTE, color_distance_lab


RGB = tuple[int, int, int]


@dataclass(frozen=True)
class C64MulticolorScreen:
    """Packed VIC-II multicolor character-screen assets."""

    width_cells: int
    height_cells: int
    background: int
    shared_colors: tuple[int, int]
    charset: bytes
    screen: bytes
    color_ram: bytes
    error: float

    @property
    def global_colors(self) -> tuple[int, int, int]:
        return (self.background, *self.shared_colors)

    @property
    def character_count(self) -> int:
        return len(self.charset) // 8

    def render_preview(
        self,
        *,
        palette: Sequence[RGB] = C64_PALETTE,
    ) -> Image.Image:
        """Render the packed screen using the selected display palette."""
        if len(palette) != 16:
            raise ValueError("C64 preview palette must contain exactly 16 colors")
        image = Image.new(
            "RGB",
            (self.width_cells * 8, self.height_cells * 8),
            tuple(palette[self.background]),
        )
        pixels = image.load()
        for cell_y in range(self.height_cells):
            for cell_x in range(self.width_cells):
                offset = cell_y * self.width_cells + cell_x
                character = self.screen[offset]
                local_color = self.color_ram[offset] & 0x07
                colors = (self.background, *self.shared_colors, local_color)
                for y in range(8):
                    packed = self.charset[character * 8 + y]
                    for logical_x in range(4):
                        code = (packed >> (6 - logical_x * 2)) & 0x03
                        rgb = tuple(palette[colors[code]])
                        x = cell_x * 8 + logical_x * 2
                        pixels[x, cell_y * 8 + y] = rgb
                        pixels[x + 1, cell_y * 8 + y] = rgb
        return image


def _validate_palette(palette: Sequence[RGB]) -> tuple[RGB, ...]:
    result = tuple(tuple(int(channel) for channel in color) for color in palette)
    if len(result) != 16:
        raise ValueError("C64 palette must contain exactly 16 colors")
    if any(len(color) != 3 or any(channel < 0 or channel > 255 for channel in color)
           for color in result):
        raise ValueError("C64 palette colors must be RGB triples in the range 0-255")
    return result


def _cell_pairs(
    pixels,
    origin_x: int,
    origin_y: int,
) -> tuple[tuple[RGB, RGB], ...]:
    return tuple(
        (
                tuple(pixels[x, origin_y + y]),
                tuple(pixels[x + 1, origin_y + y]),
        )
        for y in range(8)
        for x in (origin_x + logical_x * 2 for logical_x in range(4))
    )


def optimize_c64_multicolor_screen(
    image: Image.Image,
    *,
    palette: Sequence[RGB] = C64_PALETTE,
    background_candidates: Iterable[int] = range(16),
    shared_candidates: Iterable[int] = range(16),
    local_candidates: Iterable[int] = range(8),
    max_characters: int = C64_MAX_CHARACTERS,
) -> C64MulticolorScreen:
    """Convert an RGB image to a legal multicolor character screen.

    The solver exhaustively selects one background and an unordered pair of
    shared colors.  For each candidate triple it independently selects the
    best legal color-RAM color for every cell using CIE Lab distance.  Once the
    screen-wide palette is fixed, horizontal source-pixel pairs are assigned to
    the least-error VIC-II code and the resulting characters are deduplicated.

    Inputs must be an exact multiple of 8x8 pixels.  Deterministic numeric and
    byte-order tie breaks make identical inputs produce identical assets.
    """
    if image.width == 0 or image.height == 0:
        raise ValueError("C64 screen input cannot be empty")
    if image.width % 8 or image.height % 8:
        raise ValueError(
            f"C64 screen dimensions must be multiples of 8x8; got {image.width}x{image.height}"
        )
    if max_characters < 1 or max_characters > C64_MAX_CHARACTERS:
        raise ValueError("max_characters must be in the range 1-256")

    target_palette = _validate_palette(palette)
    backgrounds = tuple(sorted(set(int(value) for value in background_candidates)))
    shared = tuple(sorted(set(int(value) for value in shared_candidates)))
    locals_ = tuple(sorted(set(int(value) for value in local_candidates)))
    if not backgrounds or not shared or not locals_:
        raise ValueError("palette candidate sets cannot be empty")
    if any(value < 0 or value > 15 for value in backgrounds + shared):
        raise ValueError("global C64 color candidates must be in the range 0-15")
    if any(value < 0 or value > 7 for value in locals_):
        raise ValueError("multicolor character local colors must be in the range 0-7")
    shared_pairs = tuple(combinations(shared, 2))
    if not shared_pairs:
        raise ValueError("at least two distinct shared-color candidates are required")

    rgb_image = image.convert("RGB")
    pixels = rgb_image.load()
    width_cells = image.width // 8
    height_cells = image.height // 8
    cells = [
        _cell_pairs(pixels, x * 8, y * 8)
        for y in range(height_cells)
        for x in range(width_cells)
    ]
    pair_histograms = [tuple(sorted(Counter(cell).items())) for cell in cells]
    histogram_counts = Counter(pair_histograms)
    source_colors = sorted({
        color
        for histogram in pair_histograms
        for pair, _ in histogram
        for color in pair
    })
    distances = {
        color: tuple(color_distance_lab(color, target) for target in target_palette)
        for color in source_colors
    }

    best_key: tuple[float, int, int, int] | None = None
    best_globals: tuple[int, int, int] | None = None
    for background in backgrounds:
        for shared_a, shared_b in shared_pairs:
            if background in (shared_a, shared_b):
                continue
            total = 0.0
            for histogram, cell_count in histogram_counts.items():
                cell_best = float("inf")
                for local in locals_:
                    error = sum(
                        count * min(
                            distances[left][background] + distances[right][background],
                            distances[left][shared_a] + distances[right][shared_a],
                            distances[left][shared_b] + distances[right][shared_b],
                            distances[left][local] + distances[right][local],
                        )
                        for (left, right), count in histogram
                    )
                    if error < cell_best:
                        cell_best = error
                total += cell_count * cell_best
            key = (total, background, shared_a, shared_b)
            if best_key is None or key < best_key:
                best_key = key
                best_globals = (background, shared_a, shared_b)

    if best_key is None or best_globals is None:
        raise ValueError("candidate sets do not contain three distinct global colors")
    background, shared_a, shared_b = best_globals
    charset = bytearray()
    screen = bytearray()
    color_ram = bytearray()
    character_indices: dict[bytes, int] = {}
    optimized_cells: dict[tuple[tuple[RGB, RGB], ...], tuple[float, int, bytes]] = {}
    final_error = 0.0

    for cell_y in range(height_cells):
        for cell_x in range(width_cells):
            cell = cells[cell_y * width_cells + cell_x]
            best_cell = optimized_cells.get(cell)
            if best_cell is None:
                for local in locals_:
                    codes: list[int] = []
                    cell_error = 0.0
                    choices = (background, shared_a, shared_b, local)
                    for left, right in cell:
                        code, pair_error = min(
                            ((
                                code,
                                distances[left][color] + distances[right][color],
                            ) for code, color in enumerate(choices)),
                            key=lambda item: (item[1], item[0]),
                        )
                        codes.append(code)
                        cell_error += pair_error
                    packed = encode_multicolor_character(codes)
                    candidate = (cell_error, local, packed)
                    if best_cell is None or candidate < best_cell:
                        best_cell = candidate
                assert best_cell is not None
                optimized_cells[cell] = best_cell

            assert best_cell is not None
            cell_error, local, packed = best_cell
            final_error += cell_error
            character = character_indices.get(packed)
            if character is None:
                character = len(character_indices)
                if character >= max_characters:
                    raise ValueError(
                        f"optimized screen requires more than {max_characters} unique characters"
                    )
                character_indices[packed] = character
                charset.extend(packed)
            screen.append(character)
            color_ram.append(0x08 | local)

    return C64MulticolorScreen(
        width_cells=width_cells,
        height_cells=height_cells,
        background=background,
        shared_colors=(shared_a, shared_b),
        charset=bytes(charset),
        screen=bytes(screen),
        color_ram=bytes(color_ram),
        error=final_error,
    )


__all__ = ["C64MulticolorScreen", "optimize_c64_multicolor_screen"]
