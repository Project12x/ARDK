# PalettePreviewProof v1

Last updated: 2026-07-22

## Purpose

`PalettePreviewProof` is the exact-byte review sidecar for an immutable
`PalettePlan`. It turns the plan's current assignments and proposed hardware
colors into canonical Genesis palette indices, real 8x8 4bpp tile bytes, a
complete CRAM payload, and a target-color contact sheet. The contact sheet is
decoded from those emitted bytes rather than painted from source RGB pixels.

Generation remains non-mutating. It does not rewrite source art, select an
advisory move, change the plan or approval receipt, emit a tilemap, or claim an
emulator run. A blocked plan cannot produce a proof because it has no legal
15-visible-color palette for at least one bank.

## Command

Validate and print a deterministic report without writing:

```powershell
python tools\preview_palettes.py `
  --palette-plan artifacts\example.palette-plan.json `
  --system-profile profiles\systems\genesis.json `
  --art-direction profiles\games\example_genesis_style.json `
  --scene-manifest profiles\scenes\example_genesis_scene.json `
  --output-prefix artifacts\example
```

Writing requires the explicit switch:

```powershell
python tools\preview_palettes.py `
  --palette-plan artifacts\example.palette-plan.json `
  --system-profile profiles\systems\genesis.json `
  --art-direction profiles\games\example_genesis_style.json `
  --scene-manifest profiles\scenes\example_genesis_scene.json `
  --output-prefix artifacts\example `
  --no-dry-run
```

Existing artifacts are refused unless `--force` is also present. The writer
preflights every bundle path before creating any file and will not replace the
plan, console registry, profiles, scene manifest, or source images even when
forced. Writes stage and flush sibling temporary files, then install each file
with an atomic rename. The four-file bundle is not atomic as a unit: caught
write failures receive best-effort rollback, while process or power loss can
leave a partial bundle. Consumers must load and verify the complete bundle
before use.

The nearest `.ardk.yaml` or `.git` marker remains the default portable project
boundary. `--project-root` overrides it.

## Exact Inputs

The scene consumer accepts the original system profile, art-direction profile,
and scene manifest alongside the plan. It rebuilds a fresh `PalettePlan`,
reloads the source images, and requires the same plan digest before producing
preview bytes. This is deliberate:

- portable plan locators do not promise that an external source is locally
  resolvable;
- the art contract owns the conventional transparency RGB; and
- a source, profile, manifest, capability, assignment, or reduction change must
  require a new plan and proof.

The lower-level API accepts a validated plan plus exact byte bindings for the
`system-profile` source ID and every unique asset `source_id`. It verifies the
byte lengths and SHA-256 values from the plan, derives the conventional
transparency color from the fingerprinted system-profile bytes, loads each
image once, and decodes from those immutable byte strings. Duplicate scene
assignments may share one asset binding while still receiving separate indexed
payload records.

## Fixed Four-File Bundle

For output prefix `artifacts/example`, v1 emits exactly:

- `example.preview-proof.json` — canonical
  `ardk.palette-preview-proof.v1` envelope;
- `example.palette.cram.bin` — all four Genesis CRAM banks, exactly 128
  bytes, big-endian;
- `example.indices.bin` — every assignment's padded 8x8 4bpp tile payload,
  concatenated in scene order; and
- `example.contact-sheet.png` — deterministic RGBA review image decoded from
  the CRAM and index payloads.

The proof records byte length and SHA-256 for the three companion artifacts.
It also records the SHA-256 of the uncompressed contact-sheet RGBA pixels. The
raw hash is the authoritative pixel identity; the PNG hash additionally guards
the delivered file.

## Canonical Palette Indices and CRAM

The current backend is selected only for a `genesis.vdp` capability whose
palette format is `genesis_cram_word`.

For each physical bank:

1. local index 0 is reserved and emits CRAM word `0x0000`;
2. `slots[].proposed_colors` are ordered by native CRAM word, then RGB as an
   explicit final tie-break;
3. those visible colors receive local indices 1 through 15; and
4. all remaining entries emit `0x0000` padding.

The complete file is bank 0 through bank 3, entry 0 through entry 15, with each
16-bit word stored most-significant byte first. Empty banks therefore contain
32 zero bytes.

Visible black illustrates why the index and color value are separate facts.
Its Genesis word is `0x0000`, but an opaque black source pixel receives a
nonzero local index. Only index zero is transparent/layer-through; a zero CRAM
word at index 1 remains an opaque black pixel in the proof.

Index-zero behavior is copied from the assignment's embedded palette access
group. For Genesis sprites it means transparent. For Genesis scroll planes it
means that the layer exposes what is beneath it. The isolated asset preview
represents both with RGBA alpha zero because the current scene manifest does
not describe lower-layer pixels or the VDP backdrop register.

Source alpha below 128 and the art contract's conventional transparency RGB
map to index zero, matching the optimizer. No visible source color may map to
zero.

## Reduction Replay

The proof consumes the baseline plan; it never applies `move_candidates`.
Within each assigned slot it replays the referenced reduction's ordered merge
steps before looking up a palette index. Replay is transitive: after `A -> B`
and `B -> C`, pixels originally snapped to either A or B emit C's index.

Every visible source pixel follows this path:

```text
source RGBA
  -> transparency decision
  -> canonical Genesis CRAM snap
  -> ordered reduction replay for its assigned slot
  -> exact proposed-color index
```

If the result is absent from the slot's proposed colors, generation fails. The
previewer never hides an inconsistent plan by choosing a nearest remaining
color.

## Packed Index Payload

Each assignment is padded independently to a whole number of 8x8 tiles. Tile
order is row-major: all tile columns in the first tile row, then all columns in
the next tile row. Within a tile, rows are top-to-bottom, pixels are
left-to-right, and the left pixel occupies the high nibble. This is real
Genesis 4bpp tile packing:

```text
byte = (left_index << 4) | right_index
```

Right and bottom padding uses index zero. The assignment record stores:

- assignment/source/scene identity;
- slot, bank, and access group;
- original and padded dimensions;
- tile-column and tile-row counts;
- byte offset and length in `indices.bin`;
- a SHA-256 of the cropped, unpacked source-sized indices;
- the exact index histogram; and
- its contact-sheet origin.

The payload is suitable as an exact packed tile stream. It deliberately does
not claim deduplication, a final VRAM address, map words, sprite definitions,
flips, or SGDK resource declarations; those remain exporter responsibilities.

## Proof-bound Genesis plane compaction

`tools.pipeline.genesis_plane` is the first exporter-side consumer. It accepts
a verified preview bundle containing exactly one assignment and emits a
deduplicated Genesis tile bank plus a tightly packed big-endian Plane A/B map
fragment. Exact,
horizontal, vertical, then H+V matches are considered in that fixed order.
The result records the proof digest, assignment digest, source/output hashes,
geometry, CRAM bank, VRAM base tile, priority, and match counts without host
paths or timestamps.

```python
from tools.pipeline import (
    compact_palette_preview_bundle,
    write_genesis_plane_compaction,
)

plane = compact_palette_preview_bundle(
    bundle,
    base_tile=1,
    priority=False,
)
write_genesis_plane_compaction(plane, "artifacts/title")
```

The writer emits `.plane-tiles.bin`, `.plane-map.bin`, and
`.plane-compaction.json`, refuses collisions by default, and stages all three
artifacts before installation. Because Genesis hardware plane rows are 32, 64,
or 128 cells, a 40-cell H40 fragment is not a bulk-uploadable complete plane;
the consumer must copy each row using the selected hardware-plane stride. The
compactor obtains these facts from the canonical console registry and records
the selected containing plane plus source/destination byte strides. It does not
copy CRAM, allocate a VDP plane, or claim runtime/emulator validation.
Multi-assignment compositing remains a separate scene-export problem.

## Contact Sheet

Assignments appear once each in scene-index order in a vertical contact sheet.
Original dimensions are preserved. Padding tiles do not enlarge the visible
rectangle. A fixed transparent gutter separates assignments; the proof records
the sheet dimensions, gutter policy, every placement, and the raw RGBA hash.
There are no labels, fonts, scaling, timestamps, or inferred positions.

`max_simultaneous` affects palette-reduction cost, not contact-sheet
duplication. Because the current manifest has no object coordinates, scroll,
priority, or compositing state, this artifact is an assignment contact sheet,
not a claim about the final scene layout.

The generator constructs it only by unpacking `indices.bin`, decoding
`palette.cram.bin`, cropping each assignment to its original dimensions, and
placing the resulting RGBA pixels. It reopens the encoded PNG and verifies that
its raw pixels still match the recorded hash.

## Canonical Proof Envelope

The envelope follows the same strict pattern as PalettePlan:

```json
{
  "schema": "ardk.palette-preview-proof.v1",
  "digest": {
    "algorithm": "sha256",
    "value": "<SHA-256 of the canonical proof body>"
  },
  "proof": {}
}
```

The body has exact top-level fields:

- `generator` — component, version, algorithm, and reference reuse mode;
- `bindings` — PalettePlan schema/digest and selected-context digest;
- `target` — target, display-domain, mode, access-group, and palette-format
  identity;
- `palette_indices` — the explicit reserved, visible, and padding entries;
- `assignments` — ordered payload slices and contact placement;
- `contact_sheet` — deterministic layout and raw-pixel identity;
- `artifacts` — companion byte lengths and SHA-256 values; and
- `application` — preview-only, not applied, still approval-gated.

`bindings` contains `plan_schema`, `plan_sha256`,
`selected_context_sha256`, and the plan's ordered `sources` fingerprint
records. `target` records the target/domain/mode/palette-format IDs; tile width,
height, format, and bytes per tile; palette-bank/color/CRAM sizes; transparent
index; and the exact selected access-group records.

`palette_indices` contains one bank record with `slot_id`, `bank_index`, and 16
ordered `entries`. Each entry carries `index`, `state`, RGB, and native format +
value. State is exactly `reserved-index-zero`, `proposed-color`, or `unused`.
Every assignment histogram contains all 16 `{index, pixels}` records, including
zero-count indices, so consumers do not infer missing entries.

`contact_sheet` contains `layout`, dimensions, transparent gutter size, pixel
format, index-zero RGBA, raw byte length, and raw RGBA SHA-256. `artifacts`
contains `cram`, `indices`, and `preview` records with fixed suffix, format,
byte length, and SHA-256. `application` explicitly records preview-only state,
whether source art was mutated, whether approval was required for generation,
whether approval is included, and whether move candidates were applied.
`application.state` is exactly `proof-only`. The four Boolean answers remain
false: no mutation, no approval requirement for generation, no included
approval, and no move application.

Canonical JSON uses sorted object keys, ASCII escaping, finite standard-JSON
numbers, LF line endings, and one final newline. The digest envelope is
excluded from its own hash. The object is deeply immutable and rejects unknown
fields, duplicate JSON keys, non-standard numbers, digest tampering, stale
plan identity, invalid indices, inconsistent offsets, malformed CRAM entries,
and artifact hash mismatches.

Proof JSON alone demonstrates the identities that were generated; application
must validate the supplied artifact bytes as well. A caller must not accept a
bare sidecar after the companion payload has changed.

## Approval and Application Boundary

Preview generation does not require approval. A reviewer may generate and
inspect the preview before deciding. Approval and preview proof remain separate
immutable sidecars that independently reference the same plan digest.

```python
from tools.pipeline import (
    PalettePlan,
    PalettePlanApproval,
    preview_palette_scene,
    require_approved_palette_preview_scene,
)

plan = PalettePlan.load("artifacts/example.palette-plan.json")
bundle = preview_palette_scene(
    plan,
    "profiles/systems/genesis.json",
    "profiles/games/example_genesis_style.json",
    "profiles/scenes/example_genesis_scene.json",
)
approval = PalettePlanApproval.approve(
    plan,
    reviewed_by="art-director",
)
require_approved_palette_preview_scene(
    plan,
    approval,
    bundle,
    "profiles/systems/genesis.json",
    "profiles/games/example_genesis_style.json",
    "profiles/scenes/example_genesis_scene.json",
)
```

This gate verifies that the plan is not blocked, the receipt is approved and
matches the plan, the plan's selected capability still matches ARDK's active
console registry, the proof matches the same plan and selected capability, the
in-memory CRAM, indices, and PNG match their proof hashes, and a fresh replay
from the exact fingerprinted inputs produces the identical bundle. That final
step rejects a self-consistent but substituted contact sheet; unkeyed artifact
hashes alone are only integrity checks. The gate does not authenticate the
reviewer or claim emulator validation. Export and recolor consumers must use
this combined gate rather than approval alone.

The immutable plan continues to say `indexed_preview_required: true`; the
matching sidecar satisfies that requirement for a consumer without rewriting
the reviewed plan.

## Sega CD and 32X

- Sega CD target `genesis+sega_cd` uses the inherited `genesis.vdp` display
  domain and therefore the same CRAM/index rules.
- `genesis+sega_32x` and `genesis+sega_cd+sega_32x` are accepted only when the
  plan explicitly selects `genesis.vdp`. Given identical assignments and
  colors, the payload bytes are composition-neutral even though each proof
  retains its distinct target and plan identity.
- `sega_32x.framebuffer` is not a Genesis CRAM target. Its indexed8/RLE and
  direct RGB555 modes require a separate proof backend, including their own
  through-bit and overlay semantics.

The generic sidecar name and explicit target/format IDs allow later backends to
reuse the integrity and approval boundary without pretending every console has
four 16-color banks or index-zero transparency.

## Current Boundaries

PalettePreviewProof v1 does not:

- select or combine advisory cross-slot moves;
- recolor or overwrite source images;
- itself emit maps, SAT records, VRAM allocation, SGDK resources, or a ROM/disc
  image (the optional proof-bound Genesis compactor emits one plane map);
- compose a positioned scene or simulate VDP priority, scrolling,
  shadow/highlight, raster palette changes, or the 32X overlay; or
- replace emulator screenshots and real-hardware validation.

The first application slice is now built:
`ardk.genesis-palette-deployment.v1` gates on the matching
`(plan, approval, preview bundle)` tuple and exports complete CRAM plus
occupied-bank residency ranges. Its downstream deployment analysis decodes the
proved CRAM through the exact normal, shadow, and highlight DAC curves without
claiming positioned-scene simulation or enabling the hardware mode. Recolor
integration, additional exporters, and project/multi-scene palette policy
remain.

## Reference-Code-First Record

The schema and approval boundary are ARDK-native. Reuse mode is
**pattern-only**; no upstream source was copied.

- Optiroc/SuperFamiconv, commit
  `d903daf1b74c9ec6db7949fe62af2f0b58bdc23b`, MIT. Inspected
  `src/Image.cpp`, `src/Palette.cpp`, `src/Palette.h`, and `src/Tiles.cpp` for
  explicit palette-index assignment, transparent index handling, 4bpp tile
  packing, and palette-to-tile handoff. Its MD low-nibble/native-palette byte
  conventions are not used as Genesis goldens here; SGDK and ARDK's existing
  exact scene primitives determine the emitted byte order.
- Stephane-D/SGDK, commit
  `9c26b394f100744814863e44ecf8ec065aafb279`, MIT. Inspected
  `tools/commons/src/sgdk/tool/ImageUtil.java`,
  `tools/rescomp/src/sgdk/rescomp/type/Tile.java`,
  `tools/rescomp/src/sgdk/rescomp/resource/Tileset.java`,
  `tools/rescomp/src/sgdk/rescomp/resource/Palette.java`, and `inc/pal.h` for
  Genesis high-nibble-left tile payload conventions and CRAM-oriented resource
  flow. Also inspected `inc/vdp.h`, `src/vdp.c`, `inc/vdp_tile.h`, and
  `src/vdp_tile.c` facts-only for legal plane geometries and rectangular
  source/destination row-stride behavior.

ARDK directly reuses its own public `pack_genesis_tile`,
`decode_genesis_tile`, and `decode_genesis_cram_word` primitives from
`tools/pipeline/snes_genesis_scene.py`. Preview generation adds stricter
source-plan binding and multi-file overwrite protection rather than reusing
that converter's bundle writer.

Full notices and the inspected-file inventory are in
[`THIRD_PARTY_LICENSES.md`](../THIRD_PARTY_LICENSES.md).

## Related Documents

- [PalettePlan v1](PALETTE_PLAN_V1.md)
- [Palette Reduction Proposals](PALETTE_REDUCTION_PROPOSALS.md)
- [Console Capability Registry](CONSOLE_CAPABILITY_REGISTRY.md)
- [SNES-to-Genesis Scene Bundles](SNES_GENESIS_SCENES.md)
- [Genesis Palette Deployment v1](GENESIS_PALETTE_DEPLOYMENT_V1.md)
