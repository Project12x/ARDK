"""Repack one native 4bpp Mega Drive sprite for independently selected vertical bands."""

from dataclasses import dataclass
from functools import lru_cache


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


@dataclass(frozen=True)
class SpriteRectangle:
    """One hardware rectangle. Origins are pixels and dimensions are tiles."""
    x: int
    y: int
    width: int
    height: int


def plan_sprite_rectangle(frames, width_tiles, height_tiles):
    """Pack one pixel-aligned rectangle shared by a clip of native word frames."""
    if not frames or not (1 <= width_tiles <= 4 and 1 <= height_tiles <= 4):
        raise ValueError("Expected poses on a 1..4 tile hardware sprite canvas")
    if any(len(frame) != width_tiles * height_tiles * 8 for frame in frames):
        raise ValueError("Source word count does not match the frame dimensions")
    w, h = width_tiles * 8, height_tiles * 8
    decoded = []
    for frame in frames:
        rows = [bytearray(w) for _ in range(h)]
        for column in range(width_tiles):
            for row in range(h):
                word = frame[(column * height_tiles) * 8 + row]
                rows[row][column * 8:(column + 1) * 8] = bytes(
                    (word >> shift) & 15 for shift in range(28, -1, -4)
                )
        decoded.append(rows)
    ink = [(x, y) for rows in decoded for y, row in enumerate(rows) for x, value in enumerate(row) if value]
    if not ink:
        return SpriteRectangle(0, 0, 1, 1), [[0] * 8 for _ in frames]

    x_min, x_max = min(x for x, _ in ink), max(x for x, _ in ink)
    y_min, y_max = min(y for _, y in ink), max(y for _, y in ink)
    width = (x_max - x_min + 8) // 8
    height = (y_max - y_min + 8) // 8
    x = min(x_min, w - width * 8)
    y = min(y_min, h - height * 8)
    packed = []
    for rows in decoded:
        words = []
        for column in range(x, x + width * 8, 8):
            for py in range(y, y + height * 8):
                word = 0
                for nibble in rows[py][column:column + 8]:
                    word = (word << 4) | nibble
                words.append(word)
        packed.append(words)
    return SpriteRectangle(x, y, width, height), packed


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

def plan_sprite_bands(frames, width_tiles, height_tiles, *, max_entries,
                      max_line_sprites=20, max_line_columns=40):
    """Minimize resident tiles for a clip within the supplied H40 sprite budget.

    All poses share geometry. Rectangles in a horizontal band have equal
    height. Search all such bands of 1..4 rows and all legal column splits.
    Each candidate charges the complete rectangle to every covered scanline.
    """
    if not (1 <= max_entries <= 80 and 1 <= max_line_sprites <= 20 and 1 <= max_line_columns <= 40):
        raise ValueError("Budget exceeds H40 limits or has no sprite capacity")
    if not frames or not (1 <= width_tiles <= 64 and 1 <= height_tiles <= 64):
        raise ValueError("Expected poses and a 1..64 tile canvas on each axis")
    if any(len(frame) != 8 * width_tiles * height_tiles for frame in frames):
        raise ValueError("Source word count does not match the frame dimensions")

    occupied_rows = [set() for _ in range(height_tiles)]
    for x in range(width_tiles):
        for y in range(height_tiles):
            start = 8 * (x * height_tiles + y)
            if any(any(frame[start:start + 8]) for frame in frames):
                occupied_rows[y].add(x)

    @lru_cache(None)
    def horizontal(columns):
        # For each entry count retain the narrowest legal cover of these columns.
        if not columns:
            return {0: (0, ())}
        best = {}
        left = columns[0]
        for index, right in enumerate(columns):
            width = right - left + 1
            if width > 4:
                break
            for count, (cost, tail) in horizontal(columns[index + 1:]).items():
                used = count + 1
                total_width = width + cost
                if used <= max_line_sprites and total_width <= max_line_columns:
                    candidate = total_width, ((left, width),) + tail
                    if used not in best or candidate < best[used]:
                        best[used] = candidate
        return best

    @lru_cache(None)
    def vertical(y, available):
        if y == height_tiles:
            return 0, 0, ()
        best = None
        columns = set()
        for height in range(1, min(4, height_tiles - y) + 1):
            columns.update(occupied_rows[y + height - 1])
            for used, (width, spans) in horizontal(tuple(sorted(columns))).items():
                if used > available:
                    continue
                tail = vertical(y + height, available - used)
                if tail is None:
                    continue
                rects = tuple((x, y, w, height) for x, w in spans)
                candidate = width * height + tail[0], used + tail[1], rects + tail[2]
                if best is None or candidate < best:
                    best = candidate
        return best

    plan = vertical(0, max_entries)
    if plan is None:
        raise ValueError("No lossless horizontal-band layout fits the supplied sprite budget")
    layout = []
    packed = [[] for _ in frames]
    for x, y, w, h in plan[2]:
        layout.append(SpriteBand(x, y, w, h, len(packed[0]) // 8))
        for out, frame in zip(packed, frames):
            for col in range(x, x + w):
                start = (col * height_tiles + y) * 8
                out.extend(frame[start:start + h * 8])
    return layout, packed
