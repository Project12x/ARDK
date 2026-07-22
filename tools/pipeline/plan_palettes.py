"""Command-line entry point for deterministic PalettePlan generation."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Sequence

if __package__:
    from .palette_plan import (
        PalettePlanError,
        _plan_palette_scene_with_inputs,
        write_palette_plan,
    )
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from pipeline.palette_plan import (  # type: ignore[no-redef]
        PalettePlanError,
        _plan_palette_scene_with_inputs,
        write_palette_plan,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plan-palettes",
        description=(
            "Analyze a visible-together scene and propose an immutable, "
            "source-pinned palette plan without recoloring source art"
        ),
    )
    parser.add_argument(
        "--scene-manifest",
        type=Path,
        required=True,
        help="Scene manifest describing visible-together assets and roles",
    )
    parser.add_argument(
        "--system-profile",
        type=Path,
        default=Path("profiles/systems/genesis.json"),
        help="System capability profile path",
    )
    parser.add_argument(
        "--art-direction",
        type=Path,
        default=Path("profiles/games/example_genesis_style.json"),
        help="Game art-direction profile path",
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        help=(
            "Portable path boundary (default: nearest .ardk.yaml or .git; "
            "outside inputs use content-addressed locators)"
        ),
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="PalettePlan JSON path (written only with --no-dry-run)",
    )
    parser.add_argument(
        "--no-dry-run",
        action="store_true",
        help="Write the plan to --output; source art is still never changed",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing plan output (requires --no-dry-run)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print canonical PalettePlan JSON; diagnostics use stderr",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.no_dry_run and args.output is None:
        print("error: --no-dry-run requires --output", file=sys.stderr)
        return 2
    if args.force and not args.no_dry_run:
        print("error: --force requires --no-dry-run", file=sys.stderr)
        return 2

    try:
        plan, protected_paths = _plan_palette_scene_with_inputs(
            args.system_profile,
            args.art_direction,
            args.scene_manifest,
            project_root=args.project_root,
        )
    except KeyError as exc:
        print(f"error: invalid input schema: missing required field {exc}", file=sys.stderr)
        return 2
    except (
        PalettePlanError,
        OSError,
        ValueError,
        ImportError,
        TypeError,
        RuntimeError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.no_dry_run:
        try:
            output = write_palette_plan(
                plan,
                args.output,
                overwrite=args.force,
                protected_paths=protected_paths,
            )
        except PalettePlanError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

    if args.json:
        sys.stdout.write(plan.to_json())
    else:
        print(plan.format_human())

    diagnostics = sys.stderr if args.json else sys.stdout
    if not args.no_dry_run:
        print(
            "DRY RUN: pass --no-dry-run with --output to write the plan; "
            "source art remains untouched",
            file=diagnostics,
        )
        return 0
    print(f"Wrote {output.name} ({plan.digest})", file=diagnostics)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
