"""Dictionary compression of equal-footprint native 4bpp sprite poses."""
import re
import struct


def pack_bank(frames, *, run_route=None, burst=65535):
    """Optionally reorder unique tiles for fewer two-page dictionary runs.

    run_route lists requested frame indices in playback order, including any
    repeats or loop returns. burst limits each run in tiles. No extra data
    enters the bank, and first-use order wins unless this route improves.
    """
    frames = tuple(frames)
    if not 1 <= len(frames) <= 65535 or not all(isinstance(f, bytes) for f in frames):
        raise ValueError("Expected native byte frames")
    size = len(frames[0])
    if not 32 <= size <= 1024*32 or size % 32 or any(len(f) != size for f in frames):
        raise ValueError("Expected equal, whole-tile frames fitting two VRAM pages")
    dictionary = {}
    ids = []
    for frame in frames:
        for i in range(0, size, 32):
            tile = frame[i:i+32]
            ids.append(dictionary.setdefault(tile, len(dictionary)))
            if len(dictionary) > 65535:
                raise ValueError("Tile dictionary exceeds native indices")
    bank = b"".join(dictionary), tuple(ids), size//32
    if run_route is not None:
        route = _requests(run_route, len(frames), burst)
        if route and burst > 1:
            return _pack_runs(*bank, route, burst)
    return bank


def canonical_frames(frames):
    """Return unique frames in first-appearance order and the logical map."""
    unique, canon, seen = [], [], {}
    for frame in frames:
        canon.append(seen.setdefault(frame, len(unique)))
        if canon[-1] == len(unique):
            unique.append(frame)
    return tuple(unique), tuple(canon)


def _requests(route, frames, burst):
    if type(burst) is not int or not 1 <= burst <= 65535:
        raise ValueError("Expected a burst of 1..65535 tiles")
    try:
        route = tuple(route)
    except TypeError as exc:
        raise ValueError("Expected a sequence of frame indices") from exc
    if any(type(i) is not int or not 0 <= i < frames for i in route):
        raise ValueError("Route contains an invalid frame index")
    return route


def _changes(ids, size, old, new):
    """Unchanged destinations split runs, even when sources are adjacent."""
    start = new * size
    baseline = None if old is None else old * size
    for i in range(size):
        tile = ids[start + i]
        yield None if baseline is not None and tile == ids[baseline + i] else tile


def _swaps(route):
    # md_virtual_init preloads frame 0. A held pose never swaps the pages.
    visible, other = 0, None
    for target in route:
        if target != visible:
            yield other, target
            visible, other = target, visible


def _cost(ids, size, swaps, burst):
    changed = runs = 0
    for old, new in swaps:
        length = 0
        prev = None
        for tile in _changes(ids, size, old, new):
            if tile is not None:
                if prev is None or tile != prev + 1 or length == burst:
                    runs += 1
                    length = 0
                changed += 1
                length += 1
            prev = tile
    return changed, runs


def transition_cost(ids, size, a, b):
    """Changed tiles and unbounded runs from a to b on one known page."""
    return _cost(ids, size, [(a, b)], size)


def route_cost(ids, size, route, *, burst=65535):
    """Return changed tiles and dictionary runs for a sequence of frame IDs.

    Uses pack_bank's ids and tile count per frame. Starts with frame zero
    visible and an unknown other page. Each request drains and publishes
    before the next. Excludes preload, refusals and physical DMA splits.
    """
    if type(size) is not int or not 1 <= size <= 1024 or not ids or len(ids) % size:
        raise ValueError("Expected whole frames of native tile indices")
    if len(ids)//size > 65535 or any(type(i) is not int or not 0 <= i < 65535 for i in ids):
        raise ValueError("Expected a native dictionary index table")
    route = _requests(route, len(ids)//size, burst)
    return _cost(ids, size, _swaps(route), burst)


def _pack_runs(tiles, ids, size, route, burst):
    # Rank dictionary neighbours by how often joining them could save a run.
    weights = {}
    for old, new in _swaps(route):
        prev = None
        for tile in _changes(ids, size, old, new):
            if prev is not None and tile is not None and tile != prev:
                edge = prev, tile
                weights[edge] = weights.get(edge, 0) + 1
            prev = tile

    # Join only free endpoints of distinct chains. Original IDs break ties.
    heads = {i: i for i in range(len(tiles)//32)}
    tails = heads.copy()
    links = {}
    for left, right in sorted(weights, key=lambda e: (-weights[e], e)):
        if left in tails and right in heads and tails[left] != right:
            start, end = tails.pop(left), heads.pop(right)
            heads[start], tails[end] = end, start
            links[left] = right
    remap = {}
    for node in heads:
        while node is not None:
            remap[node] = len(remap)
            node = links.get(node)
    candidate = tuple(remap[i] for i in ids)
    # A burst cap can erase predicted savings. Preserve even the bytes on ties.
    _, before = _cost(ids, size, _swaps(route), burst)
    _, after = _cost(candidate, size, _swaps(route), burst)
    if after >= before:
        return tiles, ids, size
    return b"".join(tiles[i*32:(i+1)*32] for i in remap), candidate, size


def emit_bank(frames, name, *, canonical=False, holds=None, successors=None, raw=False,
              run_route=None, burst=65535):
    """Emit the C header. Optional keywords add metadata without changing
    the default output: canonical dedupes equal frames behind a logical map,
    holds gives update ticks per logical pose (1..255) and successors the
    next logical pose, both for md_anim_sched.h lookahead. raw stores each
    (canonical) pose contiguously instead of the tile dictionary, so any
    transition uploads as one span: more ROM, one DMA command per load.
    run_route uses logical indices before canonicalization and does not
    infer a route from holds or successors. Raw mode ignores reordering."""
    if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,47}", name):
        raise ValueError("Invalid C symbol")
    frames = tuple(frames)
    logical = len(frames)
    canon = None
    if canonical:
        frames, canon = canonical_frames(frames)
    if holds is not None:
        holds = tuple(holds)
        if len(holds) != logical or any(not isinstance(h, int) or not 1 <= h <= 255 for h in holds):
            raise ValueError("Expected one hold of 1..255 ticks per logical frame")
    if successors is not None:
        successors = tuple(successors)
        if len(successors) != logical or any(not isinstance(n, int) or not 0 <= n < logical for n in successors):
            raise ValueError("Expected one successor index per logical frame")
    if run_route is not None and (canonical or raw):
        run_route = _requests(run_route, logical, burst)
        if raw:
            run_route = None
        else:
            run_route = tuple(canon[i] for i in run_route)
    tiles, ids, size = pack_bank(frames, run_route=run_route, burst=burst)
    prefix = name.upper()
    lines = ["#pragma once", '#include "astral-md/inc/md_virtual_bank.h"',
             f"enum {{ {prefix}_TILES = {size}, {prefix}_FRAMES = {len(ids)//size}, {prefix}_UNIQUE = {len(tiles)//32} }};"]
    words = b"".join(frames) if raw else tiles
    lines.append(f"static const u32 {name}_{'raw' if raw else 'tiles'}[] __attribute__((aligned(32))) = {{")
    for i in range(0, len(words), 32):
        lines.append("    " + ", ".join(f"0x{w:08x}" for w in struct.unpack_from(">8I", words, i)) + ",")
    lines.extend(["};", f"static const u16 {name}_ids[] = {{"])
    for i in range(0, len(ids), 16):
        lines.append("    " + ", ".join(map(str, ids[i:i+16])) + ",")
    if raw:
        lines.extend(["};", f"static const MdVirtualBank {name} = {{ 0, {name}_ids, {prefix}_TILES, {prefix}_FRAMES, {name}_raw }};"])
    else:
        lines.extend(["};", f"static const MdVirtualBank {name} = {{ {name}_tiles, {name}_ids, {prefix}_TILES, {prefix}_FRAMES }};"])
    if canonical or holds is not None or successors is not None or raw:
        lines.append(f"enum {{ {prefix}_LOGICAL = {logical} }};")
        def table(ctype, suffix, values):
            lines.append(f"static const {ctype} {name}_{suffix}[] = {{")
            for i in range(0, len(values), 16):
                lines.append("    " + ", ".join(map(str, values[i:i+16])) + ",")
            lines.append("};")
        if canonical:
            table("u16", "canon", canon)
        if holds is not None:
            table("u8", "hold", holds)
        if successors is not None:
            table("u16", "next", successors)
        # Transfer report along the animated sequence, for opt-in decisions.
        order = successors or tuple((i+1) % logical for i in range(logical))
        key = canon or tuple(range(logical))
        changed = runs = full = 0
        for a, b in enumerate(order):
            if key[a] == key[b]:
                continue
            c, r = transition_cost(ids, size, key[a], key[b])
            changed += c
            runs += r
            full += size
        if raw:
            spans = 0
            for a, b in enumerate(order):
                if key[a] != key[b]:
                    ra, rb = ids[key[a]*size:(key[a]+1)*size], ids[key[b]*size:(key[b]+1)*size]
                    diff = [i for i in range(size) if ra[i] != rb[i]]
                    spans += diff[-1] - diff[0] + 1
            lines.append(f"/* Raw spans: {spans} tiles in one run per change; ROM {len(words)} bytes vs dictionary {len(tiles)}. */")
        lines.append(f"/* Sequence transfer: {changed} tiles in {runs} runs, full pages {full} tiles. */")
    lines.append("")
    return "\n".join(lines)
