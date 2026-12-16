"""Compile an astral-world/1 level document into C constants."""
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
        raise ValueError("world document exceeds 1 MiB")
    doc = json.loads(data.decode("utf-8-sig"), object_pairs_hook=distinct)
    if (type(doc) is not dict or doc.keys() != {"schema", "levels"}
            or doc["schema"] != "astral-world/1"):
        raise ValueError("expected astral-world/1 with only schema and levels")
    levels = doc["levels"]
    if type(levels) is not list or not 1 <= len(levels) <= 16:
        raise ValueError("expected 1..16 levels")

    dimensions = ("width", "height", "viewWidth", "viewHeight")
    names = set()
    by_slot = {}
    for index, level in enumerate(levels):
        label = f"levels[{index}]"
        if type(level) is not dict or level.keys() != {"id", "slot", *dimensions}:
            raise ValueError(f"{label} needs exactly id, slot, width, height, viewWidth and viewHeight")
        name, slot = level["id"], level["slot"]
        if type(name) is not str or not re.fullmatch("[a-z][a-z0-9_]{0,31}", name):
            raise ValueError(f"{label}.id must match [a-z][a-z0-9_]{{0,31}}")
        if name in names:
            raise ValueError(f"{label} repeats id {name}")
        names.add(name)
        if type(slot) is not int or not 0 <= slot <= 15:
            raise ValueError(f"{label}.slot needs an integer in 0..15")
        if slot in by_slot:
            raise ValueError(f"{label} repeats slot {slot}")
        for field in dimensions:
            value = level[field]
            if type(value) is not int or not 1 <= value <= 32767:
                raise ValueError(f"{label}.{field} needs an integer in 1..32767 pixels")
        if level["viewWidth"] > level["width"] or level["viewHeight"] > level["height"]:
            raise ValueError(f"{label} viewport exceeds the level")
        by_slot[slot] = level

    # Preserve explicit state slots even when authors reorder the document.
    lines = ['#include "md_world.h"']
    for slot in sorted(by_slot):
        level = by_slot[slot]
        fields = ",".join(str(level[key]) for key in ("slot", *dimensions))
        lines.append(f"static const MdLevel astral_level_{level['id']} = {{{fields}}};")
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
