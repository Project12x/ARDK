#!/usr/bin/env python3
"""Convert indexed images or deterministic JSON grids to VIC-II charset data."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))

from pipeline.c64_export import export_c64_charset, export_c64_charset_ca65


def load_json_character_sheet(path: Path) -> tuple[Image.Image, str, str, bool]:
    """Load a deterministic horizontal character sheet from a JSON definition."""
    definition = json.loads(path.read_text(encoding="utf-8"))
    mode = str(definition.get("mode", "hires")).lower()
    if mode not in ("hires", "multicolor"):
        raise ValueError(f"Unsupported C64 character mode in JSON: {mode!r}")
    name = str(definition.get("name", path.stem))
    doubled = bool(definition.get("doubled_multicolor_preview", mode == "multicolor"))
    characters = definition.get("characters")
    if not isinstance(characters, list) or not characters:
        raise ValueError("JSON definition must contain a non-empty 'characters' list")

    expected_width = 8 if mode == "hires" or doubled else 4
    maximum_code = 1 if mode == "hires" else 3
    decoded: list[list[list[int]]] = []
    for character_index, character in enumerate(characters):
        rows = character.get("rows") if isinstance(character, dict) else None
        if not isinstance(rows, list) or len(rows) != 8:
            raise ValueError(f"Character {character_index} must contain exactly eight rows")
        decoded_rows: list[list[int]] = []
        for row_index, row in enumerate(rows):
            if not isinstance(row, str) or len(row) != expected_width:
                raise ValueError(
                    f"Character {character_index} row {row_index} must contain {expected_width} digits"
                )
            try:
                values = [int(value, 10) for value in row]
            except ValueError as exc:
                raise ValueError(
                    f"Character {character_index} row {row_index} contains a non-decimal code"
                ) from exc
            if any(value < 0 or value > maximum_code for value in values):
                raise ValueError(
                    f"Character {character_index} row {row_index} codes must be 0-{maximum_code}"
                )
            decoded_rows.append(values)
        decoded.append(decoded_rows)

    image = Image.new("P", (expected_width * len(decoded), 8), color=0)
    pixels = image.load()
    for character_index, rows in enumerate(decoded):
        for y, row in enumerate(rows):
            for x, value in enumerate(row):
                pixels[character_index * expected_width + x, y] = value
    return image, mode, name, doubled


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Export C64 VIC-II character data")
    parser.add_argument("--input", type=Path, required=True,
                        help="Indexed PNG/GIF/BMP or deterministic JSON character definition")
    parser.add_argument("--mode", choices=("hires", "multicolor"),
                        help="Required for image input; JSON may define its own mode")
    parser.add_argument("--logical-multicolor", action="store_true",
                        help="Treat multicolor image cells as logical 4x8 instead of doubled 8x8 previews")
    parser.add_argument("--name", help="ca65 symbol suffix; defaults to input/JSON name")
    parser.add_argument("--output", type=Path, help="Output file (.bin or .s)")
    parser.add_argument("--output-format", choices=("bin", "ca65"), default="bin")
    parser.add_argument("--no-dry-run", action="store_true",
                        help="Write --output; otherwise print a deterministic report")
    return parser


def convert(args: argparse.Namespace) -> tuple[dict, bytes | str]:
    if args.input.suffix.lower() == ".json":
        image, json_mode, json_name, doubled = load_json_character_sheet(args.input)
        if args.mode and args.mode != json_mode:
            raise ValueError("--mode cannot override the JSON character mode")
        if args.logical_multicolor and doubled:
            raise ValueError(
                "--logical-multicolor cannot reinterpret a doubled JSON grid; set "
                "doubled_multicolor_preview to false in the definition"
            )
        mode = json_mode
        name = args.name or json_name
    else:
        if not args.mode:
            raise ValueError("--mode is required for image input")
        with Image.open(args.input) as loaded_image:
            image = loaded_image.copy()
        mode = args.mode
        name = args.name or args.input.stem
        doubled = mode == "multicolor" and not args.logical_multicolor

    charset_data = export_c64_charset(
        image,
        mode,
        doubled_multicolor_preview=doubled,
    )
    report = {
        "input": str(args.input),
        "mode": mode,
        "name": name,
        "characters": len(charset_data) // 8,
        "bytes": len(charset_data),
        "sha256": hashlib.sha256(charset_data).hexdigest(),
    }
    payload: bytes | str = charset_data
    if args.output_format == "ca65":
        payload = export_c64_charset_ca65(charset_data, name)
    return report, payload


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report, payload = convert(args)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(report, indent=2, sort_keys=True))
    if not args.no_dry_run:
        print("DRY RUN: pass --no-dry-run with --output to write the conversion")
        return 0
    if args.output is None:
        print("error: --output is required with --no-dry-run", file=sys.stderr)
        return 2

    args.output.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, bytes):
        args.output.write_bytes(payload)
    else:
        args.output.write_text(payload, encoding="utf-8", newline="\n")
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
