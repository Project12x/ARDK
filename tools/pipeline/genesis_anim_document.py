"""Editable AnimationFSM documents with synchronized native pixel offsets."""

if __package__:
    from .animation_fsm import AnimationFSM
    from .genesis_anim_tree import export_tree
else:
    from animation_fsm import AnimationFSM
    from genesis_anim_tree import export_tree


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _symbol(value):
    return (isinstance(value, str) and 0 < len(value) <= 64 and value.isascii()
            and value.isidentifier() and value[0].isalpha())


def export_document(data):
    """Export a decoded AnimationFSM document. Missing state tracks are neutral."""
    _check(isinstance(data, dict), "Expected an object")
    name = data.get("name")
    _check(_symbol(name) and name not in _KEYWORDS, "Invalid tree symbol")
    states = data.get("states")
    _check(isinstance(states, list) and 1 <= len(states) <= 256, "Expected 1..256 states")
    _check(isinstance(data.get("initial_state"), str), "Missing initial state")
    meta = data.get("metadata")
    _check(isinstance(meta, dict) and isinstance(meta.get("flags"), dict), "Missing metadata.flags")
    flags = meta["flags"]
    _check(len(flags) <= 16 and all(isinstance(k, str) for k in flags), "Invalid flag set")
    tracks, rows = set(), []
    for s in states:
        _check(isinstance(s, dict) and isinstance(s.get("name"), str) and s["name"],
               "Missing state name")
        m = s.get("metadata", {})
        _check(isinstance(m, dict) and isinstance(m.get("parent", ""), str), "Bad state metadata")
        frames = m.get("frames", [[s.get("anim_index", 0), 1, 0]])
        _check(isinstance(frames, list) and 1 <= len(frames) <= 255 and
               all(isinstance(f, (list, tuple)) and len(f) == 3 for f in frames),
               "Expected pose, ticks and event bits per frame")
        edges = s.get("transitions", [])
        _check(isinstance(edges, list) and len(edges) <= 255, "Invalid transitions")
        for edge in edges:
            _check(isinstance(edge, dict) and isinstance(edge.get("target"), str)
                   and isinstance(edge.get("condition", "true"), str)
                   and type(edge.get("priority", 0)) is int, "Invalid transition")
        channel = m.get("tracks", {})
        _check(isinstance(channel, dict), "Expected named offset tracks")
        for key, points in channel.items():
            _check(_symbol(key) and key not in ("edges", "nodes", "cels")
                   and not key.endswith("_samples"), "Invalid track symbol")
            _check(isinstance(points, list) and len(points) == len(frames),
                   f"{s['name']}.{key} needs one offset per frame")
            for pt in points:
                _check(isinstance(pt, (list, tuple)) and len(pt) == 2 and
                       all(type(v) is int and -128 <= v <= 127 for v in pt),
                       f"{key} requires signed byte pairs")
            tracks.add(key)
            _check(len(tracks) <= 16, "At most 16 offset tracks")
        rows.append((len(frames), channel))
    header = export_tree(AnimationFSM.from_dict(data), flags)
    if not tracks:
        return header
    guard = f"MD_OFFSETS_{name}_INCLUDED"
    lines = [f"#ifndef {guard}", f"#define {guard}", '#include "md_anim_track.h"']
    for key in sorted(tracks):
        sym = f"{name}_{key}"
        lines.append(f"static const MdAnimOffset {sym}_samples[] = {{")
        for count, channel in rows:
            for x, y in channel.get(key, [(0, 0)] * count):
                lines.append(f"    {{{x}, {y}}},")
        lines.append("};")
        lines.append(f"static const MdAnimOffsetTrack {sym} = {{&{name}, {sym}_samples, {len(rows)}}};")
    return header + "\n".join(lines + ["#endif", ""])


_KEYWORDS = set(("auto break case char const continue default do double else enum extern "
                 "float for goto if inline int long register restrict return short signed sizeof "
                 "static struct switch typedef union unsigned void volatile while").split())
