"""Dictionary compression of equal-footprint native 4bpp sprite poses."""
import re
import struct


def pack_bank(frames):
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
    return b"".join(dictionary), tuple(ids), size//32


def canonical_frames(frames):
    """Return unique frames in first-appearance order and the logical map."""
    unique, canon, seen = [], [], {}
    for frame in frames:
        canon.append(seen.setdefault(frame, len(unique)))
        if canon[-1] == len(unique):
            unique.append(frame)
    return tuple(unique), tuple(canon)


def transition_cost(ids, size, a, b):
    """Changed tiles and DMA runs to turn pose a into pose b on a page.

    Mirrors md_virtual_plan: a run extends over changed tiles whose
    dictionary indices are consecutive."""
    old, new = ids[a*size:(a+1)*size], ids[b*size:(b+1)*size]
    changed = runs = 0
    i = 0
    while i < size:
        if new[i] == old[i]:
            i += 1
            continue
        runs += 1
        changed += 1
        while i+1 < size and new[i+1] != old[i+1] and new[i+1] == new[i]+1:
            i += 1
            changed += 1
        i += 1
    return changed, runs


def emit_bank(frames, name, *, canonical=False, holds=None, successors=None, raw=False):
    """Emit the C header. Optional keywords add metadata without changing
    the default output: canonical dedupes equal frames behind a logical map,
    holds gives update ticks per logical pose (1..255) and successors the
    next logical pose, both for md_anim_sched.h lookahead. raw stores each
    (canonical) pose contiguously instead of the tile dictionary, so any
    transition uploads as one span: more ROM, one DMA command per load."""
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
    tiles, ids, size = pack_bank(frames)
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
