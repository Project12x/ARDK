"""Apply one palette-exact part edit to a new exposure in an ARDK assembly."""
import argparse
from copy import deepcopy
from pathlib import Path
import re

from PIL import Image

from pipeline.genesis_anim_document import export_document
from studio_animation import check, read, state_frames, write


def indexed_rows(source, path):
    rows, palette = source["rows"], source["palette"]
    check(isinstance(palette, list) and 1 <= len(palette) <= 16 and
          all(re.fullmatch("[0-9a-fA-F]{6}", c) for c in palette), "Invalid palette")
    check(isinstance(rows, list) and 1 <= len(rows) <= 128 and 1 <= len(rows[0]) <= 128,
          "Invalid part dimensions")
    colors = [tuple(bytes.fromhex(c)) for c in palette]
    check(path.is_file() and 0 < path.stat().st_size <= 8 << 20, "Missing or oversized PNG")
    with Image.open(path, formats=["PNG"]) as image:
        check(image.size == (len(rows[0]), len(rows)) and image.n_frames == 1,
              "Expected a single PNG matching the original dimensions")
        pixels = image.convert("RGBA")
    result = []
    for y, row in enumerate(rows):
        check(len(row) == pixels.width and re.fullmatch("[0-9a-fA-F]+", row), "Invalid row")
        out = []
        for x, ink in enumerate(row):
            old = int(ink, 16)
            check(old < len(colors), "Invalid source ink")
            pixel = pixels.getpixel((x, y))
            rgb, alpha = pixel[:3], pixel[3]
            check(alpha in (0, 255), f"Partial alpha at ({x},{y})")
            if not alpha:
                out.append("0")
            elif old and colors[old] == rgb:
                # Two indices can display the same RGB but animate differently.
                out.append(ink)
            else:
                check(rgb in colors[1:], f"Off-palette color at ({x},{y})")
                out.append(format(colors.index(rgb, 1), "x"))
        result.append("".join(out))
    return result


def apply(args):
    bank = read(args.assembly)
    check(bank["schema"] == "ardk-assembly-1", "Expected ardk-assembly-1")
    doc, images = bank["document"], bank["images"]
    export_document(doc)
    check(0 < len(args.replacement) <= 128 and args.replacement not in images,
          "Expected an unused replacement ID")
    check(len(images) < 1024 and 1 <= len(bank["views"]) <= 32, "Invalid assembly size")
    source = images[args.image]
    edited = dict(rows=indexed_rows(source, args.edited), palette=source["palette"])
    images[args.replacement] = edited
    check(sum(len(im["rows"]) * len(im["rows"][0]) for im in images.values()) <= 2097152,
          "Assembly exceeds two megapixels")

    meta = state_frames(doc, args.state)
    frames, i, ticks = meta["frames"], args.split, args.after_ticks
    check(0 <= i < len(frames), "Invalid split frame")
    old, duration, event = frames[i]
    check(0 < ticks < duration, "Both exposures need at least one tick")
    check(0 <= args.pose <= 65535 and all(str(args.pose) not in v["poses"] for v in bank["views"]),
          "Expected an unused pose")
    replaced = False
    for view in bank["views"]:
        parts = deepcopy(view["poses"][str(old)])
        for part in parts:
            if part["image"] == args.image:
                part["image"] = args.replacement
                replaced = True
        view["poses"][str(args.pose)] = parts
    check(replaced, "No view uses this image at the selected frame")

    # Entry events fire once. Continuous windows and offsets span both exposures.
    frames[i:i + 1] = [[old, duration - ticks, event], [args.pose, ticks, 0]]
    if "windows" in meta:
        meta["windows"].insert(i + 1, meta["windows"][i])
    if "pulses" in meta:
        check(len(meta["pulses"]) == len(frames) - 1, "Invalid pulse count")
        meta["pulses"].insert(i + 1, 0)
    pose_events = doc["metadata"].get("pose_events", [])
    check(args.pose >= len(pose_events) or not pose_events[args.pose], "Pose has an entry cue")
    tracks = meta.get("tracks", {})
    for points in tracks.values():
        points.insert(i + 1, points[i].copy())
    edit_tracks(args, meta)
    output(args, bank, args.replacement, edited)


def edit_tracks(args, meta):
    tracks = meta.setdefault("tracks", {})
    frames = meta["frames"]
    for key in getattr(args, "add_track", []):
        check(key not in tracks, "Existing track")
        tracks[key] = [[0, 0] for _ in frames]
    changed = set()
    for name, index, x, y in args.track:
        index = int(index)
        check(name in tracks and 0 <= index < len(frames), "Unknown track or frame")
        check((name, index) not in changed, "Repeated track edit")
        tracks[name][index] = [int(x), int(y)]
        changed.add((name, index))


def correct(args):
    """Update a shared image without spending another pose or tick."""
    bank = read(args.assembly)
    check(bank["schema"] == "ardk-assembly-1", "Expected ardk-assembly-1")
    doc = bank["document"]
    export_document(doc)
    part = bank["images"][args.image]
    if args.edited:
        part["rows"] = indexed_rows(part, args.edited)
    check(args.edited or args.track or args.add_track, "Supply a correction")
    edit_tracks(args, state_frames(doc, args.state))
    output(args, bank, args.image, part)


def output(args, bank, image_id, edited):
    doc = bank["document"]
    export_document(doc)
    bank["filename"] = "tree.json"
    args.folder.mkdir(parents=True, exist_ok=False)
    write(args.folder / "tree.json", doc)
    write(args.folder / "part.json", dict(id=image_id, **edited))
    write(args.folder / "actor.assembly.json", bank)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    edit = commands.add_parser("apply")
    fix = commands.add_parser("correct", help="Update all uses of a part or edit tracks only")
    fix.add_argument("assembly", type=Path)
    fix.add_argument("folder", type=Path)
    fix.add_argument("--image", required=True)
    fix.add_argument("--edited", type=Path)
    fix.add_argument("--state", required=True)
    fix.add_argument("--track", action="append", nargs=4, default=[], metavar=("NAME", "INDEX", "X", "Y"))
    for command, handler in ((edit, apply), (fix, correct)):
        command.set_defaults(handler=handler)
        command.add_argument("--add-track", action="append", default=[], help="New neutral attachment channel")

    edit.add_argument("assembly", type=Path)
    edit.add_argument("folder", type=Path)
    edit.add_argument("--image", required=True)
    edit.add_argument("--edited", type=Path, required=True)
    edit.add_argument("--state", required=True)
    edit.add_argument("--split", type=int, required=True, help="Zero-based original frame index")
    edit.add_argument("--pose", type=int, required=True)
    edit.add_argument("--after-ticks", type=int, required=True)
    edit.add_argument("--replacement", required=True)
    edit.add_argument("--track", action="append", nargs=4, default=[], metavar=("NAME", "INDEX", "X", "Y"),
                      help="Override a signed pixel pair by zero-based post-split index")
    args = parser.parse_args()
    try:
        args.handler(args)
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError,
            StopIteration, Image.DecompressionBombError) as exc:
        parser.error(f"{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
