"""Mirror the Lospec palette list as local reference data.

Palettes seed the forced-palette inputs of generation calls (PixelLab's
``color_image``) and give quantizer targets that read as deliberate
authored palettes rather than mechanically derived ramps.

Only fields we actually use are kept, plus full creator attribution and a
source URL for every entry, so credit can always be given even though the
site does not attach a single blanket licence to submissions.

Usage::

    python tools/fetch_lospec_palettes.py --max-colors 16
    python tools/fetch_lospec_palettes.py --max-colors 16 --limit 200
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import time
import urllib.error
import urllib.request

API = "https://lospec.com/palette-list/load"
SOURCE_BASE = "https://lospec.com/palette-list"
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "profiles" / "palettes" / "lospec"

NOTICE = """\
# Lospec palette mirror

Source: https://lospec.com/palette-list

This directory is a local mirror of palette *data* (names and hex colour
lists) fetched from the Lospec palette list, kept so generation and
quantization runs have offline, reproducible palette targets.

Lospec does not attach one blanket licence to submissions; palettes are
user-contributed and individual creators may expect credit. Every entry in
palettes.json therefore retains `author`, `authorSlug`, and `url` so
attribution can always be given. If you ship a project using one of these
palettes, credit its creator and link the palette page.

No artwork, palette example images, or other site assets are mirrored --
colour lists only.

Regenerate with:

    python tools/fetch_lospec_palettes.py --max-colors 16
"""


def fetch_page(page: int, max_colors: int, sorting: str, timeout: float) -> dict:
    query = (
        f"?colorNumberFilterType=max&colorNumber={max_colors}"
        f"&page={page}&tag=&sortingType={sorting}"
    )
    request = urllib.request.Request(
        API + query,
        headers={"User-Agent": "ARDK palette mirror (retro asset pipeline)"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def slim(entry: dict) -> dict | None:
    """Keep the colours plus enough metadata to credit the creator."""
    colors = entry.get("colors") or entry.get("colorsArray") or []
    colors = [str(c).lower().lstrip("#") for c in colors]
    if not colors:
        return None
    slug = entry.get("slug", "")
    user = entry.get("user") or {}
    return {
        "slug": slug,
        "title": entry.get("title", slug),
        "colors": colors,
        "numberOfColors": entry.get("numberOfColors", len(colors)),
        "tags": entry.get("tags", []),
        "author": user.get("name", ""),
        "authorSlug": user.get("slug", ""),
        "url": f"{SOURCE_BASE}/{slug}" if slug else "",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--max-colors", type=int, default=16,
                        help="upper bound on palette size (default: 16)")
    parser.add_argument("--limit", type=int, default=0,
                        help="stop after roughly this many palettes (0 = all)")
    parser.add_argument("--sorting", default="downloads",
                        help="Lospec sortingType (default: downloads)")
    parser.add_argument("--delay", type=float, default=0.4,
                        help="seconds between requests, to stay polite")
    parser.add_argument("--timeout", type=float, default=45.0)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)

    args.output.mkdir(parents=True, exist_ok=True)
    palettes: dict[str, dict] = {}
    page = 0
    total = None

    while True:
        try:
            payload = fetch_page(page, args.max_colors, args.sorting, args.timeout)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            print(f"page {page}: {type(error).__name__} {error}; stopping early")
            break

        if total is None:
            total = payload.get("totalCount")
            print(f"{total} palettes with <= {args.max_colors} colours")

        batch = payload.get("palettes") or []
        if not batch:
            break
        for entry in batch:
            record = slim(entry)
            if record and record["slug"]:
                palettes.setdefault(record["slug"], record)

        page += 1
        if page % 20 == 0:
            print(f"  page {page}: {len(palettes)} unique palettes")
        if args.limit and len(palettes) >= args.limit:
            break
        if total and len(palettes) >= total:
            break
        time.sleep(args.delay)

    ordered = sorted(palettes.values(), key=lambda p: (p["numberOfColors"], p["slug"]))
    destination = args.output / "palettes.json"
    destination.write_text(
        json.dumps({"source": SOURCE_BASE, "maxColors": args.max_colors,
                    "count": len(ordered), "palettes": ordered}, indent=1) + "\n",
        encoding="utf-8",
    )
    (args.output / "README.md").write_text(NOTICE, encoding="utf-8")

    sizes = {}
    for record in ordered:
        sizes[record["numberOfColors"]] = sizes.get(record["numberOfColors"], 0) + 1
    print(f"wrote {destination} ({len(ordered)} palettes)")
    print("by colour count:", ", ".join(
        f"{count}:{sizes[count]}" for count in sorted(sizes)
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
