"""ARDK 32X sprite bundle backend, normalized input only.

The manifest parser is ARDK's existing public pinned parser, imported rather
than copied. See docs/NATIVE32X_SPRITES.md for the format and provenance boundary.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import struct
from dataclasses import dataclass
from pathlib import Path

from . import snes_genesis_scene as ardk_scene

SCHEMA = "ardk.native32x.sprite.v2"
MAX_ATLAS_BYTES = 4 * 1024 * 1024
# Keep ordinary maximum-sized records within ARDK's default 256 KiB / 32768
# node limits. Excess manifest whitespace may still exceed the parser limit.
MAX_RECORDS = 2048
MAX_FRAMES = 2048
RECORD = struct.Struct(">IhhBBBB")
FRAME = struct.Struct(">IHH")
MISSING_FRAME = 0xffffffff
_SHA = re.compile(r"[0-9a-fA-F]{64}\Z")
_REV = re.compile(r"[0-9a-fA-F]{40}\Z")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}\Z")


class FormatError(ValueError):
    pass


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def integer(value: object, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise FormatError(f"{name} must be an integer in [{low},{high}]")
    return value


def exact_keys(obj: object, keys: set[str], name: str) -> dict:
    if not isinstance(obj, dict) or set(obj) != keys:
        raise FormatError(f"{name} has missing or unexpected fields")
    return obj


@dataclass(frozen=True)
class Bundle:
    atlas: bytes
    records: bytes
    frames: bytes
    metadata: bytes


def convert(manifest_path: Path, manifest_hash: str, atlas_path: Path,
            ardk_revision: str) -> Bundle:
    if not isinstance(ardk_revision, str) or not _REV.fullmatch(ardk_revision):
        raise FormatError("declared ARDK revision must be 40 hexadecimal characters")
    # Public ARDK API checks manifest SHA, duplicate keys and bounded parsing.
    manifest, manifest_actual = ardk_scene.load_pinned_scene_manifest(
        manifest_path, manifest_hash)
    manifest = exact_keys(manifest, {"schema", "atlas_sha256", "frames"}, "manifest")
    if manifest["schema"] != SCHEMA:
        raise FormatError("unsupported schema")
    expected = manifest["atlas_sha256"]
    if not isinstance(expected, str) or not _SHA.fullmatch(expected):
        raise FormatError("atlas_sha256 must be 64 hexadecimal characters")
    with atlas_path.open("rb") as stream:
        atlas = stream.read(MAX_ATLAS_BYTES + 1)
    if not atlas or len(atlas) > MAX_ATLAS_BYTES or len(atlas) % 64:
        raise FormatError("atlas must contain 1..65536 complete 64-byte tiles")
    atlas_hash = sha(atlas)
    if not hmac.compare_digest(atlas_hash, expected.lower()):
        raise FormatError("atlas SHA-256 mismatch")
    frames = manifest["frames"]
    if not isinstance(frames, list) or not frames or len(frames) > MAX_FRAMES:
        raise FormatError("frames must be a nonempty bounded array")
    maxima = [max(atlas[i:i + 64]) for i in range(0, len(atlas), 64)]
    output = bytearray()
    frame_entries = {}
    names = set()
    total = 0
    for frame in frames:
        frame = exact_keys(frame, {"id", "name", "records"}, "frame")
        frame_id = integer(frame["id"], "frame id", 0, MAX_FRAMES - 1)
        name = frame["name"]
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise FormatError("frame name must be a bounded identifier")
        if frame_id in frame_entries or name in names:
            raise FormatError("duplicate frame id or name")
        records = frame["records"]
        if not isinstance(records, list) or total + len(records) > MAX_RECORDS:
            raise FormatError("records must be bounded across all frames")
        frame_entries[frame_id] = (len(output), len(records), name)
        names.add(name)
        total += len(records)
        for n, item in enumerate(records):
            item = exact_keys(item, {"tile", "x", "y", "rank", "flip", "palette_base"}, f"record {n}")
            tile = integer(item["tile"], "tile", 0, len(maxima) - 1)
            x = integer(item["x"], "x", -32768, 32767)
            y = integer(item["y"], "y", -32768, 32767)
            rank = integer(item["rank"], "rank", 0, 255)
            if rank not in (2, 6, 10, 14):
                raise FormatError("rank must be 2, 6, 10, or 14")
            flip = integer(item["flip"], "flip", 0, 3)
            palette = integer(item["palette_base"], "palette_base", 0, 255)
            if palette + maxima[tile] > 255:
                raise FormatError(f"record {n} exceeds 32X palette index range")
            output.extend(RECORD.pack(tile * 64, x, y, rank, flip, palette, maxima[tile]))
    records_bytes = bytes(output)
    directory = bytearray()
    for frame_id in range(max(frame_entries) + 1):
        first, count = frame_entries[frame_id][:2] if frame_id in frame_entries else (MISSING_FRAME, 0)
        directory.extend(FRAME.pack(first, count, 0))
    frames_bytes = bytes(directory)
    metadata = {
        "schema": SCHEMA, "format_version": 2,
        "manifest_sha256": manifest_actual, "atlas_sha256": atlas_hash,
        "records_sha256": sha(records_bytes), "record_size": RECORD.size,
        "frames_sha256": sha(frames_bytes), "frame_entry_size": FRAME.size,
        "frame_table_entries": max(frame_entries) + 1,
        "frame_count": len(frame_entries), "frame_names": {str(k): v[2] for k, v in sorted(frame_entries.items())},
        "record_count": total, "tile_count": len(maxima),
        "ardk_revision_declared": ardk_revision.lower(),
        "ardk_scene_module_sha256": sha(Path(ardk_scene.__file__).read_bytes()),
        "backend_module_sha256": sha(Path(__file__).read_bytes()),
        "companion_cli_sha256": sha((Path(__file__).resolve().parents[1] / "convert_native32x.py").read_bytes()),
        "contract": "direct indexed bytes; zero transparent before palette addition; frame-ID directory with ordered records; global 256-color palette supplied by consumer",
    }
    return Bundle(atlas, records_bytes, frames_bytes,
                  (json.dumps(metadata, indent=2, sort_keys=True) + "\n").encode("utf-8"))
