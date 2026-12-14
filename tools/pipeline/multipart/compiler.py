"""Compile a multipart character description into Astral MD md_multipart.h tables.

Input: a JSON description (see docs/GENESIS_MULTIPART.md) naming parts, their
parents and sockets, cels cut from PNG or Aseprite sources, channel poses and
clips. Output: a C header, a JSON budget report and a preview PNG.

The compiler only produces assets and measurements. Runtime behaviour lives
in Astral MD; tools/pipeline/multipart/model.py mirrors its geometry so the
preview and report agree with the game.
"""

import json
import math
import os
from dataclasses import dataclass, field

from PIL import Image

from ..genesis_sprite_bands import plan_sprite_bands
from .aseprite_layers import read_aseprite
from .model import Character, Simulation
from . import occupancy

TIER_BITS = {"full": 1, "compact": 2, "minimal": 4}
NONE = 0xFF


class SpecError(ValueError):
    pass


@dataclass
class CompiledCel:
    part: str
    name: str
    rects: list            # [(x, y, w_tiles, h_tiles, tile_offset)] from pivot
    sockets: list          # [(x, y)] in part socket order
    tile: int = 0          # offset of the cel's first tile in the bank
    tiles: int = 0
    image: Image.Image = None   # indexed RGBA pixels, origin at bbox
    origin: tuple = (0, 0)      # bbox top-left relative to pivot
    words: list = field(default_factory=list)


def _rgb555(rgb):
    r, g, b = (min(7, (c + 16) // 36) for c in rgb[:3])
    return (b << 9) | (g << 5) | (r << 1)


def _load_sources(spec, base):
    sources = {}
    for name, entry in spec.get("sources", {}).items():
        path = os.path.join(base, entry.get("aseprite") or entry["png"])
        sources[name] = ("ase", read_aseprite(path)) if "aseprite" in entry else (
            "png", Image.open(path).convert("RGBA"))
    return sources


def _frame_image(sources, cel):
    kind, src = sources[cel["source"]]
    if kind == "png":
        return src
    frame = cel.get("frame", 0)
    if isinstance(frame, dict):
        first, last = src.tags[frame["tag"]]
        frame = first + frame.get("index", 0)
        if frame > last:
            raise SpecError(f"cel {cel['name']}: index outside tag {cel['frame']['tag']}")
    return src.composite(frame, cel.get("layers"))


def _cut(sources, cel):
    image = _frame_image(sources, cel)
    x, y, w, h = cel.get("crop", (0, 0) + image.size)
    region = Image.new("RGBA", image.size)
    region.paste(image.crop((x, y, x + w, y + h)), (x, y))
    for ex in cel.get("exclude", []):
        ex_x, ex_y, ex_w, ex_h = ex
        region.paste((0, 0, 0, 0), (ex_x, ex_y, ex_x + ex_w, ex_y + ex_h))
    pivot = tuple(cel["pivot"])
    sockets = {k: tuple(v) for k, v in cel.get("sockets", {}).items()}
    rotate = cel.get("rotate")
    if rotate:
        # Derived art: rotate about a source point, nearest neighbour, in
        # 45-degree steps. Record it in the report so it is not mistaken
        # for authored drawing.
        about = tuple(rotate["about"])
        angle = rotate["degrees"]
        if angle % 45:
            raise SpecError(f"cel {cel['name']}: rotation must be a multiple of 45 degrees")
        region = region.rotate(angle, resample=Image.NEAREST, center=about)
        rad = math.radians(angle)
        def turn(p):
            dx, dy = p[0] - about[0], p[1] - about[1]
            return (round(about[0] + dx * math.cos(rad) + dy * math.sin(rad)),
                    round(about[1] - dx * math.sin(rad) + dy * math.cos(rad)))
        pivot = turn(pivot)
        sockets = {k: turn(v) for k, v in sockets.items()}
    return region, pivot, sockets


def _index(image, palette, name):
    lookup = {tuple(c): i + 1 for i, c in enumerate(palette)}
    out = []
    for px in image.getdata():
        if px[3] < 128:
            out.append(0)
            continue
        key = px[:3]
        if key not in lookup:
            best = min(range(len(palette)),
                       key=lambda i: sum((a - b) ** 2 for a, b in zip(palette[i], key)))
            lookup[key] = best + 1
        out.append(lookup[key])
    return out


def _cel_words(indices, width, x0, y0, wt, ht):
    words = []
    for column in range(wt):
        for row in range(ht * 8):
            word = 0
            for px in range(8):
                x, y = x0 + column * 8 + px, y0 + row
                word = (word << 4) | indices[y * width + x]
            words.append(word)
    return words


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f), os.path.dirname(os.path.abspath(path))


def validate(spec):
    """Return part ids in parent-first order; raise SpecError on bad structure."""
    parts = {p["id"]: p for p in spec["parts"]}
    if len(parts) != len(spec["parts"]):
        raise SpecError("duplicate part id")
    if len(parts) > 16:
        raise SpecError("at most 16 parts")
    channels = {c["id"] for c in spec["channels"]}
    for p in spec["parts"]:
        parent = p.get("parent")
        if parent is not None and parent not in parts:
            raise SpecError(f"part {p['id']}: unknown parent {parent}")
        if parent is not None and p.get("socket") not in parts[parent].get("sockets", []):
            raise SpecError(f"part {p['id']}: parent {parent} has no socket {p.get('socket')}")
        if p["channel"] not in channels:
            raise SpecError(f"part {p['id']}: unknown channel {p['channel']}")
        for tier in p.get("tiers", ["full"]):
            if tier not in TIER_BITS:
                raise SpecError(f"part {p['id']}: unknown tier {tier}")
    order, state = [], {}

    def visit(pid, trail):
        if state.get(pid) == 1:
            raise SpecError("parent cycle: " + " -> ".join(trail + [pid]))
        if state.get(pid) == 2:
            return
        state[pid] = 1
        parent = parts[pid].get("parent")
        if parent is not None:
            visit(parent, trail + [pid])
        state[pid] = 2
        order.append(pid)

    for p in spec["parts"]:
        visit(p["id"], [])
    cel_names = {pid: {c["name"] for c in spec["cels"].get(pid, [])} for pid in parts}
    for pid in parts:
        if not cel_names[pid]:
            raise SpecError(f"part {pid}: no cels")
    for c in spec["channels"]:
        for pose in c["poses"]:
            for pid, cel in pose["cels"].items():
                if pid not in parts or parts[pid]["channel"] != c["id"]:
                    raise SpecError(f"pose {pose['name']}: {pid} is not on channel {c['id']}")
                if cel not in cel_names[pid]:
                    raise SpecError(f"pose {pose['name']}: part {pid} has no cel {cel}")
    poses = {c["id"]: {p["name"] for p in c["poses"]} for c in spec["channels"]}
    for clip in spec["clips"]:
        if clip["channel"] not in poses:
            raise SpecError(f"clip {clip['name']}: unknown channel")
        if not clip["frames"]:
            raise SpecError(f"clip {clip['name']}: no frames")
        for f in clip["frames"]:
            if f["pose"] not in poses[clip["channel"]]:
                raise SpecError(f"clip {clip['name']}: unknown pose {f['pose']}")
            if not 1 <= f.get("ticks", 1) <= 255:
                raise SpecError(f"clip {clip['name']}: ticks must be 1..255")
            if not all(-128 <= f.get(k, 0) <= 127 for k in ("dx", "dy")):
                raise SpecError(f"clip {clip['name']}: offset outside s8")
    for key in ("draw", "draw_flip"):
        if key in spec and sorted(spec[key]) != sorted(parts):
            raise SpecError(f"{key} must list every part once")
    return order


def compile_character(spec, base, *, max_rects=6):
    order = validate(spec)
    parts = {p["id"]: p for p in spec["parts"]}
    sources = _load_sources(spec, base)
    palette = [tuple(c) for c in spec["palette"]]
    if len(palette) > 15:
        raise SpecError("palette holds at most 15 colours after transparency")
    warnings = []
    cels, bank, runs = [], [], {}
    unique_tiles = set()
    for pid in order:
        socket_names = parts[pid].get("sockets", [])
        for cel in spec["cels"][pid]:
            image, pivot, sockets = _cut(sources, cel)
            missing = [s for s in socket_names if s not in sockets]
            if missing:
                raise SpecError(f"cel {pid}/{cel['name']}: missing sockets {missing}")
            indices = _index(image, palette, cel["name"])
            width, height = image.size
            ink = [(i % width, i // width) for i, v in enumerate(indices) if v]
            if not ink:
                raise SpecError(f"cel {pid}/{cel['name']}: empty")
            x0, y0 = min(x for x, _ in ink), min(y for _, y in ink)
            x1, y1 = max(x for x, _ in ink), max(y for _, y in ink)
            wt, ht = (x1 - x0) // 8 + 1, (y1 - y0) // 8 + 1
            pad_w, pad_h = x0 + wt * 8, y0 + ht * 8
            if pad_w > width or pad_h > height:
                grown = [0] * (max(pad_w, width) * max(pad_h, height))
                nw = max(pad_w, width)
                for i, v in enumerate(indices):
                    grown[(i // width) * nw + i % width] = v
                indices, width = grown, nw
            words = _cel_words(indices, width, x0, y0, wt, ht)
            layout, packed = plan_sprite_bands([words], wt, ht, max_entries=max_rects)
            compiled = CompiledCel(pid, cel["name"], [], [
                (sockets[s][0] - pivot[0], sockets[s][1] - pivot[1]) for s in socket_names])
            flat = packed[0]
            for band in layout:
                start = band.tile_offset * 8
                run = tuple(flat[start:start + band.width * band.height * 8])
                for t in range(0, len(run), 8):
                    unique_tiles.add(run[t:t + 8])
                if run not in runs:
                    runs[run] = len(bank) // 8
                    bank.extend(run)
                compiled.rects.append((x0 + band.x * 8 - pivot[0], y0 + band.y * 8 - pivot[1],
                                       band.width, band.height, runs[run]))
            # Rect tiles are absolute bank offsets; make the cel base the minimum.
            compiled.tile = min(r[4] for r in compiled.rects)
            compiled.rects = [(x, y, w, h, t - compiled.tile) for x, y, w, h, t in compiled.rects]
            compiled.tiles = sum(w * h for _, _, w, h, _ in compiled.rects)
            compiled.words = flat
            compiled.origin = (x0 - pivot[0], y0 - pivot[1])
            crop = Image.new("RGBA", (x1 - x0 + 1, y1 - y0 + 1))
            for x, y in ink:
                c = palette[indices[y * width + x] - 1]
                crop.putpixel((x - x0, y - y0), c + (255,))
            compiled.image = crop
            if cel.get("rotate"):
                warnings.append(f"cel {pid}/{cel['name']}: derived by "
                                f"{cel['rotate']['degrees']}-degree rotation, interim art")
            cels.append(compiled)
    if len(bank) // 8 > 2047:
        raise SpecError("bank exceeds 2047 tiles")
    return Character(spec, order, cels, bank, palette, warnings,
                     unique_tiles=len(unique_tiles))


def emit_header(ch, include="md_multipart.h", *, occupancy_tables=False):
    spec, name = ch.spec, ch.spec["name"]
    P = name.upper()
    parts = {p["id"]: p for p in spec["parts"]}
    order = ch.order
    lines = [f"/* Generated by ARDK tools/pipeline/multipart from {name}. Do not edit. */",
             f"#ifndef {P}_H", f"#define {P}_H", f'#include "{include}"', ""]
    lines.append("enum {")
    lines += [f"    {P}_{pid.upper()} = {i}," for i, pid in enumerate(order)]
    lines += [f"    {P}_CH_{c['id'].upper()} = {i}," for i, c in enumerate(spec["channels"])]
    lines += [f"    {P}_CLIP_{c['name'].upper()} = {i}," for i, c in enumerate(spec["clips"])]
    for pid in order:
        lines += [f"    {P}_{pid.upper()}_{s.upper()} = {i},"
                  for i, s in enumerate(parts[pid].get("sockets", []))]
    lines += [f"    {P}_TILES = {len(ch.bank) // 8},", f"    {P}_PARTS = {len(order)},",
              f"    {P}_CHANNELS = {len(spec['channels'])}", "};", ""]
    words = ", ".join(f"0x{w:08x}" for w in ch.bank)
    lines += [f"static const u32 {name}_tiles[{P}_TILES * 8] = {{{words}}};",
              f"static const u16 {name}_palette[16] = {{0x0000, " +
              ", ".join(f"0x{_rgb555(c):04x}" for c in ch.palette) +
              ", 0x0000" * (15 - len(ch.palette)) + "};", ""]
    rects, sockets, cel_rows, cel_first = [], [], [], {}
    for cel in ch.cels:
        cel_first.setdefault(cel.part, len(cel_rows))
        cel_rows.append(f"    {{{len(rects)}, {cel.tile}, {len(sockets)}, {len(cel.rects)}, 0}}, /* {cel.part}/{cel.name} */")
        for x, y, w, h, t in cel.rects:
            rects.append(f"{{{x}, {y}, {t}, {((w - 1) << 2) | (h - 1)}}}")
        sockets += [f"{{{x}, {y}}}" for x, y in cel.sockets]
    lines.append(f"static const MdPackedAnimSprite {name}_rects[] = {{" + ", ".join(rects) + "};")
    lines.append(f"static const MdMpPoint {name}_sockets[] = {{" + (", ".join(sockets) or "{0, 0}") + "};")
    lines += [f"static const MdMpCel {name}_cels[] = {{"] + cel_rows + ["};"]
    local = {(c.part, c.name): i - cel_first[c.part] for i, c in enumerate(ch.cels)}
    rows = []
    for pid in order:
        p = parts[pid]
        parent = p.get("parent")
        flags = sum(TIER_BITS[t] for t in p.get("tiers", ["full"]))
        flags |= 8 if p.get("required") else 0
        flags |= 16 if p.get("priority") else 0
        channel = [c["id"] for c in spec["channels"]].index(p["channel"])
        slot = [q["id"] for q in spec["parts"] if q["channel"] == p["channel"]].index(pid)
        sock = parts[parent]["sockets"].index(p["socket"]) if parent else 0
        ox, oy = p.get("offset", (0, 0))
        rows.append(f"    {{{cel_first[pid]}, {order.index(parent) if parent else 'MD_MP_NONE'}, {sock}, "
                    f"{ox}, {oy}, {channel}, {slot}, {flags}, {p.get('palette', 0)}, "
                    f"{p.get('group', 0)}, {p.get('rank', 0)}}}, /* {pid} */")
    lines += [f"static const MdMpPart {name}_parts[] = {{"] + rows + ["};"]
    chan_rows, pose_index = [], {}
    for c in spec["channels"]:
        members = [q["id"] for q in spec["parts"] if q["channel"] == c["id"]]
        table = []
        for i, pose in enumerate(c["poses"]):
            pose_index[(c["id"], pose["name"])] = i
            table += [str(local[(m, pose["cels"][m])]) if m in pose["cels"] else "MD_MP_NONE"
                      for m in members]
        lines.append(f"static const u8 {name}_{c['id']}_poses[] = {{" + ", ".join(table) + "};")
        chan_rows.append(f"{{{name}_{c['id']}_poses, {len(members)}}}")
    lines.append(f"static const MdMpChannelDef {name}_channels[] = {{" + ", ".join(chan_rows) + "};")
    frames, clips = [], []
    for clip in spec["clips"]:
        clips.append(f"{{{len(frames)}, {len(clip['frames'])}, {1 if clip.get('loop') else 0}}}")
        frames += [f"{{{pose_index[(clip['channel'], f['pose'])]}, {f.get('ticks', 1)}, "
                   f"{f.get('dx', 0)}, {f.get('dy', 0)}}}" for f in clip["frames"]]
    lines.append(f"static const MdMpFrame {name}_frames[] = {{" + ", ".join(frames) + "};")
    lines.append(f"static const MdMpClip {name}_clips[] = {{" + ", ".join(clips) + "};")
    draw = spec.get("draw", order)
    flip = spec.get("draw_flip", draw)
    lines.append(f"static const u8 {name}_draw[] = {{" + ", ".join(str(order.index(p)) for p in draw) + "};")
    lines.append(f"static const u8 {name}_draw_flip[] = {{" + ", ".join(str(order.index(p)) for p in flip) + "};")
    tiers = 0
    for p in spec["parts"]:
        tiers |= sum(TIER_BITS[t] for t in p.get("tiers", ["full"]))
    lines += [f"static const MdMpDef {name}_def = {{{name}_parts, {name}_cels, {name}_rects, "
              f"{name}_sockets, {name}_channels, {name}_clips, {name}_frames, {name}_draw, "
              f"{name}_draw_flip, {len(order)}, {len(spec['channels'])}, {len(spec['clips'])}, {tiers}}};",
              ""]
    if occupancy_tables:
        lines += occupancy.emit(name, ch.cels) + [""]
    lines += ["#endif", ""]
    return "\n".join(lines)


def report(ch):
    """Budget and correctness report, plus composed frames for the preview."""
    sim = Simulation(ch)
    out = {"name": ch.spec["name"], "tiles": len(ch.bank) // 8, "unique_8x8": ch.unique_tiles,
           "rom_bytes": {"patterns": len(ch.bank) * 4,
                         "tables_estimate": sim.table_bytes()},
           "cels": [{"part": c.part, "cel": c.name, "sprites": len(c.rects), "tiles": c.tiles,
                     "columns": sum(r[2] for r in c.rects)} for c in ch.cels],
           "warnings": list(ch.warnings), "previews": [], "transitions": sim.transitions(),
           "occupancy": occupancy.summary(ch.cels)}
    for preview in ch.spec.get("previews", []):
        for facing in preview.get("facing", [0, 1]):
            result = sim.run(preview, facing)
            out["previews"].append(result.summary())
            out["warnings"] += result.warnings
    return out


def write_outputs(spec_path, header_path, report_path=None, preview_path=None,
                  include="md_multipart.h"):
    spec, base = load(spec_path)
    ch = compile_character(spec, base)
    os.makedirs(os.path.dirname(os.path.abspath(header_path)), exist_ok=True)
    with open(header_path, "w", newline="\n") as f:
        f.write(emit_header(ch, include))
    data = report(ch)
    if report_path:
        with open(report_path, "w", newline="\n") as f:
            json.dump(data, f, indent=1)
    if preview_path:
        Simulation(ch).preview(ch.spec.get("previews", []), preview_path)
    return ch, data
