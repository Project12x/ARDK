"""Emit fixed H40 sprite geometry for independently translated anchors."""
import re


def _identifier(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", value)


def _integer(value, low, high, field):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{field} must be an integer in {low}..{high}")


def _sgdk_group(i, group, args):
    # Inclusive anchor limits for the entire translated rectangle union.
    left = -min(p[0] for p in group)
    top = -min(p[1] for p in group)
    right = 320 - max(p[0] + 8 * p[2] for p in group)
    bottom = 224 - max(p[1] + 8 * p[3] for p in group)
    clipped = [f"    n = md_rig_put(sat, n, {piece});" for piece in args]
    if left > right or top > bottom or left > 32767 or top > 32767:
        return clipped
    # SGDK always targets its global cache. Preserve caller-owned buffers.
    checks = ["sat == vdpSpriteCache"]
    for axis, low, high in (("x", left, right), ("y", top, bottom)):
        checks.append(f"anchors[{i}].{axis} >= {low}")
        if high < 32767:
            checks.append(f"anchors[{i}].{axis} <= {high}")
    lines = ["    if (" + " && ".join(checks) + ") {"]
    for j, piece in enumerate(args):
        lines.append(f"        VDP_setSpriteFull(n + {j}, {piece}, n + {j + 1});")
    lines.extend([f"        n += {len(args)};", "    } else {"])
    lines.extend("    " + line for line in clipped)
    lines.append("    }")
    return lines


def export_rig(name, groups, *, sgdk=False):
    """Return a C header. Each anchor owns an ordered list of
    (dx_px, dy_px, width_tiles, height_tiles, tile_base, offset_tiles, palette, priority).
    Base is an integer or a C identifier naming a compile-time tile index.
    The caller admits the whole group and terminates the final SAT link.
    sgdk=True uses VDP_setSpriteFull for fully visible groups in vdpSpriteCache.
    """
    if type(sgdk) is not bool:
        raise ValueError("sgdk must be boolean")
    if not _identifier(name):
        raise ValueError("expected a C identifier for the rig")
    if type(groups) is not list or not 1 <= len(groups) <= 80:
        raise ValueError("expected 1..80 anchor groups")
    prefix = name.upper()
    calls = []
    pieces = 0
    limits = {}
    entries = columns = 0
    for i, group in enumerate(groups):
        if type(group) is not list or not 1 <= len(group) <= 80 - pieces:
            raise ValueError("each anchor needs pieces, at most 80 pieces per rig")
        pieces += len(group)
        args = []
        counts = {}
        widths = {}
        for piece in group:
            if type(piece) is not tuple or len(piece) != 8:
                raise ValueError("expected an eight-field piece tuple")
            x, y, w, h, base, offset, palette, priority = piece
            _integer(x, -32768, 32767, "x")
            _integer(y, -32768, 32767, "y")
            _integer(w, 1, 4, "width")
            _integer(h, 1, 4, "height")
            _integer(palette, 0, 3, "palette")
            if type(priority) is not bool:
                raise ValueError("priority must be boolean")
            _integer(offset, 0, 2048 - w * h, "tile offset")
            last_base = 2048 - w * h - offset
            if _identifier(base):
                limits[base] = min(limits.get(base, last_base), last_base)
            else:
                _integer(base, 0, last_base, "tile base")
            # Half-open pixel spans, including transparent and clipped columns.
            for line in range(y, y + 8 * h):
                counts[line] = counts.get(line, 0) + 1
                widths[line] = widths.get(line, 0) + w
            size = ((w - 1) << 2) | (h - 1)
            flags = (palette << 13) | (priority << 15)
            args.append(f"anchors[{i}].x {x:+d}, anchors[{i}].y {y:+d}, "
                        f"{size}, 0x{flags:04X}u | (({base}) + {offset})")
        if sgdk:
            calls.extend(_sgdk_group(i, group, args))
        else:
            calls.extend(f"    n = md_rig_put(sat, n, {piece});" for piece in args)
        # Independent translations can align different local peaks.
        entries += max(counts.values())
        columns += max(widths.values())

    lines = ["#pragma once", '#include "md_articulated.h"',
             f"#define {prefix}_PIECES {pieces}",
             f"#define {prefix}_ENTRIES {entries}",
             f"#define {prefix}_COLUMNS {columns}"]
    for base, limit in limits.items():
        lines.append(f'_Static_assert((unsigned long)({base}) <= {limit}UL, "{base} tile range");')
    lines.extend([f"static inline u16 {name}_emit(VDPSprite *sat, u16 n, const MdRigAnchor *anchors)",
                  "{", *calls, "    return n;", "}", ""])
    return "\n".join(lines)
