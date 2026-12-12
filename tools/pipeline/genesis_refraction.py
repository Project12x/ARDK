"""Indexed displacement fields for a tile plane. No console or palette ownership."""

from math import hypot, cos, sin, pi
from .genesis_export import _extract_tile_4bpp


def radial_fields(width, height, pull, push, amplitude, rim):
    """Emit inverse pixel indices and optional edge ink for a converging lens and pulse.

    Zero ink preserves the sampled index. A caller can supply other fields to
    refract_tiles, including hand drawn lenses. The last field restores identity.
    """
    if (not 16 <= width <= 256 or not 16 <= height <= 256 or
            not 2 <= pull <= 64 or not 2 <= push <= 64 or
            not 1 <= amplitude <= min(width, height)//3 or
            len(rim) != 3 or any(not 1 <= i <= 15 for i in rim)):
        raise ValueError("Invalid refraction field size, timing, amplitude or rim")
    cx, cy = width/2, height/2
    limit = min(cx, cy)
    for step in range(pull + push):
        inward = step < pull
        t = (step + 1)/pull if inward else (step - pull + 1)/push
        radius = limit*(0.68*(1-t) + .055) if inward else (limit+7)*t
        field = []
        for y in range(height):
            for x in range(width):
                dx, dy = x+.5-cx, y+.5-cy
                d = hypot(dx, dy)
                delta = d-radius
                ink, sample = 0, y*width+x
                if inward and d < limit*.75:
                    # Sample farther out while twisting toward the vanishing point.
                    gain = (1-d/(limit*.75))*t
                    scale = 1 + amplitude*gain/12
                    angle = gain*1.7
                    u = (dx*cos(angle)-dy*sin(angle))*scale
                    v = (dy*cos(angle)+dx*sin(angle))*scale
                    if d < 2+4*t:
                        ink = rim[2]
                    elif abs(delta) < 1.25 and step:
                        ink = rim[1 if (x+y)%3 else 2]
                elif not inward and abs(delta) < 6 and step+1 < pull+push:
                    wave = amplitude*sin(delta*pi/6)*(1-t*.6)
                    u, v = dx*(1+wave/d), dy*(1+wave/d)
                    if abs(delta) < 1.0:
                        ink = rim[2]
                    elif -3 < delta < -1 and ((x+y) & 1 or t < .55):
                        ink = rim[1]
                    elif -4 < delta < -3:
                        ink = rim[0]
                else:
                    field.append((sample, ink))
                    continue
                sx = min(width-1, max(0, int(cx+u)))
                sy = min(height-1, max(0, int(cy+v)))
                field.append((sy*width+sx, ink))
        yield field


def refract_tiles(pixels, width, height, field):
    """Return a tile-source lookup and packed 4bpp exceptions.

    Whole-cell shifts stay references into the original map. A negative
    element is the one's complement of a slot in this field's dirty bank.
    """
    if (not 8 <= width <= 512 or not 8 <= height <= 512 or width % 8 or height % 8
            or len(pixels) != width*height or len(field) != len(pixels)
            or not isinstance(pixels, bytes) or max(pixels) > 15):
        raise ValueError("Expected equal tile-aligned indexed buffers")
    output = bytearray()
    for source, ink in field:
        if not 0 <= source < len(pixels) or not 0 <= ink <= 15:
            raise ValueError("Bad displacement or palette index")
        output.append(ink or pixels[source])
    cols = width//8
    source_tiles = [_extract_tile_4bpp(pixels, width, i % cols, i//cols)
                    for i in range(len(pixels)//64)]
    resident = {tile: i for i, tile in enumerate(source_tiles)}
    lookup, bank = [], {}
    for i, original in enumerate(source_tiles):
        cell = _extract_tile_4bpp(output, width, i % cols, i//cols)
        if cell == original:
            lookup.append(i)
        elif cell in resident:
            lookup.append(resident[cell])
        else:
            lookup.append(~bank.setdefault(cell, len(bank)))
    return tuple(lookup), b"".join(bank)
