"""Python mirror of Astral MD md_multipart.h geometry and tracks.

Used by the compiler's report and preview so authors see the same
attachment, flip and timing the game will show. Keep the arithmetic in
step with inc/md_multipart.h: pivots compose in unmirrored space, a channel
shift moves only parts whose parent is on another channel, and mirroring
maps x to -x and a rectangle [x, x+w) to [-x-w, -x).
"""

from dataclasses import dataclass, field

from PIL import Image, ImageDraw


@dataclass
class Character:
    spec: dict
    order: list
    cels: list
    bank: list
    palette: list
    warnings: list
    unique_tiles: int = 0

    def part(self, pid):
        return next(p for p in self.spec["parts"] if p["id"] == pid)

    def cel(self, pid, name):
        return next(c for c in self.cels if c.part == pid and c.name == name)


@dataclass
class RunResult:
    name: str
    facing: int
    frames: list = field(default_factory=list)  # (tick, sprites, line peaks, image, anchors)
    warnings: list = field(default_factory=list)
    peak_sprites: int = 0
    peak_line_sprites: int = 0
    peak_line_columns: int = 0
    combos: set = field(default_factory=set)

    def summary(self):
        return {"preview": self.name, "facing": self.facing, "ticks": len(self.frames),
                "distinct_cel_combinations": len(self.combos),
                "peak_sprites": self.peak_sprites, "peak_line_sprites": self.peak_line_sprites,
                "peak_line_columns": self.peak_line_columns,
                "detached_frames": sum(1 for w in self.warnings if "detached" in w)}


class Simulation:
    def __init__(self, ch):
        self.ch = ch
        self.spec = ch.spec
        self.channels = {c["id"]: c for c in self.spec["channels"]}
        self.clips = {c["name"]: c for c in self.spec["clips"]}

    # ---- tracks: md_mp_tick / md_mp_play / md_mp_overlay ----
    def _start(self, clip, frame=0):
        return [clip, frame, self.clips[clip]["frames"][frame].get("ticks", 1)]

    def _advance(self, state):
        clip = self.clips[state[0]]
        if state[2] > 1:
            state[2] -= 1
            return False
        if state[1] + 1 < len(clip["frames"]):
            state[1] += 1
        elif clip.get("loop"):
            state[1] = 0
        else:
            state[2] = 0
            return True
        state[2] = clip["frames"][state[1]].get("ticks", 1)
        return False

    def run(self, preview, facing):
        result = RunResult(preview["name"], facing)
        base = {c: self._start(clip) for c, clip in preview["clips"].items()}
        for c in self.channels:
            if c not in base:
                first = next(k for k in self.spec["clips"] if k["channel"] == c)["name"]
                base[c] = self._start(first)
        over = {}
        events = preview.get("events", [])
        enabled = set(preview.get("enabled", [p["id"] for p in self.spec["parts"]]))
        for tick in range(preview.get("ticks", 24)):
            for e in events:
                if e["tick"] != tick:
                    continue
                for c, clip in e.get("play", {}).items():
                    mode = e.get("mode", "keep")
                    if mode == "keep" and base[c][0] == clip:
                        continue
                    if mode == "sync":
                        frame = base[c][1] if base[c][1] < len(self.clips[clip]["frames"]) else 0
                        ticks = base[c][2]
                        base[c] = self._start(clip, frame)
                        if ticks and ticks <= base[c][2]:
                            base[c][2] = ticks
                    else:
                        base[c] = self._start(clip)
                for c, clip in e.get("overlay", {}).items():
                    over[c] = self._start(clip)
                if "enable" in e:
                    enabled = set(e["enable"])
            current = {c: over.get(c, base[c]) for c in self.channels}
            self._frame(result, tick, current, facing, enabled)
            for c in self.channels:
                if c in over:
                    self._advance(base[c])
                    if self._advance(over[c]):
                        del over[c]
                else:
                    self._advance(base[c])
        return result

    # ---- geometry: md_mp__pivots ----
    def resolve(self, current):
        cels, shift = {}, {}
        for c, (clip, frame, _) in current.items():
            f = self.clips[clip]["frames"][frame]
            shift[c] = (f.get("dx", 0), f.get("dy", 0))
            pose = next(p for p in self.channels[c]["poses"] if p["name"] == f["pose"])
            for pid, cel in pose["cels"].items():
                cels[pid] = cel
        pivots = {}
        for pid in self.ch.order:
            part = self.ch.part(pid)
            x, y = part.get("offset", (0, 0))
            parent = part.get("parent")
            if parent is not None:
                px, py = pivots[parent]
                x, y = x + px, y + py
                if parent in cels:
                    pc = self.ch.cel(parent, cels[parent])
                    sx, sy = pc.sockets[self.ch.part(parent)["sockets"].index(part["socket"])]
                    x, y = x + sx, y + sy
                if self.ch.part(parent)["channel"] == part["channel"]:
                    pivots[pid] = (x, y)
                    continue
            dx, dy = shift[part["channel"]]
            pivots[pid] = (x + dx, y + dy)
        return cels, pivots

    def _frame(self, result, tick, current, facing, enabled, ox=64, oy=72):
        cels, pivots = self.resolve(current)
        tier = "full"
        visible = [p for p in self.ch.order if p in cels and p in enabled and
                   tier in self.ch.part(p).get("tiers", ["full"])]
        result.combos.add(tuple(sorted(cels.items())))
        canvas = Image.new("RGBA", (128, 96))
        masks = {}
        draw = self.spec.get("draw_flip" if facing else "draw", self.ch.order)
        sprites = []
        for pid in reversed(draw):  # back to front
            if pid not in visible:
                continue
            cel = self.ch.cel(pid, cels[pid])
            px, py = pivots[pid]
            img = cel.image.transpose(Image.FLIP_LEFT_RIGHT) if facing else cel.image
            left = -(px + cel.origin[0] + cel.image.width) if facing else px + cel.origin[0]
            canvas.alpha_composite(img, (ox + left, oy + py + cel.origin[1]))
            mask = set()
            for y in range(img.height):
                for x in range(img.width):
                    if img.getpixel((x, y))[3]:
                        mask.add((left + x, py + cel.origin[1] + y))
            masks[pid] = mask
            for x, y, w, h, _ in cel.rects:
                sx = -(px + x) - w * 8 if facing else px + x
                sprites.append((sx, py + y, w, h))
        lines_s, lines_c = {}, {}
        for _, y, w, h in sprites:
            for line in range(y, y + h * 8):
                lines_s[line] = lines_s.get(line, 0) + 1
                lines_c[line] = lines_c.get(line, 0) + w
        result.peak_sprites = max(result.peak_sprites, len(sprites))
        result.peak_line_sprites = max([result.peak_line_sprites] + list(lines_s.values()))
        result.peak_line_columns = max([result.peak_line_columns] + list(lines_c.values()))
        # Detached: a child's pixels must touch (8-neighbourhood) its parent
        # or another visible part. A cape may hang against the legs.
        for pid in visible:
            parent = self.ch.part(pid).get("parent")
            if parent not in masks or pid not in masks:
                continue
            others = set().union(*(m for q, m in masks.items() if q != pid))
            grown = {(x + dx, y + dy) for x, y in others for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
            if not (masks[pid] & grown):
                result.warnings.append(f"{result.name} facing {facing} tick {tick}: "
                                       f"{pid} detached from {parent}")
        anchors = {}
        for pid in visible:
            part = self.ch.part(pid)
            cel = self.ch.cel(pid, cels[pid])
            for name, (sx, sy) in zip(part.get("sockets", []), cel.sockets):
                x = pivots[pid][0] + sx
                anchors[f"{pid}.{name}"] = (-x if facing else x, pivots[pid][1] + sy)
        result.frames.append((tick, len(sprites), canvas, anchors))

    # ---- report helpers ----
    def transitions(self):
        """Tiles a streamed part would send per clip step (changed rect runs)."""
        out = []
        for clip in self.spec["clips"]:
            channel = self.channels[clip["channel"]]
            poses = {p["name"]: p["cels"] for p in channel["poses"]}
            tiles = 0
            seq = [poses[f["pose"]] for f in clip["frames"]]
            for a, b in zip(seq, seq[1:] + seq[:1] if clip.get("loop") else seq[1:]):
                for pid, cel in b.items():
                    if a.get(pid) != cel:
                        tiles += self.ch.cel(pid, cel).tiles
            out.append({"clip": clip["name"], "steps": len(seq), "tiles_if_streamed": tiles})
        return out

    def table_bytes(self):
        rects = sum(len(c.rects) for c in self.ch.cels)
        sockets = sum(len(c.sockets) for c in self.ch.cels)
        poses = sum(len(c["poses"]) * sum(1 for p in self.spec["parts"] if p["channel"] == c["id"])
                    for c in self.spec["channels"])
        frames = sum(len(c["frames"]) for c in self.spec["clips"])
        return (rects * 8 + sockets * 2 + len(self.ch.cels) * 8 + len(self.ch.order) * 12 +
                poses + frames * 4 + len(self.spec["clips"]) * 4 + len(self.spec["channels"]) * 8 +
                2 * len(self.ch.order) + 36)

    def preview(self, previews, path, scale=3, per_row=12):
        rows = []
        for preview in previews:
            for facing in preview.get("facing", [0, 1]):
                result = self.run(preview, facing)
                step = max(1, len(result.frames) // per_row)
                rows.append((f"{preview['name']} {'L' if facing else 'R'}", result.frames[::step][:per_row],
                             result.warnings))
        if not rows:
            return
        cell_w, cell_h = 128 * scale, 96 * scale
        sheet = Image.new("RGBA", (per_row * cell_w, len(rows) * (cell_h + 14)), (52, 56, 72, 255))
        d = ImageDraw.Draw(sheet)
        for r, (label, frames, warnings) in enumerate(rows):
            y0 = r * (cell_h + 14)
            d.text((4, y0 + 1), label + (f"  {len(warnings)} detached" if warnings else ""),
                   fill=(255, 220, 120, 255) if warnings else (220, 220, 230, 255))
            for i, (tick, _, canvas, anchors) in enumerate(frames):
                x0 = i * cell_w
                sheet.alpha_composite(canvas.resize((cell_w, cell_h), Image.NEAREST), (x0, y0 + 14))
                d.line([(x0 + 64 * scale, y0 + 14 + 72 * scale - 2), (x0 + 64 * scale, y0 + 14 + 72 * scale + 2)],
                       fill=(120, 255, 120, 255))
                for name, (ax, ay) in anchors.items():
                    cx, cy = x0 + (64 + ax) * scale, y0 + 14 + (72 + ay) * scale
                    d.ellipse([cx - 2, cy - 2, cx + 2, cy + 2], outline=(80, 220, 255, 255))
                d.text((x0 + 3, y0 + 16), str(tick), fill=(160, 160, 180, 255))
        sheet.save(path)
