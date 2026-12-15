"""Precompute direction and action offsets for existing whole-cel art."""


def export_layers(name, directions, rows, stride):
    """Compile (bank, mirror) headings and action rows indexed by gait phase."""
    if not (isinstance(name, str) and name.isascii() and name.isidentifier()
            and name[0].isalpha()):
        raise ValueError("Expected an ASCII C identifier")
    if type(stride) is not int or not 1 <= stride <= 256:
        raise ValueError("Bank stride must be 1..256")
    if not 1 <= len(directions) <= 256 or not 1 <= len(rows) <= 256:
        raise ValueError("Expected 1..256 directions and actions")
    bases, mirrors = [], []
    for bank, flip in directions:
        if type(bank) is not int or bank < 0 or (bank + 1) * stride > 65536:
            raise ValueError("Bank outside the 16-bit pose range")
        if type(flip) is not bool:
            raise ValueError("Expected boolean mirror")
        bases.append(bank * stride)
        mirrors.append(int(flip))
    offsets, cells, seen = [], [], {}
    phases = len(rows[0])
    if not 1 <= phases <= 256:
        raise ValueError("Expected 1..256 phases")
    for row in rows:
        if len(row) != phases or any(type(c) is not int or not 0 <= c < stride for c in row):
            raise ValueError("Every action needs one valid local cel per phase")
        key = tuple(row)
        if key not in seen:
            seen[key] = len(cells)
            cells.extend(row)
        offsets.append(seen[key])
    guard = f"MD_LAYERS_{name}_INCLUDED"
    lines = [f"#ifndef {guard}", f"#define {guard}", '#include "md_anim_layers.h"']
    for typename, field, data in (("short", "bases", bases), ("char", "mirrors", mirrors),
                                  ("short", "offsets", offsets), ("char", "cels", cells)):
        lines.append(f"static const unsigned {typename} {name}_{field}[] = {{")
        for i in range(0, len(data), 16):
            lines.append("    " + ", ".join(map(str, data[i:i+16])) + ",")
        lines.append("};")
    lines.append(f"static const MdAnimLayers {name} = {{")
    lines.append(f"    {name}_bases, {name}_mirrors, {name}_offsets, {name}_cels,")
    lines.append(f"    {len(bases)}, {len(rows)}, {phases}")
    return "\n".join(lines + ["};", "#endif", ""])
