"""Per-cel band occupancy for Astral MD sprite admission (Sprint 2.7).

A cel's rectangles all start at y0 + 8k relative to its pivot, so they
share one vertical alignment. For a cel placed with its first rectangle
row at screen line `top`, the 8-line band charges of md_sat_budget.h
(sat_build_band_budget: each sprite adds 512 + width_tiles to every band
it touches) are then a function of top >> 3 and of whether top is a
multiple of 8:

    T[j]  charge of the rectangles covering cel row j (rows of 8 lines)
    E[j]  charge of the rectangles whose last row is j - 1

    aligned:     band (top >> 3) + j gets T[j]            for j in 0..R-1
    misaligned:  band (top >> 3) + j gets T[j] + E[j]     for j in 0..R

so one record serves all eight alignments; no table per alignment. The
record is exact only while no rectangle is clipped vertically (every row
lies in lines 0..223; the band build clamps or skips clipped sprites) and
while every rectangle is emitted (a renderer that culls rectangles off
screen horizontally must fall back to per-rectangle charging). Facing does
not change it: a flip mirrors x only. The record says nothing about the
exact per-line limits that sat_admit_effect's last level checks.
"""

SPRITE_UNIT = 512
VISIBLE_LINES = 224
BANDS = VISIBLE_LINES // 8


def charge(w):
    return SPRITE_UNIT + w


def cel_record(rects):
    """rects: (x, y, w, h, tile) relative to the pivot. Returns (oy, T, E)."""
    oy = min(r[1] for r in rects)
    if any((r[1] - oy) % 8 for r in rects):
        raise ValueError("cel rectangles do not share one vertical alignment")
    rows = max((r[1] - oy) // 8 + r[3] for r in rects)
    T = [0] * rows
    E = [0] * (rows + 1)
    for _, y, w, h, _ in rects:
        first = (y - oy) // 8
        for j in range(first, first + h):
            T[j] += charge(w)
        E[first + h] += charge(w)
    return oy, T, E[1:]  # E[0] is always zero


def record_valid(record, top):
    """True when every row of the cel at screen line `top` is visible."""
    _, T, _ = record
    return top >= 0 and top + 8 * len(T) <= VISIBLE_LINES


def apply_record(record, top):
    """Band charges of the cel with its first row at screen line `top`."""
    _, T, E = record
    base, out = top >> 3, {}
    if top & 7 == 0:
        for j, t in enumerate(T):
            if t:
                out[base + j] = t
    else:
        for j in range(len(T) + 1):
            c = (T[j] if j < len(T) else 0) + (E[j - 1] if j else 0)
            if c:
                out[base + j] = c
    return out


def per_rect(rects, top_of_cel, oy):
    """The band build's charges, rectangle by rectangle (sat_entry_bands)."""
    out = {}
    for _, y, w, h, _ in rects:
        top = top_of_cel + (y - oy)
        last = top + 8 * h - 1
        if last < 0 or top >= VISIBLE_LINES:
            continue
        f = 0 if top < 0 else top >> 3
        lb = BANDS - 1 if last >= VISIBLE_LINES else last >> 3
        for b in range(f, lb + 1):
            out[b] = out.get(b, 0) + charge(w)
    return out


def occupancy_table(cels):
    """Deduplicated records for a compiled character's cels.

    Returns (records, index, words): records in first-use order, index[i]
    the record of cel i, words the u16 stream: per record oy (as u16), R,
    then T[0..R-1], then E[1..R]."""
    records, seen, index, offsets, words = [], {}, [], [], []
    for cel in cels:
        oy, T, E = cel_record(cel.rects)
        key = (oy, tuple(T), tuple(E))
        if key not in seen:
            seen[key] = len(records)
            records.append(key)
            offsets.append(len(words))
            words += [oy & 0xFFFF, len(T)] + list(T) + list(E)
        index.append(seen[key])
    return records, index, words, offsets


def summary(cels):
    records, index, words, _ = occupancy_table(cels)
    return {"cels": len(index), "records": len(records), "rom_bytes": 2 * (len(words) + len(index)),
            "max_rows": max(len(r[1]) for r in records) if records else 0,
            "restrictions": "exact while the cel is vertically unclipped and every rectangle is emitted"}


def emit(name, cels):
    """C tables: {name}_occ (u16 stream) and {name}_cel_occ (word offset per cel)."""
    _, index, words, offsets = occupancy_table(cels)
    return [f"/* Band occupancy per cel (ARDK multipart/occupancy.py): oy, rows R, T[0..R-1], "
            f"E[1..R]. Exact only while the cel is vertically unclipped. */",
            f"static const u16 {name}_occ[] = {{" + ", ".join(f"0x{w:04x}" for w in words) + "};",
            f"static const u16 {name}_cel_occ[] = {{" + ", ".join(str(offsets[i]) for i in index) + "};"]
