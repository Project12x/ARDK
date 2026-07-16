#!/usr/bin/env python3
"""Deterministic raw palette conversion for ARDK-supported platforms."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))

from pipeline.palette_converter import PaletteConverter, PaletteFormat, load_vice_palette


FORMAT_ALIASES = {
    "rgb": PaletteFormat.RGB_24BIT,
    "nes": PaletteFormat.NES_6BIT,
    "c64": PaletteFormat.C64_4BIT,
    "genesis": PaletteFormat.GENESIS_9BIT,
    "snes": PaletteFormat.SNES_15BIT,
    "gameboy": PaletteFormat.GAMEBOY_2BIT,
}


def parse_raw_values(text: str) -> list[int]:
    """Parse comma/space-separated decimal, 0x-prefixed, or $-prefixed values."""
    values: list[int] = []
    for token in text.replace(",", " ").split():
        token = token.strip()
        if token.startswith("$"):
            values.append(int(token[1:], 16))
        else:
            values.append(int(token, 0))
    if not values:
        raise ValueError("At least one palette value is required")
    return values


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Convert raw retro palette values")
    parser.add_argument("--source", choices=FORMAT_ALIASES, required=True)
    parser.add_argument("--target", choices=FORMAT_ALIASES, required=True)
    parser.add_argument("--values", required=True,
                        help="Comma/space-separated values; accepts decimal, 0xNN, or $NN")
    parser.add_argument("--output", type=Path, help="Output file (.json, .bin, or .s)")
    parser.add_argument("--output-format", choices=("json", "bin", "ca65"), default="json")
    parser.add_argument("--name", default="palette", help="ca65 symbol suffix")
    parser.add_argument("--vice-palette", type=Path,
                        help="Optional 16-color VICE .vpl file for C64 RGB matching")
    parser.add_argument("--no-dry-run", action="store_true",
                        help="Write --output; otherwise print a deterministic preview")
    return parser


def convert(args: argparse.Namespace) -> tuple[dict, bytes | str]:
    c64_palette = load_vice_palette(str(args.vice_palette)) if args.vice_palette else None
    converter = PaletteConverter(c64_palette=c64_palette)
    source = FORMAT_ALIASES[args.source]
    target = FORMAT_ALIASES[args.target]
    input_values = parse_raw_values(args.values)
    source_rgb = converter.decode_raw(input_values, source)
    output_values = converter.convert_to_raw(source_rgb, target)
    output_rgb = converter.convert(source_rgb, PaletteFormat.RGB_24BIT, target)

    report = {
        "source": source.value,
        "target": target.value,
        "input_values": input_values,
        "output_values": output_values,
        "output_rgb": [list(color) for color in output_rgb],
    }

    if args.output_format == "json":
        payload: bytes | str = json.dumps(report, indent=2, sort_keys=True) + "\n"
    elif args.output_format == "bin":
        if target in (PaletteFormat.GENESIS_9BIT, PaletteFormat.SNES_15BIT):
            byteorder = "big" if target == PaletteFormat.GENESIS_9BIT else "little"
            payload = b"".join(value.to_bytes(2, byteorder) for value in output_values)
        else:
            payload = bytes(output_values)
    else:
        if target != PaletteFormat.C64_4BIT:
            raise ValueError("ca65 output currently requires --target c64")
        payload = converter.export_c64_ca65(source_rgb, args.name)

    return report, payload


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report, payload = convert(args)
    except (OSError, ValueError) as exc:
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
