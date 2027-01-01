"""Pack an indexed drawing as independently positioned Mode 4 objects.

All coordinates refer to the input canvas. Preserve the existing raster
(including internal holes) and allow objects to extend beyond its edges.
"""
from typing import NamedTuple

if __package__:
    from .indexed_cel import _rows, pack_tiles
else:
    from indexed_cel import _rows, pack_tiles


class Object(NamedTuple):
    x: int
    y: int
    patterns: bytes


def _bands(mask, width, height):
    # Slide the band boundaries. Within each band, the leftmost uncovered
    # column forces a new object. Starting there reaches farthest right.
    for pad in range(height):
        boxes = []
        for y in range(-pad, len(mask), height):
            ink = 0
            for row in mask[max(0, y):y + height]:
                ink |= row
            while ink:
                x = (ink & -ink).bit_length() - 1
                boxes.append((x, y))
                ink &= -1 << (x + width)
        yield boxes


def _stagger(mask, limit):
    # A diagonal reach can straddle two horizontal or vertical bands.
    # Search only when both simple covers exceed the page. A box covering
    # the first uncovered pixel can always start on its row.
    frontier = {mask: ()}
    for _ in range(limit):
        children = {}
        for remaining, boxes in frontier.items():
            y = next(i for i, bits in enumerate(remaining) if bits)
            left = (remaining[y] & -remaining[y]).bit_length() - 1
            for x in range(left, max(-1, left - 8), -1):
                keep = ~(255 << x)
                rest = remaining[:y] + tuple(bits & keep for bits in remaining[y:y + 16]) + remaining[y + 16:]
                path = boxes + ((x, y),)
                if not any(rest):
                    return path
                children.setdefault(rest, path)
        order = sorted(children, key=lambda key: sum(bits.bit_count() for bits in key))
        frontier = {key: children[key] for key in order[:96]}
    raise ValueError("no lossless 8x16 cover found within the object limit")


def _balanced(mask, choices, limit, cost):
    """Slide transparent margins without moving the ink they enclose."""
    best = None
    seen = set()
    for boxes in choices:
        if len(boxes) > limit:
            continue
        remaining = list(mask)
        slots = []
        for x, y in boxes:
            strip = 255 << x if x >= 0 else 255 >> -x
            ink = [i for i in range(max(0, y), min(y + 16, len(mask))) if remaining[i] & strip]
            if not ink:
                continue
            for i in ink:
                remaining[i] &= ~strip
            slots.append((x, ink[-1] - 15, ink[0]))
        # Each strip may slide vertically until it touches an inked row.
        # Charge each *additional* object geometrically. The difference
        # between two consecutive starts is just the entering/leaving row.
        shape = tuple(sorted((lo, hi) for _, lo, hi in slots))
        if shape in seen:
            continue
        seen.add(shape)
        load = [1] * (len(mask) + 31)
        order = sorted(range(len(slots)), key=lambda j: slots[j][2] - slots[j][1])
        starts = [None] * len(slots)
        for _ in range(3):
            changed = False
            for j in order:
                _, lo, hi = slots[j]
                old = starts[j]
                if old is not None:
                    for i in range(old+15, old+31):
                        load[i] //= 8
                delta = lowest = 0
                start = lo
                for k in range(lo, hi):
                    delta += load[k+31] - load[k+15]
                    if delta <= lowest:
                        lowest, start = delta, k+1
                for i in range(start+15, start+31):
                    load[i] *= 8
                changed |= start != old
                starts[j] = start
            if not changed:
                break
        for positions in (starts, [s[1] for s in slots], [s[2] for s in slots]):
            score = cost(tuple(positions))
            if best is None or score < best[0]:
                best = score, [(s[0], y) for s, y in zip(slots, positions)]
    return best[1] if best else None


def pack_8x16(pixels, *, limit=64, line_cost=None):
    """Return Game Gear objects with no resampling or dropped ink.

    Zero is transparent. Each object holds two consecutive 4bpp tiles.
    The bounded search can reject difficult drawings. The caller owns
    placement, scanline contention across actors, priority and VRAM.
    With line_cost, also try mirrored traversal and shift padding
    to reduce simultaneous objects. This can cost more pattern slots.
    The callback takes a tuple of signed object Y origins in input pixels
    and returns a sortable cost. Smaller costs win. It must be pure.
    """
    if type(limit) is not int or not 1 <= limit <= 64:
        raise ValueError("expected an object limit in 1..64")
    if line_cost is not None and not callable(line_cost):
        raise ValueError("expected a scanline cost function")
    rows = _rows(pixels, 4)

    def bits(row):
        return sum(1 << i for i, v in enumerate(row) if v)

    mask = tuple(map(bits, rows))
    columns = tuple(map(bits, zip(*rows)))
    choices = list(_bands(mask, 8, 16))
    choices.extend([(y, x) for x, y in boxes] for boxes in _bands(columns, 16, 8))

    def cost(boxes):
        load = [0] * (len(rows) + 31)
        for _, y in boxes:
            for line in range(y + 15, y + 31):
                load[line] += 1
        return max(load), len(boxes), sum(n * n for n in load)

    if line_cost is not None and any(mask):
        width, height = len(columns), len(rows)
        choices.extend([(width - x - 8, y) for x, y in b]
                       for b in _bands(tuple(map(bits, (r[::-1] for r in rows))), 8, 16))
        choices.extend([(y, height - x - 16) for x, y in b]
                       for b in _bands(tuple(map(bits, zip(*reversed(rows)))), 16, 8))

    boxes = min((b for b in choices if len(b) <= limit), key=cost, default=None)
    if boxes is None:
        try:
            boxes = _stagger(mask, limit)
        except ValueError:
            if line_cost is None:
                raise
            # The bounded frontier can exhaust its allowance from one
            # edge. Try the opposite traversal before refusing the cel.
            boxes = [(x, len(rows) - y - 16) for x, y in _stagger(mask[::-1], limit)]
    if line_cost is not None and boxes:
        choices.append(boxes)
        boxes = min((b for b in choices if len(b) <= limit),
                    key=lambda b: line_cost(tuple(y for x, y in b)))
        candidate = _balanced(mask, choices, limit, line_cost)
        if candidate and line_cost(tuple(y for x, y in candidate)) < line_cost(tuple(y for x, y in boxes)):
            boxes = candidate
    # Covers may intersect. Give each pixel to just one object so overlap
    # never creates an artificial sprite collision.
    remaining = [bytearray(row) for row in rows]
    result = []
    for x, y in boxes:
        block = [bytearray(8) for _ in range(16)]
        for j in range(max(0, y), min(y + 16, len(rows))):
            for i in range(max(0, x), min(x + 8, len(rows[0]))):
                block[j - y][i - x] = remaining[j][i]
                remaining[j][i] = 0
        if any(map(any, block)):
            view = memoryview(b"".join(block)).cast("B", shape=(16, 8))
            result.append(Object(x, y, pack_tiles(view, layout="gamegear")))
    return result


def reduce_registered(pixels, *, pivot, scale):
    """Sample the whole pose at one rational scale around a fixed pivot.

    Return (x, y, pixels) in destination coordinates, with transparent
    cells below a quarter coverage. Vote by covered area among the
    original indices. No interpolation or per-axis bounding-box fit.
    """
    num, den = scale
    if type(num) is not int or type(den) is not int or not 1 <= num <= den <= 256:
        raise ValueError("expected a reduction fraction 1 <= numerator <= denominator <= 256")
    cx, cy = pivot
    if type(cx) is not int or type(cy) is not int:
        raise ValueError("expected integer pivot coordinates")
    rows = _rows(pixels, 4)

    def spans(size, origin):
        # Integer intersections in units of 1/den output pixels.
        start = (-origin * num) // den
        end = ((size - origin) * num - 1) // den + 1
        groups = [[] for _ in range(end - start)]
        for i in range(size):
            pos = (i - origin) * num
            cell, offset = divmod(pos, den)
            take = min(num, den - offset)
            groups[cell - start].append((i, take))
            if take < num:
                groups[cell + 1 - start].append((i, num - take))
        return start, groups

    left, cols = spans(len(rows[0]), cx)
    top, bands = spans(len(rows), cy)
    width, height = len(cols), len(bands)
    data = bytearray(width * height)
    for j, band in enumerate(bands):
        for i, col in enumerate(cols):
            votes = [0] * 16
            for y, h in band:
                for x, w in col:
                    votes[rows[y][x]] += h * w
            votes[0] = 0
            if 4 * sum(votes) >= den * den:
                data[j * width + i] = votes.index(max(votes))
    return left, top, memoryview(data).cast("B", shape=(height, width))
