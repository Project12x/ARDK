#!/usr/bin/env python3
"""Optimize an RGB image as a VIC-II multicolor character screen."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))

from pipeline.c64_screen import optimize_c64_multicolor_screen
from pipeline.palette_converter import C64_PALETTE, load_vice_palette


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Jointly optimize and pack a C64 multicolor character screen"
    )
    parser.add_argument("--input", type=Path, required=True, help="RGB source image")
    parser.add_argument("--output-dir", type=Path, help="Directory for generated assets")
    parser.add_argument("--name", help="Output basename; defaults to input stem")
    parser.add_argument("--vice-palette", type=Path, help="Optional 16-color VICE .vpl file")
    parser.add_argument("--no-dry-run", action="store_true",
                        help="Write --output-dir; otherwise print a deterministic report")
    return parser


def convert(args: argparse.Namespace, *, palette=None):
    if palette is None:
        palette = load_vice_palette(str(args.vice_palette)) if args.vice_palette else C64_PALETTE
    with Image.open(args.input) as loaded:
        result = optimize_c64_multicolor_screen(loaded, palette=palette)
    report = {
        "input": str(args.input),
        "width_cells": result.width_cells,
        "height_cells": result.height_cells,
        "global_colors": list(result.global_colors),
        "characters": result.character_count,
        "perceptual_error": result.error,
        "sha256": {
            "charset": hashlib.sha256(result.charset).hexdigest(),
            "screen": hashlib.sha256(result.screen).hexdigest(),
            "color_ram": hashlib.sha256(result.color_ram).hexdigest(),
        },
    }
    return report, result


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        palette = load_vice_palette(str(args.vice_palette)) if args.vice_palette else C64_PALETTE
        report, result = convert(args, palette=palette)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(report, indent=2, sort_keys=True))
    if not args.no_dry_run:
        print("DRY RUN: pass --no-dry-run with --output-dir to write the conversion")
        return 0
    if args.output_dir is None:
        print("error: --output-dir is required with --no-dry-run", file=sys.stderr)
        return 2

    name = args.name or args.input.stem
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / f"{name}.charset.bin").write_bytes(result.charset)
    (args.output_dir / f"{name}.screen.bin").write_bytes(result.screen)
    (args.output_dir / f"{name}.colors.bin").write_bytes(result.color_ram)
    (args.output_dir / f"{name}.metadata.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    result.render_preview(palette=palette).save(args.output_dir / f"{name}.preview.png")
    print(f"Wrote {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
