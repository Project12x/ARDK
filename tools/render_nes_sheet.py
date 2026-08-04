"""Render a NES pattern file as a palettized contact sheet.

Decodes raw 2bpp pattern data (a CHR dump, or a pattern block extracted
from a disassembly), assembles it under a NES sprite layout convention,
resolves it against one 4-color NES palette, and writes a PNG for review.

Example:

    python tools/render_nes_sheet.py \
        --pattern CommonSpritePatterns.dat \
        --palette 0F,29,27,17 \
        --layout sprites16x16 --columns 7 --scale 6 \
        --output link.png
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pipeline.nes_format import (  # noqa: E402
    TILE_LAYOUTS,
    NesFormatError,
    decode_tiles,
    group_tiles,
    parse_ppu_palette_transfer,
)
from pipeline.nes_preview import render_sheet  # noqa: E402

#: Matches pipeline.nes_preview.DEFAULT_BACKGROUND (24, 26, 24).
DEFAULT_BACKGROUND_HEX = "181A18"


def parse_palette(text: str) -> list[int]:
    """Parse ``0F,29,27,17`` into four NES color indices."""
    entries = [item.strip() for item in text.split(",") if item.strip()]
    if len(entries) != 4:
        raise NesFormatError(
            f"--palette needs exactly 4 comma-separated hex indices; got {len(entries)}"
        )
    try:
        return [int(entry, 16) for entry in entries]
    except ValueError as exc:
        raise NesFormatError(f"--palette entries must be hex bytes: {text!r}") from exc


def parse_background(text: str) -> tuple[int, int, int]:
    """Parse ``RRGGBB`` into an 8-bit RGB triple."""
    value = text.lstrip("#")
    if len(value) != 6:
        raise NesFormatError(f"--background must be RRGGBB hex; got {text!r}")
    try:
        packed = int(value, 16)
    except ValueError as exc:
        raise NesFormatError(f"--background must be RRGGBB hex; got {text!r}") from exc
    return ((packed >> 16) & 0xFF, (packed >> 8) & 0xFF, packed & 0xFF)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pattern", required=True, type=Path,
                        help="raw NES 2bpp pattern file")
    parser.add_argument("--output", required=True, type=Path,
                        help="destination PNG path")

    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--palette",
                        help="four comma-separated hex NES color indices")
    source.add_argument("--palette-source", type=Path,
                        help="file beginning with a PPU $3F00 palette transfer record")
    parser.add_argument("--palette-kind", default="sprite",
                        choices=("sprite", "background"),
                        help="which half of --palette-source to read (default: sprite)")
    parser.add_argument("--palette-index", type=int, default=0, choices=range(4),
                        metavar="0-3",
                        help="which palette row to read from --palette-source")
    parser.add_argument("--layout", default="tiles8x8", choices=sorted(TILE_LAYOUTS),
                        help="how tiles group into cells (default: tiles8x8)")
    parser.add_argument("--columns", type=int, default=16)
    parser.add_argument("--scale", type=int, default=4)
    parser.add_argument("--gutter", type=int, default=2)
    parser.add_argument("--background", default=DEFAULT_BACKGROUND_HEX,
                        help=f"sheet backdrop as RRGGBB hex (default: {DEFAULT_BACKGROUND_HEX})")
    parser.add_argument("--opaque", action="store_true",
                        help="render color 0 opaquely, as backgrounds do")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.palette is not None:
            palette = parse_palette(args.palette)
        else:
            palettes = parse_ppu_palette_transfer(args.palette_source.read_bytes())
            rows = getattr(palettes, args.palette_kind)
            palette = list(rows[args.palette_index])
        background = parse_background(args.background)
        tiles = decode_tiles(args.pattern.read_bytes())
        cells = group_tiles(tiles, args.layout)
        image = render_sheet(
            cells,
            palette,
            columns=args.columns,
            scale=args.scale,
            gutter=args.gutter,
            background=background,
            transparent_index=None if args.opaque else 0,
        )
    except NesFormatError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    args.output.parent.mkdir(parents=True, exist_ok=True)
    image.save(args.output)
    print(
        f"{len(tiles)} tiles -> {len(cells)} {args.layout} cells -> "
        f"{image.size[0]}x{image.size[1]} {args.output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
