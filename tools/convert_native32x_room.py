#!/usr/bin/env python3
"""Validate a normalized 32X room bundle; write only with --write."""
import argparse
import importlib.util
import sys
from pathlib import Path

# Use the ARDK package and parser while loading the adjacent room backend.
import pipeline

_backend_path = Path(__file__).resolve().parent / 'pipeline' / 'native32x_room.py'
_spec = importlib.util.spec_from_file_location('pipeline.native32x_room', _backend_path)
_backend = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _backend
_spec.loader.exec_module(_backend)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--atlas', type=Path, required=True)
    parser.add_argument('--ardk-revision', required=True, help='declared 40-hex source revision')
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args(argv)
    try:
        bundle = _backend.convert(args.manifest,args.manifest_sha256,args.atlas,args.ardk_revision)
        if args.write:
            args.output_dir.mkdir(parents=False, exist_ok=False)
            for name, data in (('atlas.bin',bundle.atlas),('descriptors.bin',bundle.descriptors),
                               ('layer0.bin',bundle.layers[0]),('layer1.bin',bundle.layers[1]),
                               ('metadata.json',bundle.metadata)):
                (args.output_dir / name).write_bytes(data)
        else:
            print('DRY RUN: pass --write to create a new output directory',file=sys.stderr)
        print(bundle.metadata.decode('utf-8'),end='')
    except (_backend.FormatError, _backend.ardk_scene.SnesGenesisSceneError, OSError) as exc:
        print(f'error: {exc}',file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
