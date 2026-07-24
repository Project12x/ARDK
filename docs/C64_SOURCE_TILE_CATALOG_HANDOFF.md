# Handoff — source-pinned C64 background catalog

**Status:** planned follow-up; research complete, no implementation started

**Prepared:** 2026-07-24

**Repository:** `D:\Code\RetroDev\ardk`
**Scope:** reusable ARDK capability; no Zelda data, ROM, disassembly, or generated
game assets belong in this repository

## Objective

Add a generic, source-pinned frontend for NES-style indexed background tiles that
feeds ARDK's existing C64 role-aware tile-LUT compiler. The frontend must make
the original indexed pixel data the mandatory reference candidate while allowing
an explicitly approved, constrained C64-native adaptation when target hardware
loss makes one necessary.

This is not a new C64 renderer, a Zelda converter, or a PC Engine change.

```text
raw indexed source tiles + source palette/attribute meaning
  -> mandatory faithful candidate
  -> optional constrained adaptation candidates
  -> explicit selection/approval record
  -> existing C64 tile-LUT compiler
  -> C64 charset + fixed-stride lookup tables + sidecar provenance
```

## Worktree and coordination boundary

At handoff preparation, the active branch was `codex/palette-plan-v1` at
`89d98ec`. That branch now also contains the independently developed PC Engine
capability line (`25c0161` through `89d98ec`). Start by checking the live branch,
worktree, and recent history; do not assume these identifiers remain current.

```powershell
git status --short
git branch --show-current
git log --oneline -12
```

The PC Engine work owns its `pce_*` codecs, screen optimizer/exporter, pipeline
configuration, and CLI integration. Do not refactor or fold this C64 work into
those files. If an eventual common asset/provenance abstraction would touch a
PC Engine-owned file, stop and coordinate after that line is clean and reviewed.

Use focused local commits. Do not push, rewrite history, delete worktrees, or
put private game material in Git.

## Existing reusable implementation

The correct target ABI already exists and must remain the sole C64 runtime
compiler:

- `tools/pipeline/c64_tile_lut.py`
  - `C64TileLutKey(profile_id, attribute_role, tile_id)` is the target key.
  - `build_c64_tile_lut()` emits one 2 KiB VIC-II charset, character/color/
    validity LUTs, a profile table, and deterministic metadata.
  - It fixes target entries at `profile x attribute-role x tile-ID`, globally
    deduplicates packed characters, and fails above 256 characters.
- `tools/pipeline/c64_screen_bakeoff.py`
  - supplies legal role-aware VIC-II packing, neutral/per-role fidelity, split
    pair counts, forced-local-color records, and deterministic previews.
- `tools/pipeline/c64_layered_sprite.py`
  - supplies exact NES 2bpp decoding and PPU-ID normalization; its hash-pinned,
    strict-manifest, dry-run-first pattern is the provenance model to adapt.
- `tools/convert_c64_role_screen.py` and `tools/convert_nes_c64_sprites.py`
  - are behavioral examples for an opt-in target bakeoff and strict source input
    respectively.

Do **not** extend `C64Config.generate_tile_data()` for this work: it packs C64
sprites, not background characters. Do **not** route the first C64 slice through
`art_optimizer.py`; its scene abstraction is useful, but its palette snap path
is Genesis-specific and would give false C64 advice.

## Required design

### 1. Keep source logic and source pixels separate

The catalog consumes an authorized tile extract plus generic metadata. It must
not understand a game's room IDs, maps, scripts, or gameplay rules. A consumer
may provide a source tile ID, palette/attribute role, profile, and source tile
selection record; ARDK must not infer game behavior from those values.

The first supported source format should be raw NES 2bpp tiles, reusing
`decode_nes_2bpp_tiles()` and `normalize_nes_ppu_tile_ids()` unchanged. The
caller supplies the source palette/semantic-role resolution needed to construct
the existing RGB tile plus 8-bit role-map inputs.

### 2. Make a faithful source-derived candidate mandatory

Every required `(profile_id, attribute_role, tile_id)` key begins with a
`faithful-indexed` candidate decoded directly from the pinned source bytes. It
is a reference and a visual control, not a promise that the VIC-II output is
pixel-for-pixel identical to NES CHR.

When its source hashes and manifest validate, `faithful-indexed` is the
initially selected candidate. It needs no separate art-approval receipt: this
keeps a deterministic, source-faithful catalog path unblocked. Any later
selection that replaces it is a substitution and needs the explicit approval
described below.

The catalog then calls the existing C64 role-aware packer. It must report the
same hardware losses already modeled by ARDK: color/role error, split-pair
loss, per-role error, character count, and full profile/scene-union pressure.

### 3. Support adaptation without silently replacing source art

An optional `constrained-substitution` candidate may use a hand-authored,
algorithmically recomposed, or model-assisted raster. It is allowed only when
it retains the same runtime key and declares all of the following:

- canonical source tile/extract SHA-256 and source palette/role interpretation;
- candidate raster SHA-256 and dimensions;
- an exactly 8x8 canonical semantic role map and its SHA-256. The faithful
  candidate preserves the supplied source role map. A substitution inherits
  that map unless a separately declared and approved semantic-role change is
  present; it may never infer or silently alter roles;
- transformation/constraint configuration hash;
- provider/model/prompt/seed metadata when a model is involved, if available;
- an explicit approval state and approval-record digest.

Metrics may rank or explain candidates; they must never select a substitute
automatically. A normal deterministic build verifies an already-approved raster
by hash and does not call a model or a network service. The faithful candidate
is never deleted from the catalog or comparison report.

### 4. Preserve the stable target ABI

Do not change the `ardk.c64-role-tile-lut.v1` binary layout for this first
slice. The catalog emits an additional path-free, canonical provenance/candidate
sidecar, then passes the selected ordinary `C64TileLutSample` values into
`build_c64_tile_lut()` unchanged. This lets existing C64 consumers continue to
read the same charset/LUT/profile bytes.

## Proposed implementation slices

### A. Deterministic source catalog — first implementation

Add only the following generic C64 files:

- `tools/pipeline/c64_source_tile_catalog.py`
- `tools/convert_nes_c64_background.py`
- `tools/pipeline/tests/test_c64_source_tile_catalog.py`
- `docs/C64_SOURCE_TILE_CATALOG.md`

Export a small public API from `tools/pipeline/__init__.py` only if that is the
established public-API convention at implementation time. Keep the CLI dry-run
by default and require an explicit output flag for writes.

Its manifest should bind:

- source format, raw extract SHA-256, and PPU pattern base;
- palette/semantic-role interpretation per source visual profile and attribute
  role, including the canonical 8x8 role-map bytes and digest;
- the required fixed-stride runtime keys;
- source observation/family records as opaque fingerprints, not maps or rooms;
- candidate definitions and a selection/approval receipt;
- capacity policy for a 256-character VIC-II charset.

Use synthetic 2bpp fixtures in ARDK tests. Private consumer inputs stay in the
consumer's ignored local directory.

### B. Scene/family candidate planning

Once the source catalog is proven, add a scene/family report that evaluates the
visible-together key union before committing to one C64 visual profile. It must
show direct and role-aware candidates side by side, report global-color and
character pressure, and produce immutable contact-sheet inputs. It must not
bake a room-specific C64 screen or change a source map.

### C. Optional constrained adaptation producer

Only after A and B have produced evidence of an actual target loss, add an
opt-in proposal producer around existing image-generation/resizing facilities.
It produces unapproved candidates only. Approval, reproducibility metadata,
and source comparison remain catalog responsibilities. This phase is not a
prerequisite for source-derived C64 output.

### D. Consumer cartridge catalog

ARDK should emit target-native, bank-neutral profile packages plus size/hash
records. Each C64 game owns its own EasyFlash placement, bank-switch timing,
and VIC-RAM staging. ARDK must not encode a project's cartridge address map.

## Test and acceptance contract

Reuse the existing C64 tile-LUT, role-screen, and layered-sprite tests. Add
focused synthetic coverage for:

1. low-then-high NES 2bpp decoding and PPU base normalization through the new
   catalog path;
2. raw-source hash mismatch rejection;
3. deterministic ordering and path-free catalog/sidecar output;
4. mandatory faithful candidate presence;
5. `faithful-indexed` selected by default after a valid source-hash check;
6. rejection of a malformed, mismatched, or undeclared 8x8 role map;
7. rejection of selected substitutions lacking explicit approval, including a
   substitution that changes the faithful candidate's role map;
8. preservation of the fixed `(profile, role, tile)` ABI;
9. direct candidate and selected candidate comparisons against the original
   source reference;
10. clean failure when the scene/profile union exceeds 256 characters;
11. no network/model invocation in the ordinary deterministic test suite.

Before each commit, run the narrow new tests plus the existing C64 tile-LUT,
role-screen, and layered-sprite suites. Update the new durable document and
`CHANGELOG.md` with the exact command/results. Commit only code, tests, and
synthetic fixtures; never raw game art or generated consumer assets.

## Consumer handoff

The Zelda C64 consumer currently owns a generic source-to-VIC-II terminal. It
will eventually supply ignored completed-source records and raw authorized
inputs to this catalog, then consume the selected existing LUT bundle. Its
runtime key must remain source visual profile + original attribute role + source
tile ID; it must never become a room-ID lookup.

The related playable-loop work is documented separately in
`D:\Code\RetroDev\zelda-c64-cleanroom\docs\SOURCE_OWNED_PLAYABLE_LOOP_HANDOFF.md`.
Do not wait for optional substituted art before progressing the source-owned
gameplay bridge; regenerate visual packages only after the generic ARDK catalog
has passed its own tests and explicit review.
