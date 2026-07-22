"""Command-line entry point for PalettePreviewProof generation."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Sequence

if __package__:
    from .palette_plan import PalettePlan, PalettePlanError
    from .palette_preview import (
        PalettePreviewError,
        _preview_palette_scene_with_inputs,
        write_palette_preview_bundle,
    )
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from pipeline.palette_plan import PalettePlan, PalettePlanError  # type: ignore[no-redef]
    from pipeline.palette_preview import (  # type: ignore[no-redef]
        PalettePreviewError,
        _preview_palette_scene_with_inputs,
        write_palette_preview_bundle,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="preview-palettes",
        description=(
            "Generate exact Genesis CRAM/4bpp bytes and a digest-bound RGBA "
            "contact-sheet proof without changing source art"
        ),
    )
    parser.add_argument(
        "--palette-plan",
        type=Path,
        required=True,
        help="Canonical PalettePlan JSON to preview",
    )
    parser.add_argument(
        "--scene-manifest",
        type=Path,
        required=True,
        help="Original visible-together scene manifest",
    )
    parser.add_argument(
        "--system-profile",
        type=Path,
        default=Path("profiles/systems/genesis.json"),
        help="Original system capability profile",
    )
    parser.add_argument(
        "--art-direction",
        type=Path,
        default=Path("profiles/games/example_genesis_style.json"),
        help="Original game art-direction profile",
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        help="Same portable project boundary used to generate the plan",
    )
    parser.add_argument(
        "--output-prefix",
        type=Path,
        help="Base path for the four proof artifacts (requires --no-dry-run)",
    )
    parser.add_argument(
        "--no-dry-run",
        action="store_true",
        help="Write the proof bundle; source art is still never changed",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace a complete existing proof bundle (requires --no-dry-run)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print canonical PalettePreviewProof JSON; diagnostics use stderr",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.no_dry_run and args.output_prefix is None:
        print("error: --no-dry-run requires --output-prefix", file=sys.stderr)
        return 2
    if args.force and not args.no_dry_run:
        print("error: --force requires --no-dry-run", file=sys.stderr)
        return 2

    try:
        plan = PalettePlan.load(args.palette_plan, validate_active_registry=True)
        bundle, protected_paths = _preview_palette_scene_with_inputs(
            plan,
            args.system_profile,
            args.art_direction,
            args.scene_manifest,
            project_root=args.project_root,
        )
    except (
        PalettePlanError,
        PalettePreviewError,
        OSError,
        ValueError,
        ImportError,
        TypeError,
        RuntimeError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    paths = None
    if args.no_dry_run:
        try:
            paths = write_palette_preview_bundle(
                bundle,
                args.output_prefix,
                overwrite=args.force,
                protected_paths=(args.palette_plan, *protected_paths),
            )
        except PalettePreviewError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

    if args.json:
        sys.stdout.write(bundle.proof.to_json())
    else:
        print(bundle.proof.format_human())

    diagnostics = sys.stderr if args.json else sys.stdout
    if paths is None:
        print(
            "DRY RUN: pass --no-dry-run with --output-prefix to write the four "
            "proof artifacts; source art remains untouched",
            file=diagnostics,
        )
    else:
        print(
            f"Wrote {paths['proof'].name} and three bound artifacts "
            f"({bundle.proof.digest})",
            file=diagnostics,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
