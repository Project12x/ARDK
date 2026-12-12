"""Bake tile order and UV pair addresses, leaving material choice to the CPU."""
from struct import pack


def pack_fetches(views, backdrop, width, height, materials):
    if (not 1<=len(views)<=256 or not 1<=len(materials)<=16 or
            width%8 or height%8 or not 8<=width<=256 or not 8<=height<=256 or
            len(backdrop)!=width*height or min(backdrop)<0 or max(backdrop)>15):
        raise ValueError("Invalid texture target")
    size = len(materials[0])
    if not size or any(len(m)!=size or min(m)<0 or max(m)>15 for m in materials):
        raise ValueError("Expected equal-size indexed material pages")
    pairs, programs, maps = {}, [], []
    for view in views:
        if len(view)!=width*height or min(view)<-1 or max(view)>=size:
            raise ValueError("UV address outside material page")
        fetch, cells = bytearray(), []
        for top in range(0,height,8):
            for left in range(0,width,8):
                indices = [(top+y)*width+left+x for y in range(8) for x in range(8)]
                if all(view[i]<0 for i in indices):
                    cells.append(-1)
                    continue
                cells.append(len(fetch)//64)
                def key(i):
                    return view[i] if view[i]>=0 else size+backdrop[i]
                for i in indices[::2]:
                    code = pairs.setdefault((key(i),key(i+1)),len(pairs))
                    if code>=65535:
                        raise ValueError("Split UV dictionary into smaller view groups")
                    fetch.extend(pack(">H",code))
        if not fetch:
            raise ValueError("Empty mesh view")
        programs.append(bytes(fetch))
        maps.append(cells)
    pages = []
    for material in materials:
        ink = bytes(material)+bytes(range(16))
        pages.append(bytes(ink[x]*16+ink[y] for x,y in pairs))
    return programs,maps,pages


def cache_invariant_tiles(programs, maps, pages):
    """Place material-independent native tiles before the remaining UV keys."""
    from struct import iter_unpack
    if not pages or len(programs) != len(maps) or any(len(p)!=len(pages[0]) for p in pages):
        raise ValueError("Inconsistent mesh pages")
    stable = bytes(len(set(values)) == 1 for values in zip(*pages))
    output, remapped, counts = [], [], []
    for program, cells in zip(programs,maps):
        if not program or len(program)%64:
            raise ValueError("Incomplete tile")
        fixed, live = [], []
        for pos in range(0,len(program),64):
            tile = program[pos:pos+64]
            keys = [k for k, in iter_unpack(">H",tile)]
            if max(keys)>=len(stable):
                raise ValueError("Invalid fetch address")
            if all(stable[k] for k in keys):
                fixed.append((pos//64,bytes(pages[0][k] for k in keys)))
            else:
                live.append((pos//64,tile))
        ordered = fixed+live
        slots = {old:new for new,(old,_) in enumerate(ordered)}
        if any(k != -1 and k not in slots for k in cells):
            raise ValueError("Invalid mesh cell")
        remapped.append([slots.get(k,-1) for k in cells])
        output.append(b"".join(data for _,data in ordered))
        counts.append(len(fixed))
    return output, remapped, counts
