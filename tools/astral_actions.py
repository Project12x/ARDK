"""Compile an astral-actions/1 pad binding document into C macros."""
import argparse
import json
from pathlib import Path
import re


MAX_BYTES = 1024 * 1024


def distinct(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key[:64]!r}")
        result[key] = value
    return result


def header(data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise ValueError("action document exceeds 1 MiB")
    doc = json.loads(data.decode("utf-8-sig"), object_pairs_hook=distinct)
    if (type(doc) is not dict or doc.keys() != {"schema", "bindings"}
            or doc["schema"] != "astral-actions/1"):
        raise ValueError("expected astral-actions/1 with only schema and bindings")
    bindings = doc["bindings"]
    if type(bindings) is not list or not 1 <= len(bindings) <= 16:
        raise ValueError("expected 1..16 bindings")

    lines = ['#include "md_actions.h"']
    seen = set()
    for index, binding in enumerate(bindings):
        label = f"bindings[{index}]"
        if type(binding) is not dict or binding.keys() != {"id", "mask", "mode"}:
            raise ValueError(f"{label} needs exactly id, mask and mode")
        name, mask, mode = binding["id"], binding["mask"], binding["mode"]
        if type(name) is not str or not re.fullmatch("[a-z][a-z0-9_]{0,31}", name):
            raise ValueError(f"{label}.id must match [a-z][a-z0-9_]{{0,31}}")
        if name in seen:
            raise ValueError(f"{label} repeats id {name}")
        seen.add(name)
        if type(mask) is not int or not 1 <= mask <= 65535:
            raise ValueError(f"{label}.mask needs an integer in 1..65535")
        if mode not in ("held", "pressed", "released"):
            raise ValueError(f"{label}.mode must be held, pressed or released")
        lines.append(f"#define ASTRAL_{name.upper()}(pad,prev) md_action_{mode}((pad),(prev),{mask}u)")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        if not args.input.is_file():
            raise ValueError("expected a regular input file")
        if args.output.exists() and args.input.samefile(args.output):
            raise ValueError("provide a separate output header")
        with args.input.open("rb") as source:
            result = header(source.read(MAX_BYTES + 1))
        args.output.write_bytes(result.encode("ascii"))
    except (ValueError, OSError, RecursionError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
