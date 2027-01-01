"""Offline Jaguar indexed masks and phrase-aligned blitter tables."""


def column_bounds(data, pitch=128):
    """Big-endian (first, exclusive end) byte pairs, (pitch, 0) for empty."""
    if not 1 <= pitch <= 255 or not data or len(data) % pitch:
        raise ValueError("expected complete byte-indexed columns")
    out = bytearray()
    for i in range(0, len(data), pitch):
        col = data[i:i+pitch]
        out.extend((pitch - len(col.lstrip(b"\0")), len(col.rstrip(b"\0"))))
    return bytes(out)


def aperture(data, pitch, first, stop):
    """Envelope of every zero in a vertical band of a column-major mask.

    Return a half-open horizontal interval or None for a solid band.
    Include disconnected pinholes. The caller must establish which vertical
    band can be reached and whether a ray can bypass either jamb.
    """
    if not 0 <= first < stop <= pitch or not data or len(data) % pitch:
        raise ValueError("invalid mask or vertical band")
    cols = [x for x in range(len(data)//pitch)
            if 0 in data[x*pitch+first:x*pitch+stop]]
    return (cols[0], cols[-1]+1) if cols else None


def split_steps(records, headings, phases, rows):
    """Factor two axis-major 12-byte (start, step, patch) banks losslessly.

    Input order is axis, heading, fractional phase, row. Output is a pair of
    byte strings for direct phrase DMA. The first retains (start, patch) per
    record. The second stores one (du, dv) per heading and row. All fields
    are big-endian longwords and patch pointers remain caller-owned.
    """
    count = headings * phases * rows
    if min(headings, phases, rows) < 1 or len(records) != 24 * count:
        raise ValueError("invalid blitter bank size")
    starts = bytearray(count * 16)
    steps = bytearray(headings * rows * 8)
    for i in range(2 * count):
        axis, offset = divmod(i, count)
        heading, index = divmod(offset, phases * rows)
        phase, row = divmod(index, rows)
        j = (heading * rows + row) * 8 + axis * 4
        pos = 12 * i
        step = records[pos+4:pos+8]
        if phase and steps[j:j+4] != step:
            raise ValueError("phase-dependent increment")
        steps[j:j+4] = step
        starts[i*8:i*8+8] = records[pos:pos+4] + records[pos+8:pos+12]
    return bytes(starts), bytes(steps)
