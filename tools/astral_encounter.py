"""Compile an astral-encounter/1 schedule into an MD encounter header."""
import argparse
import json
from pathlib import Path


# Positional MdEncounterRow initializer order, independent of JSON key order.
FIELDS = {
    "at": (0, 65534),
    "duration": (1, 65535),
    "kind": (1, 255),
    "x": (-32768, 32767),
    "y": (-32768, 32767),
    "halfWidth": (1, 127),
    "halfHeight": (1, 127),
}
MAX_BYTES = 1024 * 1024


def distinct(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate key {key[:64]!r}")
        obj[key] = value
    return obj


def header(data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise ValueError("encounter exceeds 1 MiB")
    doc = json.loads(data.decode("utf-8-sig"), object_pairs_hook=distinct)
    if (type(doc) is not dict or doc.keys() != {"schema", "rows"}
            or doc["schema"] != "astral-encounter/1"):
        raise ValueError("expected astral-encounter/1 with only schema and rows")
    rows = doc["rows"]
    if type(rows) is not list or not 1 <= len(rows) <= 128:
        raise ValueError("expected 1..128 rows")

    lines = ['#include "md_encounter.h"', "static const MdEncounterRow astral_rows[] = {"]
    previous = 0
    for index, row in enumerate(rows):
        if type(row) is not dict or row.keys() != FIELDS.keys():
            raise ValueError(f"rows[{index}] needs exactly {', '.join(FIELDS)}")
        for field, (low, high) in FIELDS.items():
            value = row[field]
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"rows[{index}].{field} needs an integer in {low}..{high}")
        if row["at"] < previous:
            raise ValueError(f"rows[{index}].at precedes the previous row")
        if row["at"] + row["duration"] > 65535:
            raise ValueError(f"rows[{index}] ends after tick 65535")
        previous = row["at"]
        lines.append("    {" + ", ".join(str(row[field]) for field in FIELDS) + "},")
    lines.extend(["};", f"#define ASTRAL_ROW_COUNT {len(rows)}u", ""])
    return "\n".join(lines)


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
