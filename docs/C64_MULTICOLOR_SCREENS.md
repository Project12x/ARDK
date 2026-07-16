# C64 Multicolor Character-Screen Optimization

`tools/convert_c64_screen.py` converts an RGB image into a legal VIC-II
multicolor character screen. It solves the palette at screen scope instead of
mapping colors independently.

## Hardware constraints modeled

- `$D021` supplies one screen-wide background color.
- `$D022` and `$D023` supply two distinct screen-wide shared colors.
- Each color-RAM cell supplies one color from VIC-II indices 0–7; bit 3 is set
  to enable multicolor character mode.
- Each logical pixel is a horizontally doubled pair of source pixels.
- The packed character bank is deduplicated and limited to 256 characters.

The solver exhaustively tests legal global color triples. For each triple it
selects the least-error legal local color in every cell using CIE Lab distance.
The objective is pair-aware, so it measures the same horizontal collapse that
will be packed into the final two-bit character data. Numeric and byte-order
tie breaks make output deterministic.

Repeated cell patterns and repeated pair histograms are cached. On the initial
40×25 title plus 32×22 room validation workload, this reduced a pair-aware run
from 54.4 seconds to 7.5 seconds while all 14 generated artifacts remained
byte-identical by SHA-256.

## Usage

```bash
# Inspect the proposed palette and hashes without writing files.
python tools/convert_c64_screen.py --input room.png

# Emit charset, screen RAM, color RAM, metadata, and a preview.
python tools/convert_c64_screen.py --input room.png --output-dir generated/room \
  --no-dry-run
```

The input dimensions must be exact multiples of 8×8. The output files are:

- `<name>.charset.bin`
- `<name>.screen.bin`
- `<name>.colors.bin`
- `<name>.metadata.json`
- `<name>.preview.png`

Use `--vice-palette` to optimize and preview against another 16-entry VICE
`.vpl` file while preserving the same hardware indices.

## Scope and provenance

This is an extension of ARDK's existing C64 backend at commit
`9065d9e1243155a16b6b6b568da90372d605fb11`. It directly reuses the backend's
VIC-II packing, Colodore palette, VICE palette loader, and CIE Lab distance
implementation. No external palette-optimization source was copied. Reuse mode:
direct internal extension.
