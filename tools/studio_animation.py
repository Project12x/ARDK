"""Move one ARDK state through a local Production Suite timing comparison."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from PIL import Image
from pipeline.genesis_anim_document import export_document


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(path, limit=8 << 20):
    check(path.is_file() and 0 < path.stat().st_size <= limit, f"Missing or oversized {path}")
    return json.loads(path.read_bytes())


def write(path, obj):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(obj, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def state_frames(doc, state):
    return next(s["metadata"] for s in doc["states"] if s["name"] == state)


def sheet(bank, meta, view, phase, budgets=None):
    """Use the assembly viewer's part order, cue masks and signed projections."""
    frames = meta["frames"]
    check(1 <= len(frames) <= 64 and 0 <= phase < view.get("phases", 1), "Invalid size or phase")
    cells = []
    for i, (pose, _, _) in enumerate(frames):
        active = meta.get("windows", [0] * len(frames))[i]
        parts = view["poses"][str(pose)]
        check(1 <= len(parts) <= 16, "Invalid part count")
        cell = {}
        sizes = []
        for part in parts:
            required = part.get("require", 0)
            if (part.get("phase", phase) != phase or active & part.get("forbid", 0)
                    or active & required != required):
                continue
            x, y = part["x"], part["y"]
            fx, fy = part.get("forward", view["forward"])
            check(fx in (-1, 0, 1) and fy in (-1, 0, 1), "Invalid heading")
            keys = part.get("tracks", [])
            check(len(keys) <= 4, "Too many tracks")
            for key in keys:
                track = meta.get("tracks", {}).get(key)
                u, v = track[i] if track else (0, 0)
                x += fx * u
                y += fy * u + v
            image = bank["images"][part["image"]]
            rows, palette = image["rows"], image["palette"]
            check(1 <= len(rows) <= 128 and 1 <= len(rows[0]) <= 128
                  and 1 <= len(palette) <= 16, "Invalid image")
            sizes.append((y, len(rows[0]), len(rows)))
            colors = [tuple(bytes.fromhex(c)) + (255,) for c in palette]
            check(all(len(c) == 4 for c in colors), "Invalid RGB")
            for dy, row in enumerate(reversed(rows) if part.get("flipY") else rows):
                check(len(row) == len(rows[0]), "Unequal row widths")
                for dx, ink in enumerate(row[::-1] if part.get("flipX") else row):
                    if ink != "0":
                        px, py = x + dx, y + dy
                        check(type(px) is int and type(py) is int and -64 <= px < 64
                              and -64 <= py < 64, "Part outside 128px review cell")
                        cell[px, py] = colors[int(ink, 16)]
        check(cell, f"Empty pose {pose}")
        cells.append(cell)
        if budgets is not None:
            budgets.append(pressure(sizes))
    # One shared pivot across exposures prevents crop-induced foot drift.
    result = Image.new("RGBA", (128 * len(cells), 128))
    for i, cell in enumerate(cells):
        for (x, y), color in cell.items():
            result.putpixel((128 * i + 64 + x, 64 + y), color)
    return result


def pressure(sizes):
    """Estimate the assembled actor in isolation using padded 4x4-tile cuts."""
    lines = {}
    sprites = tiles = 0
    for y, width, height in sizes:
        w, h = (width + 7) // 8, (height + 7) // 8
        across = (w + 3) // 4
        sprites += across * ((h + 3) // 4)
        tiles += w * h
        for line in range(y, y + h * 8):
            count, cols = lines.get(line, (0, 0))
            lines[line] = count + across, cols + w
    return dict(sprites=sprites, line_sprites=max(n for n, _ in lines.values()),
                line_columns=max(c for _, c in lines.values()), tiles=tiles, dma_bytes=32 * tiles)


def model(folder, subject, image):
    # A reference page enables Studio's own Check model and Director hold controls.
    colors = image.getcolors(8192)
    check(colors is not None, "Too many unique inks for a reference page")
    inks = sorted(rgb for _, rgb in colors if rgb[3])[:16]
    palette = {f"Ink{i}": "#%02X%02X%02X" % rgb[:3] for i, rgb in enumerate(inks)}
    page = dict(title="Entry pose", role="motion", note="Shared registration across the state.",
                file="actor.png", sha256=digest(folder / "actor.png"), crop=[0, 0, 128, 128],
                palette=palette, spans={})
    write(folder / "actor.model.json", dict(schema="studio-model/1", id="actor", subject=subject,
          rules="Keep the origin and total exposure time fixed.", pages=dict(entry=page)))


def prepare(args):
    doc, bank = read(args.tree), read(args.assembly)
    export_document(doc)
    check(bank["schema"] == "ardk-assembly-1" and bank["filename"] == args.tree.name
          and bank["document"] == doc, "Regenerate assembly from this exact tree")
    check(0 <= args.view < len(bank["views"]), "Invalid view")
    view = bank["views"][args.view]
    meta = state_frames(doc, args.state)
    frames = meta["frames"]
    original = [row[1] for row in frames]
    check(len(args.ticks) == len(original) and sum(args.ticks) == sum(original) <= 600
          and all(1 <= n <= 255 for n in args.ticks), "Match cel count and total ticks")
    budgets = []
    image = sheet(bank, meta, view, args.phase, budgets)
    variants = []
    for name, ticks in (("Original", original), ("Directed", args.ticks)):
        exposures = [dict(cell=i, ticks=t, cues={"Pose": str(frames[i][0])})
                     for i, t in enumerate(ticks)]
        variants.append(dict(name=name, frames=exposures))
    folder = args.folder
    folder.mkdir(parents=True, exist_ok=False)
    image.save(folder / "actor.png")
    write(folder / "motion.sprite.json", dict(
        schema="studio-sprite/1", subject=doc["name"], clip=args.state, source="actor.png",
        cell=[128, 128], anchor=[64, 64], scale=1, view_height=128,
        features=["Contact", "Weight"], event="State entry", event_tick=0, variants=variants))
    model(folder, doc["name"], image)
    write(folder / "md-budget.json", dict(schema="ardk-md-budget/1", clip="motion/2",
          sheet_sha256=digest(folder / "actor.png"), frames=budgets))
    write(folder / "binding.json", dict(state=args.state, view=view["name"], phase=args.phase,
          tree=digest(args.tree), assembly=digest(args.assembly), sheet=digest(folder / "actor.png")))


def studio(args, *options):
    cmd = [str(args.godot.resolve()), "--headless", "--path", str(args.studio.resolve()),
           "--script", "res://agent.gd", "--", "--folder", str(args.folder.resolve()),
           "--mega-drive", *options]
    run = subprocess.run(cmd, capture_output=True, timeout=45, encoding="utf-8", errors="replace")
    lines = [s[14:] for s in run.stdout.splitlines() if s.startswith("STUDIO_REVIEW ")]
    check(len(lines) == 1, "Studio did not return one review: " + run.stderr[-400:])
    result = json.loads(lines[0])
    check(run.returncode == 0 and result["ok"], str(result)[:400])
    return result


def cue_ticks(cues, frames, timings):
    """Report each named frame-entry pulse in one pass through the state."""
    result = {}
    before = after = 0
    for (_, _, mask), original, directed in zip(frames, *timings):
        for name, bit in cues.items():
            if mask & bit:
                pulses = result.setdefault(name, {"before": [], "after": []})
                pulses["before"].append(before)
                pulses["after"].append(after)
        before += original
        after += directed
    return result


def review(args):
    folder = args.folder
    binding = read(folder / "binding.json", 8192)
    source = folder / "motion.sprite.json"
    manifest = read(source, 65536)
    revision = sha256((digest(source) + binding["sheet"]).encode()).hexdigest()
    doc = read(args.tree)
    frames = state_frames(doc, binding["state"])["frames"]
    check(manifest["clip"] == binding["state"] and manifest["subject"] == doc["name"]
          and manifest["source"] == "actor.png" and manifest["cell"] == [128, 128]
          and manifest["anchor"] == [64, 64] and len(manifest["variants"]) == 2,
          "Changed clip or registration")
    original = [row[1] for row in frames]
    comparison = studio(args, "--select", "motion/2", "1", "--pin", "motion/1", "1")
    check(comparison["pixel_review"]["ok"], "Studio pixel review failed")
    timings = []
    for i in (1, 2):
        clip = f"motion/{i}"
        line = studio(args, "--timeline", clip)
        check(line["revision"] == revision and line["clip"] == clip, "Stale Studio revision")
        if i == 2 and args.recipe:
            rendered = studio(args, "--correction", str(args.recipe.resolve()))
            recipe = rendered["recipe"]
            check(recipe["clip"] == clip and not recipe["layers"], "Use a timing-only motion/2 correction")
            line = rendered["timeline"]
        drawings = line["tracks"][0]["clips"]
        check(len(drawings) == len(frames), "Changed exposure count")
        ticks = []
        # Studio corrections use whole ms. Accept up to half an ms of rounding.
        epsilon = .03001 if i == 2 and args.recipe else .001
        for n, row in enumerate(drawings):
            duration = row["duration_ms"] * 0.06
            check(row["name"] == f"Cell {n}" and abs(duration - round(duration)) <= epsilon
                  and 1 <= round(duration) <= 255, "Invalid Director exposure")
            ticks.append(round(duration))
        timings.append(ticks)
    check(timings[0] == original and sum(timings[1]) == sum(original), "Changed source or total")
    check(binding["tree"] == digest(args.tree) and binding["sheet"] == digest(folder / "actor.png")
          and binding["assembly"] == digest(args.assembly) and read(args.tree) == doc
          and read(source) == manifest, "Stale tree, assembly or sheet")
    for row, duration in zip(frames, timings[1]):
        row[1] = duration
    header = export_document(doc)
    pulses = cue_ticks(doc["metadata"].get("cues", {}), frames, timings)
    write(args.output, doc)
    print(json.dumps(dict(binding, revision=revision, ticks=timings,
                          cue_ticks=pulses,
                          header=sha256(header.encode()).hexdigest(), candidate=digest(args.output))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    make = sub.add_parser("prepare")
    take = sub.add_parser("review")
    for p in (make, take):
        p.add_argument("tree", type=Path)
        p.add_argument("folder", type=Path)
        p.add_argument("--assembly", type=Path, default=Path("preview/actor.assembly.json"))
    make.add_argument("--state", required=True)
    make.add_argument("--view", type=int, default=0)
    make.add_argument("--phase", type=int, default=0)
    make.add_argument("--ticks", nargs="+", type=int, required=True)
    take.add_argument("--recipe", type=Path, help="Studio timing-only .correction.json for motion/2")
    take.add_argument("--output", type=Path, required=True)
    take.add_argument("--studio", type=Path, default=Path("D:/Code/ProductionSuite/studio"))
    take.add_argument("--godot", type=Path, default=Path("D:/Tools/Godot/4.8-stable/Godot_v4.8-stable_win64_console.exe"))
    args = parser.parse_args()
    try:
        (prepare if args.action == "prepare" else review)(args)
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError,
            StopIteration, subprocess.SubprocessError) as exc:
        parser.error(f"{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
