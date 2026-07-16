#!/usr/bin/env python3
"""Arrange a neutral chip score for SID and emit MIDI plus target data."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))

from pipeline.c64_music import (
    arrange_for_sid,
    arrangement_document,
    build_report,
    export_ca65,
    export_midi,
    export_sid_score,
    load_chip_song,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Convert neutral frame-timed chip music to a three-voice SID arrangement"
    )
    parser.add_argument("--input", type=Path, required=True, help="ardk.chip-music.v1 JSON")
    parser.add_argument("--output-dir", type=Path, help="Output directory")
    parser.add_argument("--name", help="Output basename; defaults to input stem")
    parser.add_argument("--frame-rate", type=int, choices=(50, 60), required=True,
                        help="Target C64 video/music call rate")
    parser.add_argument("--noise-burst-ms", type=int, default=50,
                        help="Maximum SID voice-3 occupancy per percussion onset (default: 50)")
    parser.add_argument("--no-dry-run", action="store_true",
                        help="Write artifacts; otherwise print the deterministic report")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        song = load_chip_song(args.input)
        arrangement = arrange_for_sid(song, args.frame_rate, args.noise_burst_ms)
        midi = export_midi(arrangement)
        score = export_sid_score(arrangement)
        report = build_report(song, arrangement, midi, score)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    if not args.no_dry_run:
        print("DRY RUN: pass --no-dry-run with --output-dir to write artifacts")
        return 0
    if args.output_dir is None:
        print("error: --output-dir is required with --no-dry-run", file=sys.stderr)
        return 2
    name = args.name or args.input.stem
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / f"{name}.mid").write_bytes(midi)
    (args.output_dir / f"{name}.sid-score.bin").write_bytes(score)
    (args.output_dir / f"{name}.sid-score.s").write_text(
        export_ca65(score, f"{name}_sid_score"), encoding="utf-8", newline="\n"
    )
    (args.output_dir / f"{name}.sid-arrangement.json").write_text(
        json.dumps(arrangement_document(arrangement), indent=2, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n",
    )
    (args.output_dir / f"{name}.metadata.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"Wrote {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
