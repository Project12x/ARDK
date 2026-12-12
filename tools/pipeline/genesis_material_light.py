"""Compile a moving emitter on an indexed relief to local VDP pattern runs."""
from dataclasses import replace
from math import sqrt
from .genesis_export import _extract_tile_4bpp


def isolate_receiver(clip, source, bounds):
    """Give each stationary receiver cell a private, column-major slot."""
    x, y, w, h = bounds
    pitch = clip.width_tiles
    if not (0 <= x < x+w <= pitch and 0 <= y < y+h <= clip.height_tiles
            and len(source) == pitch*clip.height_tiles*64):
        raise ValueError("Receiver outside source")
    cells = [r*pitch+c for c in range(x,x+w) for r in range(y,y+h)]
    region = set(cells)
    if any(i in region for start,n in clip.spans for i in range(start,start+n)):
        raise ValueError("Moving patterns cannot share resident light slots")
    used = {v & 2047 for i,v in enumerate(clip.initial) if i not in region}
    used.update(v & 2047 for patch in clip.patches for v in patch)
    fixed = len(clip.resident)//32
    keep = [i for i in range(fixed) if i in used]
    offset = len(keep)
    slots = {v:i for i,v in enumerate(keep)}
    def remap(v):
        i = v & 2047
        return (v & ~2047) | (slots[i] if i < fixed else offset+len(cells)+i-fixed)
    if offset+len(cells)+2*clip.page_tiles > 2048:
        raise ValueError("Receiver exceeds VDP address space")
    initial = [remap(v) if i not in region else 0 for i,v in enumerate(clip.initial)]
    patterns = bytearray(b"".join(clip.resident[i*32:i*32+32] for i in keep))
    for i,k in enumerate(cells):
        initial[k] = offset+i
        patterns.extend(_extract_tile_4bpp(source,pitch*8,k%pitch,k//pitch))
    return replace(clip, initial=tuple(initial), resident=bytes(patterns),
                   patches=tuple(tuple(map(remap,p)) for p in clip.patches)), offset


def relief_sweep(pixels, w, h, ramps, casters, radius, altitude, light_y, stride):
    """Yield (light x, first tile, 4bpp bytes, shadow pixels) per adjacent step.

    Casters are opaque raised rectangles (x,y,width,height,z). Ramp order
    describes relief and reflectance. Glints may share a terminal color.
    """
    if (w%8 or h%8 or not 8 <= w <= 512 or not 8 <= h <= 256 or len(pixels)!=w*h
            or not 4 <= radius <= w or not 1 <= altitude <= 256
            or not 0 <= light_y < h or stride not in (1,2,4,8)):
        raise ValueError("Invalid light volume")
    relief, lookup = _surface(pixels,w,h,ramps,casters,altitude)
    def falloff(dx,dy):
        return 1 - (dx/radius)**2 - (dy/h)**2
    for lx in range(-radius,w+radius+stride,stride):
        # A step includes both neighbours' trailing edges so reversal is safe.
        left = max(0,min(w-8,(lx-radius-stride)//8*8))
        right = min(w,max(8,(lx+radius+stride+7)//8*8))
        image, shadows = _shade(pixels,w,h,lookup,relief,casters,lx,light_y,altitude,left,right,falloff)
        yield lx,left//8*(h//8),b"".join(_extract_tile_4bpp(image,w,x,y)
                 for x in range(left//8,right//8) for y in range(h//8)),shadows



def _surface(pixels,w,h,ramps,casters,altitude):
    if (not 1 <= w <= 512 or not 1 <= h <= 256 or len(pixels)!=w*h
            or not 1 <= altitude <= 256 or len(casters)>16 or max(pixels)>15 or min(pixels)<0):
        raise ValueError("Expected 4bpp material surface and at most sixteen casters")
    if any(not (0 <= x < x+cw <= w and 0 <= y < y+ch <= h and 0 < z < altitude)
           for x,y,cw,ch,z in casters):
        raise ValueError("Caster must lie between receiver and light")
    lookup = {}
    for ramp, gloss in ramps:
        if not 2 <= len(ramp) <= 16 or not 0 <= gloss <= 4 or any(not 1 <= n <= 15 for n in ramp):
            raise ValueError("Invalid material response")
        for i,c in enumerate(ramp):
            lookup.setdefault(c,(ramp,i,gloss))
    relief = [lookup[c][1] if c in lookup else 0 for c in pixels]
    return relief,lookup


def _shade(pixels,w,h,lookup,relief,casters,lx,light_y,altitude,left,right,falloff):
    image = bytearray(pixels)
    shadows = 0
    projected = [(lx+(x-lx)*altitude/(altitude-z), light_y+(y-light_y)*altitude/(altitude-z),
                  lx+(x+cw-lx)*altitude/(altitude-z), light_y+(y+ch-light_y)*altitude/(altitude-z))
                 for x,y,cw,ch,z in casters]
    for y in range(h):
        for x in range(left,right):
            i = y*w+x
            if pixels[i] not in lookup:
                continue
            ramp,level,gloss = lookup[pixels[i]]
            dx,dy = lx-x,light_y-y
            focus = falloff(dx, dy)
            if focus <= 0:
                continue
            if any(a <= x < b and t <= y < u for a,t,b,u in projected):
                image[i] = ramp[max(0,level-round(focus*4))]
                shadows += image[i] != pixels[i]
                continue
            nx = relief[i-1 if x else i]-relief[i+1 if x<w-1 else i]
            ny = relief[i-w if y else i]-relief[i+w if y<h-1 else i]
            dot = (nx*dx+ny*dy+3*altitude)/sqrt((nx*nx+ny*ny+9)*(dx*dx+dy*dy+altitude*altitude))
            spec = max(0,1-abs(dx+nx*2)/6)**2
            gain = round(focus*(3*dot+gloss*spec+0.5))
            image[i] = ramp[max(0,min(len(ramp)-1,level+gain))]
    return bytes(image),shadows


def rotating_beacon(pixels,w,h,ramps,casters,radius,altitude,steps):
    """Clockwise from east. Sweep a widening beam with an orbiting reflector."""
    from math import cos, sin, tau
    if not 4 <= steps <= 128 or not 1 <= radius <= max(w,h):
        raise ValueError("Invalid beacon step count or radius")
    relief,lookup = _surface(pixels,w,h,ramps,casters,altitude)
    reach = max(w,h)/2
    orbit = min(w,h)*0.23
    for step in range(steps):
        u,v = cos(tau*step/steps),sin(tau*step/steps)
        def falloff(dx,dy):
            along = orbit-dx*u-dy*v
            if along < -1:
                return 0
            width = 2 + radius*max(0,along)/reach
            return 1-((dy*u-dx*v)/width)**2
        yield _shade(pixels,w,h,lookup,relief,casters,(w-1)/2+orbit*u,
                     (h-1)/2+orbit*v,altitude,0,w,falloff)


def searchlight(pixels,w,h,ramps,casters,radius,altitude,centers):
    """Searchlight footprints on the receiver below a moving lens."""
    if not 2 <= radius <= w or not 1 <= len(centers) <= 128:
        raise ValueError("Invalid searchlight")
    relief,lookup = _surface(pixels,w,h,ramps,casters,altitude)
    def falloff(dx,dy):
        return 1-(dx/(radius*(1-dy/(2*h))))**2-(dy/h)**2
    for lx in centers:
        if not 0 <= lx < w:
            raise ValueError("Light outside receiver")
        yield _shade(pixels,w,h,lookup,relief,casters,lx,0,altitude,0,w,falloff)
