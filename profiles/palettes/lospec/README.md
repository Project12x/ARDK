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
