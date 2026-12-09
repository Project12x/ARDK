#!/usr/bin/env python3
"""Import decoded CPS3 16x16 cells into ARDK's 32X sprite v2 backend.

Input is a hash-pinned ``ardk.cps3.cells.v1`` JSON manifest::

    {"schema": "ardk.cps3.cells.v1",
     "frames": [{"id": 0, "name": "walk", "palette_base": 64, "flip": 0,
                 "x": -8, "y": -32, "image": "frame0.png"}]}

Each ``image`` is a decoded 8bpp CPS3 cell sheet of 16x16-pixel cells in
row-major order, resolved relative to the JSON manifest. A frame owns every
cell in its sheet and cells keep their sheet position, so a 32x32 sheet
composes one 32x32 sprite. Index zero is transparent before the palette base
is added.

Each cell is split into four 8x8 tiles emitted in top-left, top-right,
bottom-left, bottom-right order, and the resulting atlas plus records are
serialized by the existing ``pipeline.native32x`` backend; no output format is
reimplemented here. Cell coordinates follow the CPS3 cell origin convention
this importer targets: the cell's top-left pixel is ``(x + 8, y + 8)`` relative
to the frame anchor, so tiles step from that origin by +8. A source whose
sheet uses a different origin can pre-adjust ``x``/``y`` in the input JSON.

Rank defaults to 10 (the permitted set is 2, 6, 10, 14); a frame may override it
with an optional ``rank`` field. ``flip`` and ``palette_base`` come from the
frame. The global 32X palette is supplied by the consumer.

Dry run is the default and validates the full conversion; it prints the derived
v2 manifest. ``--write`` creates a new output directory only and refuses an
existing destination, then writes the backend's four bundle files plus that same
manifest as ``native32x_manifest.json`` so the hash recorded in ``metadata.json``
can be re-verified, and prints ``metadata.json``.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from pipeline import native32x

SCHEMA = "ardk.cps3.cells.v1"
CELL_PIXELS = 16
TILE_PIXELS = 8
# Record order inside one cell: top-left, top-right, bottom-left, bottom-right.
TILE_ORIGINS = (
    (0, 0),
    (TILE_PIXELS, 0),
    (0, TILE_PIXELS),
    (TILE_PIXELS, TILE_PIXELS),
)
MANIFEST_KEYS = {"schema", "frames"}
FRAME_KEYS = {"id", "name", "palette_base", "flip", "x", "y", "image"}
DEFAULT_RANK = 10
MANIFEST_NAME = "native32x_manifest.json"


class CellError(native32x.FormatError):
    """Malformed CPS3 cell manifest or sheet."""


@dataclass(frozen=True)
class Imported:
    """Backend bundle plus the exact derived v2 manifest bytes."""

    bundle: native32x.Bundle
    manifest: bytes


def _sheet_pixels(path: Path) -> tuple[int, int, list[int]]:
    """Decode one 8bpp indexed or 8-bit grayscale cell sheet."""
    try:
        from PIL import Image
    except ImportError as exc:  # pragma: no cover - Pillow is an ARDK dependency
        raise CellError("Pillow is required to decode CPS3 cell sheets") from exc
    try:
        with Image.open(path) as image:
            if image.mode not in ("P", "L"):
                raise CellError(
                    f"{path.name}: expected an 8bpp indexed or grayscale sheet, got mode {image.mode}"
                )
            width, height = image.size
            if not width or not height or width % CELL_PIXELS or height % CELL_PIXELS:
                raise CellError(
                    f"{path.name}: sheet size {width}x{height} is not a nonzero multiple of {CELL_PIXELS}"
                )
            pixels = list(image.getdata())
    except OSError as exc:
        raise CellError(f"{path.name}: cannot decode sheet: {exc}") from exc
    return width, height, pixels


def _cell_tiles(pixels: list[int], width: int, cell: int, cells_per_row: int) -> list[bytes]:
    """Slice one 16x16 cell into its four 8x8 tiles in record order."""
    left = (cell % cells_per_row) * CELL_PIXELS
    top = (cell // cells_per_row) * CELL_PIXELS
    tiles = []
    for offset_x, offset_y in TILE_ORIGINS:
        start = (top + offset_y) * width + left + offset_x
        tiles.append(bytes(
            pixels[start + row * width + column]
            for row in range(TILE_PIXELS)
            for column in range(TILE_PIXELS)
        ))
    return tiles


def _frame_records(frame: dict, counter: dict, name: str, atlas: bytearray,
                   base_dir: Path) -> list[dict]:
    """Append one frame's tiles to ``atlas`` and return its ordered records."""
    palette_base = native32x.integer(frame["palette_base"], "palette_base", 0, 255)
    flip = native32x.integer(frame["flip"], "flip", 0, 3)
    rank = native32x.integer(frame.get("rank", DEFAULT_RANK), "rank", 0, 255)
    if rank not in (2, 6, 10, 14):
        raise CellError("rank must be 2, 6, 10, or 14")
    origin_x = native32x.integer(frame["x"], "x", -32768, 32767)
    origin_y = native32x.integer(frame["y"], "y", -32768, 32767)
    image = frame["image"]
    if not isinstance(image, str) or not image:
        raise CellError(f"frame {name}: image must be a nonempty path")
    sheet = Path(image)
    width, height, pixels = _sheet_pixels(sheet if sheet.is_absolute() else base_dir / sheet)
    cells_per_row = width // CELL_PIXELS
    records = []
    for cell in range(cells_per_row * (height // CELL_PIXELS)):
        left = (cell % cells_per_row) * CELL_PIXELS
        top = (cell // cells_per_row) * CELL_PIXELS
        for tile, (offset_x, offset_y) in zip(_cell_tiles(pixels, width, cell, cells_per_row),
                                              TILE_ORIGINS):
            highest = max(tile)
            if highest + palette_base > 255:
                raise CellError(
                    f"frame {name}: cell ({left},{top}) source index {highest} plus "
                    f"palette_base {palette_base} exceeds the 32X 0..255 index range"
                )
            records.append({
                "tile": len(atlas) // 64,
                "x": native32x.integer(origin_x + CELL_PIXELS // 2 + left + offset_x,
                                       f"frame {name} x", -32768, 32767),
                "y": native32x.integer(origin_y + CELL_PIXELS // 2 + top + offset_y,
                                       f"frame {name} y", -32768, 32767),
                "rank": rank,
                "flip": flip,
                "palette_base": palette_base,
            })
            atlas.extend(tile)
        if len(atlas) > native32x.MAX_ATLAS_BYTES:
            raise CellError(f"frame {name}: atlas exceeds {native32x.MAX_ATLAS_BYTES} bytes")
        if len(records) + counter["records"] > native32x.MAX_RECORDS:
            raise CellError(f"frame {name}: more than {native32x.MAX_RECORDS} records in total")
    counter["records"] += len(records)
    return records


def build(manifest: dict, base_dir: Path) -> tuple[bytes, dict]:
    """Map a cells manifest to the backend's atlas bytes and v2 manifest."""
    manifest = native32x.exact_keys(manifest, MANIFEST_KEYS, "cells manifest")
    if manifest["schema"] != SCHEMA:
        raise CellError("unsupported schema")
    frames = manifest["frames"]
    if not isinstance(frames, list) or not frames:
        raise CellError("frames must be a nonempty array")
    if len(frames) > native32x.MAX_FRAMES:
        raise CellError(f"frames exceed the backend limit of {native32x.MAX_FRAMES}")
    atlas = bytearray()
    sprite_frames = []
    counter = {"records": 0}
    for index, frame in enumerate(frames):
        keys = FRAME_KEYS | ({"rank"} if isinstance(frame, dict) and "rank" in frame else set())
        frame = native32x.exact_keys(frame, keys, f"frame {index}")
        name = frame["name"]
        if not isinstance(name, str):
            raise CellError(f"frame {index}: name must be a string")
        records = _frame_records(frame, counter, name, atlas, base_dir)
        sprite_frames.append({"id": frame["id"], "name": name, "records": records})
    atlas = bytes(atlas)
    sprite = {
        "schema": native32x.SCHEMA,
        "atlas_sha256": native32x.sha(atlas),
        "frames": sprite_frames,
    }
    # The backend is the only validator/serializer of frame ids, names and
    # records; it also re-verifies the atlas hash above.
    return atlas, sprite


def convert(manifest_path: Path, manifest_hash: str, ardk_revision: str) -> Imported:
    """Validate a hash-pinned cells manifest and run the v2 backend."""
    manifest_path = Path(manifest_path)
    manifest, _ = native32x.ardk_scene.load_pinned_scene_manifest(manifest_path, manifest_hash)
    atlas, sprite = build(manifest, manifest_path.resolve().parent)
    # Compact JSON keeps the derived manifest inside the backend's 256 KiB limit.
    raw = (json.dumps(sprite, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        (root / "atlas.bin").write_bytes(atlas)
        (root / "manifest.json").write_bytes(raw)
        bundle = native32x.convert(root / "manifest.json", native32x.sha(raw),
                                   root / "atlas.bin", ardk_revision)
    return Imported(bundle, raw)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="ardk.cps3.cells.v1 JSON manifest")
    parser.add_argument("--input-sha256", required=True)
    parser.add_argument("--ardk-revision", required=True, help="declared 40-hex source revision")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    try:
        imported = convert(args.input, args.input_sha256, args.ardk_revision)
        if args.write:
            # New directory only: never overwrite user artifacts or inputs.
            args.output_dir.mkdir(parents=False, exist_ok=False)
            for name, data in (("atlas.bin", imported.bundle.atlas),
                               ("records.bin", imported.bundle.records),
                               ("frames.bin", imported.bundle.frames),
                               ("metadata.json", imported.bundle.metadata),
                               (MANIFEST_NAME, imported.manifest)):
                (args.output_dir / name).write_bytes(data)
            print(imported.bundle.metadata.decode("utf-8"), end="")
        else:
            print(imported.manifest.decode("utf-8"), end="")
            print("DRY RUN: pass --write to create a new output directory", file=sys.stderr)
    except (native32x.FormatError, native32x.ardk_scene.SnesGenesisSceneError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
