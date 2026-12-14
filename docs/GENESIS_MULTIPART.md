# Multipart characters

`tools/pipeline/multipart` compiles a JSON character description into the
immutable tables of Astral MD `inc/md_multipart.h`, plus a budget report and
an author preview. ARDK produces and measures assets; the runtime (tracks,
attachment, publication, SAT admission) lives in Astral MD.

    cd tools
    python -m pipeline.multipart SPEC.json OUT.h --report OUT.json --preview OUT.png \
        [--include astral-md/inc/md_multipart.h] [--strict]

`--strict` fails when a preview shows a detached part. Exit status 2 is a
description error.

## Description

Coordinates are source-image pixels; the compiler makes everything relative
to each cel's pivot.

- `name`, `palette` (up to 15 RGB colours; index 0 is transparent).
- `sources`: `{"id": {"png": path}}` or `{"id": {"aseprite": path}}`. Paths
  are relative to the description. Aseprite files are read directly
  (aseprite_layers.py: RGBA or indexed, per-layer cels, tags), so a cel can
  select `layers` such as a separately drawn cape.
- `parts`: `id`, `parent` and the parent's `socket`, `channel`, `sockets`
  (names this part offers to children), `offset`, `tiers` (`full`,
  `compact`, `minimal`), `required`, `priority`, `palette` role, publication
  `group` (parts that must change together) and admission `rank`.
- `cels`: per part, a list of `name`, `source`, `frame` (an index or
  `{"tag", "index"}`), optional `layers`, `crop` `[x, y, w, h]`, `exclude`
  rectangles, `pivot` and `sockets` points. `rotate`
  `{"degrees": 45n, "about": [x, y]}` derives a cel by nearest-neighbour
  rotation; the report flags it as interim art.
- `channels`: `id` and `poses`, each naming the cel of every part the
  channel drives (an absent part is hidden in that pose).
- `clips`: `name`, `channel`, `loop`, `frames` of `pose`, `ticks` (1..255),
  `dx`, `dy` (shift of the channel's root parts).
- `draw`, `draw_flip`: front-to-back part order per facing.
- `previews`: `name`, starting `clips` per channel, `ticks`, `facing`
  list, and `events` (`tick` with `play` plus `mode` keep, restart or sync,
  `overlay`, or `enable`).

Validation rejects duplicate ids, unknown parents or sockets, parent cycles,
poses naming parts on another channel, missing cels or sockets, ticks
outside 1..255 and offsets outside s8.

## Processing

Each cel is cut from its source, mapped to the palette (nearest colour for
off-palette pixels), trimmed to its ink and planned into hardware
rectangles with `genesis_sprite_bands.plan_sprite_bands` (H40 line limits,
at most six rectangles per cel). Identical rectangle tile runs are stored
once, so repeated heads or held torsos cost no extra tiles. Patterns are
4bpp native words in SAT column order.

## Report and preview

The report lists bank tiles, unique 8x8 tiles, pattern and estimated table
ROM, per-cel sprites, tiles and columns, per-clip tiles a streamed part
would send, and for each preview and facing the peak sprites, per-line
sprites and tile columns, distinct cel combinations and detached frames.
A child is detached when none of its pixels touches its parent's (8-way).
The preview PNG shows sampled ticks in both facings with the origin and
every socket marked.

`model.py` mirrors the md_multipart.h geometry and tracks. The test
`tools/pipeline/tests/test_multipart.py` compiles a generated header
against an Astral MD checkout (`ASTRAL_MD_ROOT`, default the sibling
D:/Code/astral-md) and checks that C and Python agree on the muzzle in both
facings through a run, recoil overlay and synced aim change.

    cd tools && python -B -m unittest pipeline.tests.test_multipart

Limits: resident banks only (streamed parts use the report's transition
costs and Astral's virtual pool through the consumer's tile callback);
compact and minimal tiers must be authored as parts; no tile flip
deduplication, because a hardware sprite flips as a whole.

## Band occupancy records

`occupancy.py` (Sprint 2.7) computes each cel's contribution to Astral
MD's 8-line band budget (`md_sat_budget.h`). One record serves every
placement.

- **Alignment.** A cel's rectangles start at `y0 + 8k` from its pivot,
  so they share one vertical alignment.
- **Record contents.** The record is `oy` and the rows `R`, then
  `T[0..R-1]` and `E[1..R]`, all u16:
  - `T[j]` is the charge of the rectangles that cover cel row `j`;
  - `E[j]` is the charge of the rectangles whose last row is `j - 1`.
- **Applying a record.** For a cel whose first row is at screen line
  `top`:
  - band `(top >> 3) + j` receives `T[j]` when `top` is a multiple of 8;
  - otherwise it receives `T[j] + E[j]`.
  - This needs no table per alignment and no product across channels:
    a presentation is the sum of its visible cels.
- **Validity.** The record is exact only while the cel is vertically
  unclipped, that is lines 0 to 223, and every rectangle is emitted.
  - Otherwise charge rectangle by rectangle.
  - Facing does not change the record.
- **Deduplication.** Identical records are stored once.
- **Output.** The report's `occupancy` entry gives cels, records, ROM
  bytes and the largest row count.
  - `emit_header(ch, occupancy_tables=True)` adds `{name}_occ`, the
    record stream, and `{name}_cel_occ`, each cel's word offset.
  - The default header is unchanged.
- **Measured size.**

  | Character | Cels | Unique records | ROM |
  |---|---|---|---|
  | Runngun's Joe | 28 | 17 | 272 bytes |
  | Epoch's grunt | 12 | 5 | 92 bytes |

  Both have at most three rows per cel.

No Astral MD runtime reads these tables yet. The 68000 admission census
(astral-md `docs/SPRITE_ADMISSION.md`) prices a group take at about one
scanline per sprite, so per-cel band adds could save only a few lines
per actor. Those few lines must also pay for the validity test and the
fallback. The tables exist so a measured consumer can adopt them
without recompiling the art pipeline.

`tools/pipeline/tests/test_multipart_occupancy.py` checks:

- 400 random cels at every top from -48 to 239 against per-rectangle
  charging;
- overlap, capacity and alignment edges;
- deduplication, report size and an unchanged default header;
- the emitted C tables against `sat_build_band_budget` for every
  unclipped top.
