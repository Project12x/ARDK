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


def _cue_tables(meta, states, rows, name, tracks):
    cues = meta.get("cues", {})
    _check(isinstance(cues, dict) and len(cues) <= 16, "Invalid cue names")
    used = 0
    for key, bit in cues.items():
        _check(_symbol(key) and type(bit) is int and 0 < bit <= 65535 and
               not (bit & (bit - 1)) and not (bit & used), "Expected unique cue bits")
        used |= bit
    lines = [f"#define {name}_cue_{key} {cues[key]}u" for key in sorted(cues)]
    reserved = {"cue_" + key for key in cues}

    def masks(values, size):
        _check(isinstance(values, list) and len(values) == size and
               all(type(v) is int and 0 <= v <= 65535 for v in values),
               "Expected one unsigned 16-bit mask per entry")
        return values

    def emit(key, values, descriptor, fields):
        reserved.update((key, key + "_masks"))
        symbol = f"{name}_{key}"
        lines.append(f"static const unsigned short {symbol}_masks[] = {{")
        for i in range(0, len(values), 16):
            lines.append("    " + ", ".join(map(str, values[i:i + 16])) + ",")
        lines.append("};")
        lines.append(f"static const {descriptor} {symbol} = {{" + fields + "};")

    if any("windows" in s.get("metadata", {}) for s in states):
        values = []
        for state, (count, _) in zip(states, rows):
            window = state.get("metadata", {}).get("windows", [0] * count)
            values.extend(masks(window, count))
        emit("windows", values, "MdAnimWindows", f"&{name}, {name}_windows_masks, {len(rows)}")
    if "pose_events" in meta:
        poses = meta["pose_events"]
        _check(isinstance(poses, list) and 1 <= len(poses) <= 256, "Expected 1..256 pose masks")
        emit("pose_events", masks(poses, len(poses)), "MdAnimPoseEvents",
             f"{name}_pose_events_masks, {len(poses)}")
    _check(not (tracks | {key + "_samples" for key in tracks}).intersection(reserved), "Cue symbol conflicts with offset track")
    return lines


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
    cue_lines = _cue_tables(meta, states, rows, name, tracks)
    if not tracks and not cue_lines:
        return header
    guard = f"MD_OFFSETS_{name}_INCLUDED"
    lines = [f"#ifndef {guard}", f"#define {guard}", '#include "md_anim_track.h"']
    lines.extend(cue_lines)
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
