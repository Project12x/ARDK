"""Compile an ARDK AnimationFSM to an Astral MD tree. No C expression injection."""


def _number(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Expected integer in {low}..{high}, got {value!r}")
    return value


def export_tree(fsm, flags):
    """Return one C header. Local transitions win equal priority ties."""
    symbol = fsm.name
    if not (symbol.isascii() and symbol.isidentifier() and symbol[0].isalpha()):
        raise ValueError("Use a simple ASCII C identifier")
    used = 0
    for name, bit in flags.items():
        _number(bit, 1, 65535)
        if (not name.isidentifier() or name in ("true", "anim_complete") or
                used & bit or bit & (bit - 1)):
            raise ValueError(f"Invalid flag {name}")
        used |= bit
    ids = {name: i for i, name in enumerate(fsm.states)}
    _number(len(ids), 1, 256)
    if fsm.initial_state not in ids:
        raise ValueError("Unknown initial state")
    nodes, edges, cels = [], [], []
    for state in fsm.states.values():
        if state.on_enter or state.on_exit or state.on_frame or type(state.loop) is not bool:
            raise ValueError("Use frame event bits and a boolean loop")
        first, start = len(cels), len(edges)
        frames = state.metadata.get("frames", [(state.anim_index, 1, 0)])
        _number(len(frames), 1, 255)
        for pose, ticks, event in frames:
            cels.append((_number(pose, 0, 65535), _number(event, 0, 65535),
                         _number(ticks, 1, 255)))
        # Flatten parent rules once offline. No recursion on the console.
        seen, rules, node = set(), [], state
        while True:
            if node.name in seen:
                raise ValueError("Animation parent cycle")
            seen.add(node.name)
            rules.extend(node.transitions)
            _number(len(rules), 0, 255)
            parent = node.metadata.get("parent")
            if parent is None:
                break
            if parent not in ids:
                raise ValueError(f"Unknown parent {parent}")
            node = fsm.states[parent]
        for rule in sorted(rules, key=lambda rule: -rule.priority):
            if rule.callback or rule.target_state not in ids:
                raise ValueError("Unsupported callback or unknown transition target")
            cond = rule.condition
            on = off = 0
            if cond in flags:
                on = flags[cond]
            elif cond.startswith("!") and cond[1:] in flags:
                off = flags[cond[1:]]
            elif cond not in ("true", "anim_complete"):
                raise ValueError(f"Unsupported condition {cond!r}")
            elif cond == "anim_complete" and state.loop:
                raise ValueError("A looping clip cannot complete")
            edges.append((on, off, ids[rule.target_state], int(cond == "anim_complete")))
        nodes.append((first, start, len(frames), len(rules), int(state.loop)))
    _number(len(cels), 1, 65535)
    guard = f"MD_TREE_{symbol}_INCLUDED"
    lines = [f"#ifndef {guard}", f"#define {guard}", '#include "md_anim_tree.h"']
    for kind, suffix, rows in (("Node", "nodes", nodes), ("Edge", "edges", edges or [(0,0,0,0)]),
                               ("Cel", "cels", cels)):
        lines.append(f"static const MdAnim{kind} {symbol}_{suffix}[] = {{")
        lines.extend("    {" + ", ".join(map(str, row)) + "}," for row in rows)
        lines.append("};")
    lines.append(f"static const MdAnimTree {symbol} = {{")
    lines.append(f"    {symbol}_nodes, {symbol}_edges, {symbol}_cels, {ids[fsm.initial_state]}")
    return "\n".join(lines + ["};", "#endif", ""])
