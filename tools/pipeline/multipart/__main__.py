"""python -m pipeline.multipart SPEC OUT.h [--report R.json] [--preview P.png] [--include H]

Run with tools/ on sys.path (for example: cd tools; python -m pipeline.multipart ...).
Exit status 2 on a description error, 1 when the report has warnings and
--strict is given.
"""

import argparse
import json
import sys

from .compiler import SpecError, write_outputs


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pipeline.multipart")
    ap.add_argument("spec")
    ap.add_argument("header")
    ap.add_argument("--report")
    ap.add_argument("--preview")
    ap.add_argument("--include", default="md_multipart.h")
    ap.add_argument("--strict", action="store_true", help="fail on detached parts or derived art")
    args = ap.parse_args(argv)
    try:
        _, data = write_outputs(args.spec, args.header, args.report, args.preview, args.include)
    except SpecError as e:
        print(f"multipart: {e}", file=sys.stderr)
        return 2
    summary = {k: data[k] for k in ("name", "tiles", "unique_8x8", "rom_bytes")}
    print(json.dumps(summary))
    for w in data["warnings"]:
        print("warning:", w)
    return 1 if args.strict and any("detached" in w for w in data["warnings"]) else 0


if __name__ == "__main__":
    sys.exit(main())
