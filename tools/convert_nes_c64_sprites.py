#!/usr/bin/env python3
"""Convert pinned NES 2bpp frames to exact layered C64 hires sprites."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))

from pipeline.c64_layered_sprite import (
    LayeredSpriteError,
    LayeredSpriteLimits,
    convert_pinned_files,
    write_bundle,
)


_LIMIT_FIELDS = (
    "max_manifest_bytes",
    "max_source_bytes",
    "max_tile_count",
    "max_tile_index",
    "max_manifest_depth",
    "max_collection_items",
    "max_string_chars",
    "max_manifest_nodes",
    "max_frames",
    "max_palette_variants",
    "max_output_bytes",
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Decode pinned NES 2bpp tiles and emit three exact C64 hires layers "
            "per independently hash-pinned declarative 16x16 frame"
        )
    )
    parser.add_argument("--input", type=Path, required=True, help="Raw NES 2bpp tile extract")
    parser.add_argument(
        "--manifest", type=Path, required=True,
        help="Strict JSON/YAML frame, palette, and C64 allocation manifest",
    )
    parser.add_argument(
        "--manifest-sha256", required=True,
        help="Pinned SHA-256 of the exact manifest file",
    )
    parser.add_argument(
        "--output-dir", type=Path, required=True,
        help="Directory for .bin, .inc, and .metadata.json artifacts",
    )
    parser.add_argument(
        "--no-dry-run", action="store_true",
        help="Write artifacts; otherwise validate and print a deterministic report only",
    )
    limits = parser.add_argument_group("bounded resource limits")
    limits.add_argument("--max-manifest-bytes", type=int)
    limits.add_argument("--max-source-bytes", type=int)
    limits.add_argument("--max-tile-count", type=int)
    limits.add_argument("--max-tile-index", type=int)
    limits.add_argument("--max-manifest-depth", type=int)
    limits.add_argument("--max-collection-items", type=int)
    limits.add_argument("--max-string-chars", type=int)
    limits.add_argument("--max-manifest-nodes", type=int)
    limits.add_argument("--max-frames", type=int)
    limits.add_argument("--max-palette-variants", type=int)
    limits.add_argument("--max-output-bytes", type=int)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        configured_limits = {
            field: getattr(args, field)
            for field in _LIMIT_FIELDS
            if getattr(args, field) is not None
        }
        limits = LayeredSpriteLimits(**configured_limits)
        bundle = convert_pinned_files(
            args.input,
            args.manifest,
            args.manifest_sha256,
            limits=limits,
        )
    except (LayeredSpriteError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(bundle.report, indent=2, sort_keys=True))
    if not args.no_dry_run:
        print("DRY RUN: pass --no-dry-run to write the verified artifacts")
        return 0

    paths = write_bundle(bundle, args.output_dir)
    print("Wrote " + ", ".join(path.name for path in paths.values()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
