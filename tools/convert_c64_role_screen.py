#!/usr/bin/env python3
"""Build an explicit role-aware VIC-II multicolor-screen candidate."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))

from pipeline.c64_screen_bakeoff import C64RolePattern, optimize_c64_role_screen
from pipeline.palette_converter import C64_PALETTE, load_vice_palette


def _integer(value: str) -> int:
    try:
        return int(value, 0)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid integer: {value!r}") from exc


def _candidate_set(value: str) -> tuple[int, ...]:
    try:
        result = tuple(sorted({_integer(item.strip()) for item in value.split(",")}))
    except argparse.ArgumentTypeError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc
    if not result:
        raise argparse.ArgumentTypeError("candidate set cannot be empty")
    return result


def _role_patterns(values: list[str]) -> dict[int, C64RolePattern]:
    patterns: dict[int, C64RolePattern] = {}
    for value in values:
        role_text, separator, colors_text = value.partition("=")
        if not separator:
            raise ValueError(f"role target must use ROLE=COLOR[,COLOR...]: {value!r}")
        role = _integer(role_text.strip())
        if role < 0 or role > 255:
            raise ValueError("role identifiers must be in the range 0-255")
        if role in patterns:
            raise ValueError(f"duplicate role target: {role}")
        colors = tuple(_integer(item.strip()) for item in colors_text.split(","))
        if len(colors) == 1:
            patterns[role] = C64RolePattern.solid(colors[0])
        elif len(colors) == 4:
            patterns[role] = C64RolePattern.ordered_2x2(*colors)
        else:
            raise ValueError("role target must contain one solid color or four 2x2 colors")
    return patterns


def _local_role_priorities(values: list[str]) -> tuple[tuple[int, int], ...]:
    result: list[tuple[int, int]] = []
    for value in values:
        role_text, separator, color_text = value.partition("=")
        if not separator:
            raise ValueError(f"local role priority must use ROLE=COLOR: {value!r}")
        result.append((_integer(role_text.strip()), _integer(color_text.strip())))
    return tuple(result)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Pack an explicit indexed-role candidate as a C64 multicolor screen"
    )
    parser.add_argument("--input", type=Path, required=True, help="RGB source image")
    parser.add_argument(
        "--role-map",
        type=Path,
        required=True,
        help="Full-resolution 8-bit L/P image containing semantic role IDs",
    )
    parser.add_argument(
        "--role-target",
        action="append",
        required=True,
        metavar="ROLE=COLORS",
        help="Target one role with one solid VIC color or four pair-aligned 2x2 colors",
    )
    parser.add_argument(
        "--background-candidates", type=_candidate_set, default=tuple(range(16))
    )
    parser.add_argument("--shared-candidates", type=_candidate_set, default=tuple(range(16)))
    parser.add_argument("--local-candidates", type=_candidate_set, default=tuple(range(8)))
    parser.add_argument(
        "--allow-split-role-pairs",
        action="store_true",
        help="Explicitly let the base optimizer resolve source-role boundaries inside a doubled pixel",
    )
    parser.add_argument(
        "--local-role-priority",
        action="append",
        default=[],
        metavar="ROLE=COLOR",
        help="In priority order, force cells containing ROLE to use local VIC COLOR",
    )
    parser.add_argument("--vice-palette", type=Path, help="Optional 16-color VICE .vpl file")
    parser.add_argument("--output-dir", type=Path, help="Directory for generated assets")
    parser.add_argument("--name", help="Output basename; defaults to input stem")
    parser.add_argument(
        "--no-dry-run",
        action="store_true",
        help="Write --output-dir; otherwise print a deterministic report",
    )
    return parser


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def convert(args: argparse.Namespace):
    palette = load_vice_palette(str(args.vice_palette)) if args.vice_palette else C64_PALETTE
    patterns = _role_patterns(args.role_target)
    local_priorities = _local_role_priorities(args.local_role_priority)
    with Image.open(args.input) as loaded_source, Image.open(args.role_map) as loaded_roles:
        source = loaded_source.convert("RGB")
        role_map = loaded_roles.copy()
    candidate = optimize_c64_role_screen(
        source,
        role_map,
        patterns,
        palette=palette,
        background_candidates=args.background_candidates,
        shared_candidates=args.shared_candidates,
        local_candidates=args.local_candidates,
        allow_split_role_pairs=args.allow_split_role_pairs,
        local_role_priorities=local_priorities,
    )
    screen = candidate.screen
    report = {
        "schema": "ardk.c64-role-screen.v1",
        "input": {
            "source": str(args.input),
            "source_sha256": _sha256(args.input.read_bytes()),
            "role_map": str(args.role_map),
            "role_map_sha256": _sha256(args.role_map.read_bytes()),
            "dimensions_pixels": [source.width, source.height],
        },
        "configuration": {
            "role_patterns": {
                str(role): {
                    "width_pairs": pattern.width_pairs,
                    "height_pixels": pattern.height_pixels,
                    "colors": list(pattern.colors),
                }
                for role, pattern in sorted(patterns.items())
            },
            "background_candidates": list(args.background_candidates),
            "shared_candidates": list(args.shared_candidates),
            "local_candidates": list(args.local_candidates),
            "allow_split_role_pairs": args.allow_split_role_pairs,
            "local_role_priorities": [list(item) for item in local_priorities],
            "palette": str(args.vice_palette) if args.vice_palette else "vice-3.10-colodore-pal",
        },
        "result": {
            "width_cells": screen.width_cells,
            "height_cells": screen.height_cells,
            "global_colors": list(screen.global_colors),
            "characters": screen.character_count,
            "split_role_pairs": candidate.split_role_pairs,
            "forced_local_cells": [list(item) for item in candidate.forced_local_cells],
            "selection_error": screen.error,
            "source_fidelity": asdict(candidate.fidelity),
            "mapped_fidelity": asdict(candidate.mapped_fidelity),
            "roles": [asdict(role) for role in candidate.roles],
        },
        "sha256": {
            "role_target_rgb": _sha256(candidate.mapped_rgb),
            "charset": _sha256(screen.charset),
            "screen": _sha256(screen.screen),
            "color_ram": _sha256(screen.color_ram),
        },
    }
    return report, candidate, palette


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report, candidate, palette = convert(args)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    if not args.no_dry_run:
        print("DRY RUN: pass --no-dry-run with --output-dir to write the conversion")
        return 0
    if args.output_dir is None:
        print("error: --output-dir is required with --no-dry-run", file=sys.stderr)
        return 2

    name = args.name or args.input.stem
    args.output_dir.mkdir(parents=True, exist_ok=True)
    screen = candidate.screen
    (args.output_dir / f"{name}.charset.bin").write_bytes(screen.charset)
    (args.output_dir / f"{name}.screen.bin").write_bytes(screen.screen)
    (args.output_dir / f"{name}.colors.bin").write_bytes(screen.color_ram)
    (args.output_dir / f"{name}.metadata.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    candidate.render_mapped_target().save(args.output_dir / f"{name}.role-target.png")
    screen.render_preview(palette=palette).save(args.output_dir / f"{name}.preview.png")
    print(f"Wrote {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
