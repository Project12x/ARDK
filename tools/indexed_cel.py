"""Pack already-indexed artwork without a palette pass or index remapping."""
from operator import index
from typing import NamedTuple


class Cel(NamedTuple):
    dx: int
    dy: int
    width: int
    height: int
    pitch: int
    data: bytes


def _rows(pixels, depth):
    view = memoryview(pixels)
    if view.ndim != 2 or view.format != "B" or not all(view.shape):
        raise ValueError("expected a nonempty 2D uint8 buffer")
    height, width = view.shape
    # Logical row order also covers cropped and negative-stride views.
    data = view.tobytes()
    if max(data) >= 1 << depth:
        raise ValueError(f"palette index exceeds {depth} bits")
    return [data[i:i + width] for i in range(0, height * width, width)]


def _bounds(rows):
    width = len(rows[0])
    left, top, right, bottom = width, len(rows), 0, 0
    for y, row in enumerate(rows):
        end = len(row.rstrip(b"\0"))
        if end:
            left = min(left, width - len(row.lstrip(b"\0")))
            top = min(top, y)
            right = max(right, end)
            bottom = y + 1
    return (left, top, right, bottom) if bottom else None


def indexed_bounds(pixels):
    """Return nonzero 4bpp ink bounds (left, top, exclusive right, exclusive bottom) or None."""
    return _bounds(_rows(pixels, 4))


# Alignment and minimum in pixels, then nibble occupied by the left pixel.
_CELS = {
    "packed": (2, 0, "high"),
    "saturn": (8, 0, "high"),
    "ps1": (8, 16, "low"),
    "ps2": (32, 0, "low"),      # GS PSMT4 in whole quadwords, so DMA can send rows in place
    "3do": (8, 16, "high"),
    "jaguar": (16, 0, "high"),
}


def pack_cel(pixels, *, pivot=(0, 0), layout, trim=True, flip=False):
    """Return signed offsets, tight pixel dimensions, byte pitch and packed rows."""
    if layout not in _CELS:
        raise ValueError("unknown cel layout")
    if type(trim) is not bool or type(flip) is not bool:
        raise TypeError("trim and flip must be booleans")
    px, py = pivot
    if isinstance(px, bool) or isinstance(py, bool):
        raise TypeError("expected integer pivot coordinates")
    px, py = index(px), index(py)
    rows = _rows(pixels, 4)
    top, left, right = 0, 0, len(rows[0])
    if trim:
        bounds = _bounds(rows)
        if bounds is None:
            return None
        left, top, right, bottom = bounds
        rows = rows[top:bottom]

    width = right - left
    dx = left - px
    if flip:
        dx = -dx - width
    align, minimum, nibble = _CELS[layout]
    pitch = max(minimum, ((width + align - 1) // align) * align) // 2
    first = 1 if nibble == "low" else 0
    data = bytearray()
    for row in rows:
        line = row[left:right]
        if flip:
            line = line[::-1]
        line = line.ljust(2 * pitch, b"\0")
        data.extend((hi << 4) | lo for hi, lo in zip(line[first::2], line[1 - first::2]))
    return Cel(dx, top - py, width, len(rows), pitch, bytes(data))


def gs_clut(colors, *, depth):
    """Little-endian 32-bit palette words in the PS2 GS CSM1 order.

    A 4bpp texture reads 16 entries in sequence. An 8bpp one reads 256, and
    the hardware exchanges entries 8-15 with 16-23 in every 32, however few
    the page uses. Short palettes are padded with transparent black."""
    words = [index(c) for c in colors]
    if depth not in (4, 8):
        raise ValueError("expected depth 4 or 8")
    if not 1 <= len(words) <= 1 << depth or min(words) < 0 or max(words) >= 1 << 32:
        raise ValueError("expected unsigned 32-bit colours that fit the depth")
    words += [0] * ((1 << depth) - len(words))
    if depth == 8:
        words = [words[(n & ~24) | (n & 8) << 1 | (n & 16) >> 1] for n in range(256)]
    return b"".join(word.to_bytes(4, "little") for word in words)


def _planes(rows, depth, *, reverse_bits=False):
    """Each plane holds contiguous rows, normally bit 7 on the left."""
    if len(rows[0]) % 8:
        raise ValueError("width must be a multiple of 8")
    planes = []
    for bit in range(depth):
        plane = []
        for row in rows:
            packed = bytearray()
            for start in range(0, len(row), 8):
                value = 0
                block = row[start:start + 8]
                for pixel in reversed(block) if reverse_bits else block:
                    value = (value << 1) | ((pixel >> bit) & 1)
                packed.append(value)
            plane.append(bytes(packed))
        planes.append(plane)
    return planes


def pack_planes(pixels, *, layout):
    """Pack four full-width bitplanes, low plane first, with no padding."""
    if layout not in ("aga", "planar"):
        raise ValueError("expected aga or planar")
    planes = _planes(_rows(pixels, 4), 4)
    groups = zip(*planes) if layout == "aga" else planes
    return b"".join(row for group in groups for row in group)


def pack_tiles(pixels, *, layout, depth=4):
    """Pack 8x8 tiles or 16x16 objects left to right then down."""
    if layout == "virtualboy":
        if type(depth) is not int or depth != 2:
            raise ValueError("virtualboy requires depth=2")
        rows = _rows(pixels, depth)
        if len(rows) % 8 or len(rows[0]) % 8:
            raise ValueError("both dimensions must be multiples of 8")
        # VIP stores each row as a little-endian word, left pixel in bits 1:0.
        data = bytearray()
        for top in range(0, len(rows), 8):
            for left in range(0, len(rows[0]), 8):
                for y in range(top, top + 8):
                    row = rows[y]
                    for x in (left, left + 4):
                        data.append(row[x] | (row[x + 1] << 2) |
                                    (row[x + 2] << 4) | (row[x + 3] << 6))
        return bytes(data)
    if layout not in ("snes", "gamegear", "pce", "neogeo") or type(depth) is not int or not (
            depth == 4 or (layout == "snes" and depth == 2)):
        raise ValueError("expected snes 2/4 bpp or gamegear, pce, neogeo 4 bpp")
    rows = _rows(pixels, depth)
    size = 16 if layout in ("pce", "neogeo") else 8
    if len(rows) % size or len(rows[0]) % size:
        raise ValueError(f"both dimensions must be multiples of {size}")
    planes = _planes(rows, depth, reverse_bits=layout == "neogeo")
    # SNES stores a whole tile's first plane pair before its second pair.
    group = 2 if layout == "snes" else 4
    data = bytearray()
    for top in range(0, len(rows), size):
        ys = range(top, top + size)
        for x in range(0, len(rows[0]) // 8, size // 8):
            if layout == "pce":
                # Same little-endian words as pipeline.pce_format.encode_sprite_cell.
                for plane in planes:
                    for y in ys:
                        data.extend((plane[y][x + 1], plane[y][x]))
            elif layout == "neogeo":
                for half in (x + 1, x):
                    for y in ys:
                        for bit in (0, 2, 1, 3):
                            data.append(planes[bit][y][half])
            else:
                for start in range(0, depth, group):
                    for y in ys:
                        for bit in range(start, start + group):
                            data.append(planes[bit][y][x])
    return bytes(data)
