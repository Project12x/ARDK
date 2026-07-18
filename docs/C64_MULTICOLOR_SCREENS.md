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

## Role-aware bakeoffs for indexed art

RGB distance alone cannot know that two source palette indices represent
different semantic roles, or that a pale source terrain color should retain a
warm hue even when a gray VIC-II color has lower neutral CIE76 error. Keep the
ordinary optimizer as the control, then use
`tools/convert_c64_role_screen.py` for explicit alternatives:

```bash
python tools/convert_c64_role_screen.py \
  --input room.png \
  --role-map room-roles.png \
  --role-target 0=0 \
  --role-target 1=5 \
  --role-target 2=8,1,1,1 \
  --role-target 3=6 \
  --background-candidates 0 \
  --shared-candidates 5,8 \
  --local-candidates 1,6 \
  --local-role-priority 3=6
```

The role map must be a full-resolution 8-bit `L` or `P` image. Every observed
role ID requires one `--role-target`. A single target value is solid. Four
values describe a two-logical-pixel by two-scanline ordered pattern; each
logical pixel is written to both physical pixels so its dither survives VIC-II
pair collapse. The example's `8,1,1,1` mapping is 25% orange and 75% white.

Source artwork can still place two different roles inside one doubled VIC-II
pixel. That is a real hardware loss, not a palette detail. The role-aware API
rejects such maps by default. `--allow-split-role-pairs` explicitly delegates
their resolution to the base optimizer and records the exact split-pair count
and nonzero mapped-target error in metadata.

One VIC-II color-RAM value is shared by every pixel in an 8×8 cell. A rare but
important role can otherwise lose that slot to a larger dither or terrain
region. Repeated `--local-role-priority ROLE=COLOR` declarations make this
tradeoff explicit: the first listed role present in a cell forces its legal
0–7 local color, the cell is repacked and deduplicated, and metadata records
the number of cells forced for each role. This preserves semantic accents such
as water at the expected cost of higher neutral error elsewhere in those
cells. Constrain the global candidates when using this post-selection rule;
the unchanged base optimizer still selects globals before forced local colors
are applied.

Each report contains:

- source and role-map SHA-256 values;
- declared solid/dither patterns and legal hardware candidate sets;
- selected globals, character count, split-pair count, and packed-data hashes;
- neutral whole-image and per-role CIE76 error;
- source/preview mean chroma, signed mean-chroma delta, and per-pixel chroma
  mean absolute error.

These measures describe tradeoffs; they do not collapse them into a subjective
winner. Always retain the ordinary RGB result as a control and visually inspect
immutable previews. Role-aware conversion is dry-run-only unless
`--no-dry-run` and `--output-dir` are both supplied.

## Scope and provenance

This is an extension of ARDK's existing C64 backend at commit
`9065d9e1243155a16b6b6b568da90372d605fb11`. It directly reuses the backend's
VIC-II packing, Colodore palette, VICE palette loader, and CIE Lab distance
implementation. No external palette-optimization source was copied. Reuse mode:
direct internal extension.

The role-aware bakeoff module is a direct internal extension of that optimizer
at parent commit `b8f1c1102d92cb25953aa0f762b9faa9009409f2`. It delegates packing
unchanged and adds only explicit role remapping and neutral measurement. No
external role-remapping or dithering source was copied. Reuse mode: direct
internal extension.
