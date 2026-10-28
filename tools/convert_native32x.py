#!/usr/bin/env python3
"""Validate a normalized sprite bundle; write only with --write."""
import argparse
import sys
from pathlib import Path

from pipeline.native32x import FormatError, ardk_scene, convert


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--atlas", type=Path, required=True)
    parser.add_argument("--ardk-revision", required=True, help="declared 40-hex source revision")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    try:
        bundle = convert(args.manifest, args.manifest_sha256, args.atlas, args.ardk_revision)
        print(bundle.metadata.decode("utf-8"), end="")
        if args.write:
            # New directory only: never overwrite user artifacts or inputs.
            args.output_dir.mkdir(parents=False, exist_ok=False)
            for name, data in (("atlas.bin", bundle.atlas), ("records.bin", bundle.records),
                               ("frames.bin", bundle.frames),
                               ("metadata.json", bundle.metadata)):
                (args.output_dir / name).write_bytes(data)
        else:
            print("DRY RUN: pass --write to create a new output directory", file=sys.stderr)
    except (FormatError, ardk_scene.SnesGenesisSceneError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
