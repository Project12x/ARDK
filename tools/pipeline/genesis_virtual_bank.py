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


def emit_bank(frames, name):
    if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,47}", name):
        raise ValueError("Invalid C symbol")
    tiles, ids, size = pack_bank(frames)
    prefix = name.upper()
    lines = ["#pragma once", '#include "astral-md/inc/md_virtual_bank.h"',
             f"enum {{ {prefix}_TILES = {size}, {prefix}_FRAMES = {len(ids)//size}, {prefix}_UNIQUE = {len(tiles)//32} }};",
             f"static const u32 {name}_tiles[] __attribute__((aligned(32))) = {{"]
    for i in range(0, len(tiles), 32):
        lines.append("    " + ", ".join(f"0x{w:08x}" for w in struct.unpack_from(">8I", tiles, i)) + ",")
    lines.extend(["};", f"static const u16 {name}_ids[] = {{"])
    for i in range(0, len(ids), 16):
        lines.append("    " + ", ".join(map(str, ids[i:i+16])) + ",")
    lines.extend(["};", f"static const MdVirtualBank {name} = {{ {name}_tiles, {name}_ids, {prefix}_TILES, {prefix}_FRAMES }};", ""])
    return "\n".join(lines)
