"""Repack one native 4bpp Mega Drive sprite for independently selected vertical bands."""

from dataclasses import dataclass


def pack_sprite_bands(words, width_tiles, band_heights):
    """Return column-major 8-word tiles per hardware sprite, in top-to-bottom band order."""
    heights = tuple(band_heights)
    if not 1 <= width_tiles <= 4 or not heights or any(not 1 <= h <= 4 for h in heights):
        raise ValueError("Each band must fit a 1..4 by 1..4 tile hardware sprite")
    height = sum(heights)
    if len(words) != width_tiles * height * 8:
        raise ValueError("Source word count does not match the frame dimensions")
    result = []
    top = 0
    for rows in heights:
        for x in range(width_tiles):
            start = (x * height + top) * 8
            result.extend(words[start:start + rows * 8])
        top += rows
    return result


@dataclass(frozen=True)
class SpriteBand:
    """Fixed SAT rectangle and frame-relative tile offset. Dimensions are tiles."""
    x: int
    y: int
    width: int
    height: int
    tile_offset: int


def trim_sprite_bands(frames, width_tiles, band_heights):
    """Return shared rectangles and packed frames. Zero nibbles are transparent.

    Inputs use the same native column-major layout as pack_sprite_bands.
    Union each band's bounds across poses so its SAT position, dimensions and
    tile offset remain stable when the game selects a different frame.
    """
    heights = tuple(band_heights)
    if not frames:
        raise ValueError("At least one pose is required")
    height_tiles = sum(heights)
    if width_tiles < 1 or not heights or any(not 1 <= h <= 4 for h in heights):
        raise ValueError("Expected positive width and 1..4 tile band heights")
    if any(len(frame) != width_tiles * height_tiles * 8 for frame in frames):
        raise ValueError("Source word count does not match the frame dimensions")
    result = [[] for _ in frames]
    layout = []
    y = 0
    for height in heights:
        starts = [(x * height_tiles + y) * 8 for x in range(width_tiles)]
        occupied = [x for x, start in enumerate(starts)
                    if any(any(frame[start:start + height * 8]) for frame in frames)]
        while occupied:
            left = occupied[0]
            covered = [x for x in occupied if x < left + 4]
            width = covered[-1] - left + 1
            layout.append(SpriteBand(left, y, width, height, len(result[0]) // 8))
            for output, frame in zip(result, frames):
                for start in starts[left:left + width]:
                    output.extend(frame[start:start + height * 8])
            occupied = occupied[len(covered):]
        y += height
    return layout, result
