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
