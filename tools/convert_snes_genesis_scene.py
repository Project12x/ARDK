#!/usr/bin/env python3
"""Convert hash-pinned SNES planar sources into a Genesis scene bundle."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))

from pipeline.snes_genesis_scene import (
    SnesGenesisSceneError,
    SnesGenesisSceneLimits,
    convert_pinned_scene_files,
    write_scene_bundle,
)


_LIMIT_FIELDS = (
    "max_manifest_bytes",
    "max_source_bytes",
    "max_total_source_bytes",
    "max_tiles",
    "max_map_entries",
    "max_sprites",
    "max_preview_pixels",
    "max_manifest_depth",
    "max_collection_items",
    "max_string_chars",
    "max_manifest_nodes",
    "max_output_bytes",
)


def _source_binding(value: str) -> tuple[str, Path]:
    name, separator, path = value.partition("=")
    if not separator or not name or not path:
        raise argparse.ArgumentTypeError("source binding must be NAME=PATH")
    return name, Path(path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Decode pinned SNES 2/3/4bpp and CGRAM sources, then emit exact "
            "Genesis tile, CRAM, map, SAT, metadata, and target-preview payloads"
        )
    )
    parser.add_argument(
        "--source",
        action="append",
        type=_source_binding,
        required=True,
        metavar="NAME=PATH",
        help="Bind a manifest source name to a raw extracted file; repeat as needed",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        required=True,
        help="Strict JSON/YAML scene manifest",
    )
    parser.add_argument(
        "--manifest-sha256",
        required=True,
        help="Pinned SHA-256 of the exact manifest file",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Directory for the six generated scene artifacts",
    )
    parser.add_argument(
        "--no-dry-run",
        action="store_true",
        help="Write artifacts; otherwise validate and print the deterministic report",
    )
    limit_group = parser.add_argument_group("bounded resource limits")
    for field in _LIMIT_FIELDS:
        limit_group.add_argument("--" + field.replace("_", "-"), type=int)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    source_paths: dict[str, Path] = {}
    for name, path in args.source:
        if name in source_paths:
            print("error: duplicate --source binding name", file=sys.stderr)
            return 2
        source_paths[name] = path
    try:
        configured_limits = {
            field: getattr(args, field)
            for field in _LIMIT_FIELDS
            if getattr(args, field) is not None
        }
        limits = SnesGenesisSceneLimits(**configured_limits)
        bundle = convert_pinned_scene_files(
            source_paths,
            args.manifest,
            args.manifest_sha256,
            limits=limits,
        )
    except (SnesGenesisSceneError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(bundle.report, indent=2, sort_keys=True))
    if not args.no_dry_run:
        print("DRY RUN: pass --no-dry-run to write the verified artifacts")
        return 0
    try:
        paths = write_scene_bundle(bundle, args.output_dir)
    except (SnesGenesisSceneError, OSError):
        print("error: unable to write output artifacts", file=sys.stderr)
        return 2
    print("Wrote " + ", ".join(path.name for path in paths.values()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
