# Changelog

## [Unreleased]

- Compile named pad bindings into Astral MD action macros so games can remap controls without duplicating edge detection. Invalid masks, duplicate IDs and malformed documents fail before header output.

- Declare the existing schedule compiler as ardk/encounter for project inspection. Games can identify this offline dependency independently of the runtime.

- Compile ordered Astral encounter rows into a static MD table. Reject invalid tick windows and descending start times before writing so simultaneous encounters retain the author's order and malformed edits leave the last header intact.

- Open the selected Tiled actor in a native contact editor. Drag boxes or the attachment, check entry bits and holds, and compare proposed motion with saved coordinates in Production Suite before committing to a rebuild.

- Load a captured sprite table in the assembly editor. Moving a pose over a crowded scanline now exposes combined H40 pressure and the first overloaded line.

- Compile contact geometry, attachment offsets and entry events together so pose timing edits cannot leave collision windows on the old clock. This optional build step leaves the existing animation tree ABI intact.

- Add indexed Aseprite edits, pose splits and named attachment authoring. Preserving entry cues avoids repeated gameplay signals on a split hold. The assembly preview updates H40 estimates while scrubbing and Studio can show the same per-exposure costs. Pin the offline tools and move the default review to Godot 4.8 stable.

- Bring assembled actors into Production Suite and read Director timing back as a separate ARDK candidate. A fixed pivot keeps body motion visible and equal state lengths protect action cadence. The ROM exporter and player ABI are unchanged.

- Preview multipart actors with their native indexed art, facing, offsets and cue windows. A private local picker switches games without bundling their art in ARDK or changing the exported animation document.

- Edit named entry pulses, frame windows and resolved pose assignments in the browser. A short history keeps single-tick events readable at full playback speed.

- Compile optional named cues, frame windows and pose-entry masks. Missing state windows default to zero. Existing graph event bytes are preserved.

- Point origin can follow a second track. This previews attachments relative to an animated body without baking movement into both tracks.

- Added a transition map that follows playback and links inherited conditions to their source rules. Uses the preview player's priority order.

- Added eight-direction attachment previews. Missing tracks stay neutral during playback so another point cannot silently take over between clips.

- Preview transitions, interruptions and one-shot event timing with live flags or named input sequences before exporting. Existing documents without sequences still support manual inputs.

- Added a local timeline editor for existing game animation JSON. Frame changes preserve offset track alignment and downloads keep original simple JSON filenames.

- Added optional animation frame offset tracks. A reused pose can now carry different offsets on each appearance without encoding height in its index.

- Added optional whole-cel selection for independent facing, action and movement phase. Changing action no longer requires a separate gait clock.

- Added optional animation tree export for Astral MD. Reuse existing AnimationFSM definitions with per-frame events and inherited interrupts while keeping the SGDK generator unchanged.

- `pack_bank` and `emit_bank` can now reorder the tile dictionary for a supplied two-page animation route. Frequent pairs of changed tiles can share an Astral MD transfer when their sources are adjacent. The compiler keeps first-use order unless it counts fewer runs at the requested burst limit. The courier patrol example saved 754 of 10,284 runs with identical storage and tile traffic. Defaults and raw output stay unchanged. See [STATE.md](STATE.md) for the route assumptions and host checks.

- Multipart band occupancy records (`tools/pipeline/multipart/occupancy.py`, Sprint 2.7). Each cel gets one deduplicated record of its 8-line band charges for Astral MD's `md_sat_budget.h`, valid at all eight vertical alignments, because a cel's rectangles share one alignment. The report adds an `occupancy` summary, and `emit_header(..., occupancy_tables=True)` emits the tables; the default header is byte-identical. Why: the census named per-pose band occupancy as ARDK's part of sprite admission. Measured: Joe has 28 cels in 17 records (272 bytes) and the grunt 12 cels in 5 records (92 bytes). No runtime consumer yet, because the 68000 census bounds the gain to a few scanlines per actor (docs/GENESIS_MULTIPART.md). Tests compare records with per-rectangle charging in Python and the emitted C tables with `sat_build_band_budget`.

- Multipart previews: the detached-part check now passes a part that touches its parent or any other visible part. Root cause: Runngun's Joe cape hangs below the torso and touches the legs in idle frames, so the parent-only check flagged attached art as detached. A part that touches nothing visible is still reported (0d29ed0).

- Add tools/pipeline/multipart: compiles a JSON multipart character description (parts, parents and sockets, cels cut from PNG or Aseprite layers, channel poses, clips, draw orders, previews) into Astral MD md_multipart.h tables, a budget report and a preview PNG. It reuses plan_sprite_bands for H40-legal rectangles, shares identical tile runs, validates cycles and references, flags detached parts and derived (rotated) art, and estimates streamed transition costs. A binary Aseprite reader exposes per-layer cels so separately drawn layers (a cape) become independent parts. Why: goals 8, 14 and 25 need independently animated parts, and ARDK had flat whole-frame packers only. model.py mirrors the runtime geometry; the test compiles a generated header against Astral MD and requires C and Python to agree on anchors in both facings. See docs/GENESIS_MULTIPART.md.

- emit_bank(raw=True) stores each canonical pose contiguously instead of the tile dictionary and emits the five-field descriptor that md_virtual_bank.h reads as raw. Any transition then uploads as one span. Why: the Epoch two-clock probe measured 8 to 10 scanlines of 68000 time per DMA command but about half a line per tile; the sludge sequence drops from 53 runs (125 tiles) to 24 single spans (176 tiles) for 8448 more ROM bytes (12288 raw against a 3840-byte dictionary). The header reports both totals so a consumer can choose. Default output is unchanged.

- genesis_virtual_bank.emit_bank takes optional canonical, holds and successors keywords. canonical stores each distinct frame once behind a logical-to-dictionary map, so equal-pixel poses cannot occupy separate pages and the index table shrinks; holds and successors give md_anim_sched.h per-pose durations and next poses for lookahead. When any option is used the header ends with the selective transfer total along the animated sequence against full-page replacement. Why: JazzMD hand-wrote its canonical crawler map and every consumer hard-codes its successor and timing. Default output is byte-identical (checked against the Epoch sludge header). No transition table is emitted; tools/test_genesis_virtual_bank.py covers round trip, rejection, defaults, canonical maps, metadata validation and run counting.

- Virtual sprite banks use lossless dictionary indices and two native pages. Only changed tile runs transfer after warmup. The host owns DMA admission, retirement and SAT publication.

- Keep the full padded footprint of indexed sprite page variants for hot swaps without moving their anchor or changing the native tile stride.

- When both banks exceed the tile budget, try splitting an outer column
  at transparent trailing padding. Both layouts can then use just the
  compact patterns. The extra entries must fit the H40 reserve.

- Added lossless multi-layout sprite compilation. The normal and
  entry-limited alternatives use the same animation timing and can
  share whole native tile runs within one address space.

- Partition each textured mesh view into native patterns common to all
  material pages and live UV tiles. Stable patterns cost half the ROM
  and skip the texture gather.

- Pack projected texture coordinates into reusable 4bpp pixel-pair dictionaries. The consumer can change materials without duplicating view geometry.

- Added clockwise beacon and widening searchlight footprints using the same indexed relief and projected occluders as linear sweeps.

- Genesis material lighting isolates stationary cells from deduplicated
  peers and generates reversible local pattern sweeps with height-projected
  blockers. Existing animation clips need no new data when omitted.

- Genesis refraction now compiles indexed displacement fields to tile
  references and packed 4bpp exceptions. Whole-tile moves reuse existing
  map words. The radial lens ends with an exact identity step.

- Added `pack_plane_animation` beside the Genesis sprite packer. Large
  indexed clips can reuse flipped and common patterns, emit independent
  row patches and budget two streaming pages before shipping to a game.

- **Added `tools/importers/cps3_cells.py`: CPS3 16x16 cell import for the 32X sprite v2
  backend.** It splits decoded indexed cells into four 8x8 tiles and lets
  `pipeline/native32x` serialize the atlas, records and frame table, with a hash-pinned
  `ardk.cps3.cells.v1` input manifest and synthetic tests. Zoom stays a consumer decision.

- Pack indexed animation into a shared Genesis resident pattern bank. The exporter chooses per-pose sprite geometry under the reserved H40 budget, reuses identical column-major runs across frames, and reports the fetch peaks and selected layouts. This lets animated scene pieces change shape or move without paying for their shared bounding rectangle every frame.

- Genesis native sprite export can crop an indexed clip to one pixel-aligned hardware sprite. It returns a shared pixel origin and tile dimensions with repacked column-major words, so transparent padding can cost fewer SAT columns while preserving animation anchors and palette indices.

- Shared Genesis backdrop composition now overlays packed 4bpp tile banks with transparent zero per pixel. Breakwater, the Epoch tower approach, and Runngun's camera-locked landmark use the same operation and reproduce their existing native assets.

- Genesis H40 tilt export compiles clockwise, pivot-relative poses to signed per-line H-scroll and two-cell V-scroll offsets. Native presenters can reuse the tracks for mounted scenery while budgeting their own VRAM and VSRAM commands.

- Genesis clip export can now fit animated actors to a specified SAT entry and scanline budget. It chooses band heights and horizontal splits jointly across the clip, preserving every occupied tile.

- Pose banks can trim transparent tile columns per hardware sprite while keeping one set of SAT rectangles across every pose. This reduces fetched columns where the shared silhouette permits it.

- The Genesis sprite-band packer divides an indexed native frame into independently selectable hardware sprites. It preserves the original tile count and palette. Runngun uses it for the grounded Blaster Joe poses.

- Indexed sprite matte removal works within each authored frame, preserving palette slots, enclosed shadows and a one-pixel contact outline. Epoch uses it for eight directional player poses.

- **Added `pipeline/palette_detail.py`: detail-preserving palette tools for
  low-bit-depth targets.** Nearest-level quantisation sends distinct shades
  of one palette ramp to the same target colour (in the zelda3-sega Mega
  Drive port a tree canopy's two greens became one 9-bit colour, flattening
  every tree), and per-scene palette planners then trade shading for hue
  accuracy. `split_ramp_collisions` splits colliding ramp neighbours by
  moving one to its next candidate that collides with no neighbour and keeps
  their light/dark order, preferring lightness steps over hue shifts; the
  table is global per source word so shared colours stay shared.
  `port_distance` and `hue_drift` are the planning metric and the
  wrong-material test (pink shown teal, brown shown green); `shades_merged`
  counts lost detail; `choose_spare_words` is k-medoids over the unlocked
  entries of one palette line; `remap_tile_pixels` re-points 4bpp tiles in a
  sheet copy. The caller supplies the colour model and level grid, so the
  rules are target-independent. Six tests in
  `tools/pipeline/tests/test_palette_detail.py`.

- Added an experimental 32X room-bundle converter that folds palette indices
  into tiles offline and emits native descriptor and layer-handle tables,
  reducing the data work required on the target. Dynamic room selection and
  game-specific extraction remain the consuming port's responsibility.

- Added an experimental 32X indexed sprite bundle exporter with explicit frame
  and tile records, so ports can prepare ordered framebuffer-ready asset data
  offline instead of converting it during gameplay. The backend accepts normalized
  atlases; game-specific extraction and runtime integration remain separate.

- **Added `apply_snes_index_remap` to `pipeline/snes_genesis_scene.py`**, the
  tile-side half of the palette bake. `bake_snes_palette_set` already returned
  per-line pixel-index remappings; nothing applied them. A Genesis CRAM line
  holds sixteen entries and a tilemap or sprite entry selects one of four lines
  with two bits, so when a scene references more SNES lines than the machine has
  -- ten and twelve in the cases driving this -- several source lines share one
  target line and each gets its own positions within it. Those two palette bits
  choose *which* line and cannot renumber indices *inside* one, so sharing only
  works if the tile pixels are rewritten into the shared space at build time.
  That is this function, and without it the bake's remap tables were unusable.
  Index 0 is held fixed because it is the transparent entry on both machines and
  moving it turns transparent pixels opaque; distinct source indices are allowed
  to collapse onto one position, because that is exactly what sharing a line
  means when two source colours quantize alike, and the bake already reports the
  substitution error it introduces rather than dropping a line. Ten tests in
  `tools/pipeline/tests/test_snes_index_remap.py` cover identity, a real remap
  row from a measured title bake, deliberate collapsing, transparency, the four
  validation refusals, and that remapped pixels still pack as a 32-byte tile.

- **Added `pipeline/snes_palette_bake.py`**, which collapses a SNES scene's
  referenced palette lines onto the Genesis's four CRAM lines at build time.
  A SNES mode-1 frame can reference up to sixteen 16-colour lines and the
  Genesis has four, so a port that keeps SNES palette semantics has to choose
  four per frame at runtime and drop the rest -- correct artwork in wrong
  colours, and no scheduling fixes it, because ten lines do not fit in four on
  any schedule. A Genesis game does not have the problem because its art was
  authored against four palettes; this performs that authoring mechanically.
  `bake_snes_palette_set` merges lines whose quantized colours overlap (5 bits
  per channel becoming 3 already merges many), runs those free merges to
  exhaustion so spare slots stay free, and returns per-line pixel-index
  remappings so tiles converted by `snes_genesis_scene` can be re-indexed onto
  the merged palette. Every referenced line is placed; when a forced merge
  cannot be exact the result reports the substitution error per line and in
  total rather than dropping a line silently. Colour conversion delegates to
  `snes_bgr555_to_genesis_word` so the bake cannot drift from the converter
  that produced the tiles. The bake is a function of the *set* of referenced
  lines, not the order a scan discovered them in, so two builds of one scene
  cannot disagree. Eight tests in
  `tools/pipeline/tests/test_snes_palette_bake.py`; they are plain
  `unittest.TestCase` so they run with or without pytest.

- **Added `encode_multicolor_sprite` / `decode_multicolor_sprite` to
  `pipeline/c64_export.py`**, closing a gap in the VIC-II sprite surface:
  `encode_hires_sprite` and `encode_multicolor_character` both existed, and
  `C64SpriteMulticolorCode` already named the multicolour sprite bit pairs
  (transparent / `$D025` / `$D027 + index` / `$D026`), but there was no way to
  emit a multicolour sprite. A multicolour sprite row carries twelve two-bit
  logical pixels in the same three bytes a hires row uses for twenty-four
  one-bit pixels, so the new `C64_SPRITE_MULTICOLOR_WIDTH = 12` sits beside the
  existing `C64_SPRITE_WIDTH = 24` rather than replacing it; both still produce a
  complete 64-byte pointer block with a zero padding byte. Packing matches
  `encode_multicolor_character` (leftmost logical pixel in bits 7-6) so the
  character and sprite encoders stay consistent, and `decode_multicolor_sprite`
  validates the padding byte and round-trips. Eight tests in
  `tools/pipeline/tests/test_c64_backend.py` cover bit placement, the row
  boundary at the twelfth pixel, block padding, round-trip, and rejection of
  wrong pixel counts, out-of-range codes and non-zero padding.

  Motivation: a consumer needs multicolour *actors*, where one sprite carrying
  three colours at half horizontal resolution is preferable to two overlaid
  sprites carrying one colour at full resolution plus three at half. The
  existing `optimize_c64_multicolor_screen` already solves the equivalent
  palette-fitting problem for character screens (exhaustive background and
  shared-pair selection, per-cell local colour by CIE Lab distance, then
  least-error bitpair assignment); a sprite-geometry analogue is the natural
  next step and now has an encoder to target.

- **Closed out six of the seven hand-rolled colour-conversion call sites
  the Genesis entry below flagged as an unfixed follow-up**, across six
  files: `platforms.py` (SNES/GBC/GBA), `tools/configs/snes_config.py`
  (SNES), `palette_converter.py` (SNES, and a separate Genesis bug),
  `cross_platform.py` (Genesis/SMS/Game Gear/GBC, spanning bit depths 2
  through 5 in one function pair), `palette_manager.py` (Genesis export),
  and `genesis_export.py`'s `export_cram_palette` (Genesis export, found
  by an adversarial review of this same change -- a live, documented,
  publicly-exported function reachable from `export_vdp_ready_sprite` and
  re-exported in `pipeline/__init__.py`'s `__all__`, carrying the exact
  same bug as `palette_manager.py`'s but in a different file, with no
  existing test coverage) -- all now delegate to `pipeline.color_grid`'s
  `channel_levels(bits)`/`quantize_channel(value, bits)` instead of
  hand-rolled shift/truncation formulas. Three distinct wrong-colour bug
  shapes were involved:
  - **Truncating-expand + floored-select (5-bit SNES/GBC/GBA family, the
    same shape as the original PCE/Genesis bug at a different bit depth).**
    `platforms.py`'s `SNESConfig._rgb_to_snes`/`_snes_to_rgb`,
    `GameBoyColorConfig._gbc_to_rgb`, and `GBAConfig._gba_to_rgb` decoded
    with a truncating `index << 3` expansion that undershoots every
    non-zero level (index 31 reconstructed to 248, not the true 255);
    `_rgb_to_snes`'s encode direction had the mirror bug, a floored
    `value >> 3` index instead of nearest-level quantization (r=30 floored
    to index 3/level 25, but 30 is actually nearer index 4/level 33).
    `tools/configs/snes_config.py`'s `snes_rgb_to_cgram`/`cgram_to_rgb`
    carried an independent copy of the identical `(value >> 3) & 0x1F` /
    `index * 8` pair (200 floor-divides to index 25/level 206, but is
    nearer index 24/level 197) -- fixed via a new `_snes_channel_index()`
    helper that quantizes then looks the snapped level back up in
    `channel_levels(5)`. `palette_converter.py`'s `_rgb_to_snes`/
    `_rgb_to_snes_raw`/`snes_raw_to_rgb` were a third independent copy of
    the same formula (white round-tripped to 248, not 255) -- three
    separate implementations of the same wrong formula, now one.
  - **Shift-then-multiply (`palette_converter.py`'s Genesis converter
    only) -- the *separate* Genesis bug the entry below explicitly flagged
    as distinct from the floor-division one it fixed.**
    `_rgb_to_genesis`/`_rgb_to_genesis_raw`/`genesis_raw_to_rgb` used
    `(value >> 5) * 36`; the previous entry's own repro (`PaletteConverter()
    .convert(..., PaletteFormat.GENESIS_9BIT)` turning pure white into
    `(252, 252, 252)`) is now `(255, 255, 255)`.
  - **Mask-truncation (`cross_platform.py`, four platforms in one function
    pair) -- a coarser flavour that zeroes low bits (`(v >> N) << N`)
    instead of attempting to spread across 0-255 at all.**
    `_quantize_color` and `_encode_palette` each hand-rolled this per
    `color_format`, for Genesis (`bgr333`, 3-bit), Master System
    (`rgb222`, 2-bit), Game Gear (`rgb444`, 4-bit), and GBC (`rgb555`,
    5-bit); the old formula's max representable value for a 3-bit channel
    was 224, not 255. A new `_channel_index()` static helper wraps the
    `quantize_channel` + `channel_levels` lookup for `_encode_palette`'s
    packed-index output; `_quantize_color` calls `quantize_channel`
    directly since it returns RGB bytes, not packed indices.
  - **Raw truncating shift (`palette_manager.py`'s `export_c_header` and
    `genesis_export.py`'s `export_cram_palette`, Genesis only) -- no
    rounding step at all, in either direction.**
    `(channel >> 5) & 0x7` always floors, so a channel value in the *top*
    half of a step got rounded the wrong way too, not just the bottom
    (e.g. g=224 sits closer to legal level 219 than 255, but the old code
    floored it up to index 7/255 anyway). Fixed with the same
    `channel_levels(3)` + `quantize_channel` pattern used elsewhere in
    this change. `export_cram_palette` had zero test coverage before this
    fix; `tools/pipeline/tests/test_genesis_export.py` is new.
  - **Still open, not fixed here:** `tools/configs/genesis_config.py`'s
    `genesis_rgb_to_vdp`/`vdp_to_rgb` carry the same bug shape, but the
    module has zero importers anywhere in the repo -- dead code today,
    left as-is rather than fixed speculatively. Worth a note so it isn't
    later mistaken for already-covered if it's ever wired up.
  - **Cross-validated against SuperFamiconv** (MIT, pinned commit
    `d903daf1b74c9ec6db7949fe62af2f0b58bdc23b`, same reference used for
    the PCE and Genesis fixes), extending `test_pce_superfamiconv_diff.py`'s
    pattern to `-M snes` and `-M gbc`: all three ARDK SNES encode paths
    (`platforms.SNESConfig._rgb_to_snes`, `configs.snes_config.snes_rgb_to_cgram`,
    `palette_converter.PaletteConverter._rgb_to_snes_raw`) and GBC's
    encode path (`cross_platform.CrossPlatformExporter._encode_palette`)
    produce byte-identical native palette words to SuperFamiconv's own
    `-M snes`/`-M gbc` output; SNES's 4bpp tile packing also matches
    exactly. GBA has no forward RGB-to-native encoder anywhere in ARDK
    (only the decode-only `GBAConfig._gba_to_rgb` fixed here), so its
    cross-check targeted the shared `channel_levels(5)`/`quantize_channel`
    primitive directly against `-M gba`'s native output: also
    byte-identical. One non-bug divergence worth recording: SuperFamiconv's
    own colour *decode* (`scale_up`, left-bit-replication) disagrees with
    ARDK's round-based `channel_levels(5)` at 4 of the 32 legal 5-bit
    indices (3, 7, 24, 28, always by 1 unit) -- because SuperFamiconv's
    own *encode* (`reduce_color`, `v >> 3`) is the same un-fixed
    truncating formula this change replaces in ARDK, so SuperFamiconv's
    round-trip is internally consistent but not a round-based oracle at
    5-bit depth the way it is at 3-bit depth (where truncating-encode and
    bit-replication-decode happen to coincide). Cross-check fixtures were
    restricted to the colours where the two decode formulas agree, the
    same way the PCE cross-check restricted itself to `PCE_CHANNEL_LEVELS`.
  - **Two import-shape notes worth recording.** `tools/configs/snes_config.py`
    is the first module under `tools/configs/` to import from
    `tools/pipeline/` -- the reverse of the pre-existing `pipeline ->
    configs` direction (`platforms.py` importing `console_registry`) -- so
    it mirrors that module's `__package__`-conditional relative/absolute
    import split rather than inventing a new shape.
    `cross_platform.py`'s `color_grid` import is a plain, unconditional
    `.color_grid`, unlike its `configs.console_registry` import a few
    lines above: `color_grid.py` is a direct sibling under
    `tools/pipeline/`, so a single-dot relative import resolves under both
    package names this file can load under (`pipeline` and
    `tools.pipeline`), whereas the `configs` import's correct dot count
    differs between the two.
  - `palette_manager.py` also carries a second, standalone-testing-only
    copy of `channel_levels`/`quantize_channel` inside its
    `except ImportError:` fallback block, used only when the real package
    imports fail (e.g. the file run directly rather than as part of the
    package) -- kept behaviour-identical to the real primitive rather than
    importing it, since that branch exists specifically for when normal
    imports are broken.
  - Added six test files, 44 tests total, all passing:
    `test_platforms_color_conversion.py` (11 tests: SNES/GBC/GBA in
    `platforms.py`), `test_snes_config.py` (5: `tools/configs/snes_config.py`),
    `test_cross_platform.py` (5: `_quantize_color`/`_encode_palette`, all
    four formats), `test_palette_converter.py` (14: SNES and Genesis in
    `palette_converter.py`), `test_palette_manager.py` (4:
    `export_c_header`'s Genesis CRAM word), `test_genesis_export.py` (5:
    `export_cram_palette`'s Genesis CRAM word). Each pins the corrected
    `channel_levels`-derived value at a divergence point found by scanning
    all 256 channel values against both the old and new formula (not a
    hand-picked case), and asserts the result differs from the old buggy
    formula, which each test file reproduces inline for exactly that
    comparison.
  - **A checked-in golden digest shifted a second time.**
    `test_palette_plan.py::test_checked_in_sample_has_pinned_digest_and_no_absolute_paths`
    pins `plan_palette_scene`'s output hash for
    `profiles/games/example_genesis_style.json`. That file's RGB values
    were already re-pinned once when the earlier Genesis floor-division
    fix landed; this change re-pins it a second time, because
    `plan_palette_scene` snaps colours through the same conversions fixed
    here and the corrected, rounded results legitimately produce different
    plan bytes again. Independently recomputed (not copied from any
    agent's self-report) and confirmed: new digest
    `b66bdc5cb4dfd1fee00c5019b5b261feb7bc5fa653f90e678dc0cc5a09e533c4`.
  - Full `tools/pipeline/tests` suite (1173 tests, including the new
    `test_genesis_export.py`) re-run after the change, including the
    digest fix above: 1165 passed, 3 skipped, 5 failed. All 5 remaining
    failures confirmed pre-existing and unrelated to colour conversion:
    an uninstalled/mismatched visual-toolchain pin
    (`test_visual_toolchain_pin_is_an_exact_clean_installed_commit`) and
    four OpenRouter/generation-CLI provider-policy tests
    (`test_generation_cli.py` x3, `test_openrouter_images.py`).

- **Fixed the identical floor-division colour-grid bug on the Genesis side,
  and extracted the shared primitive so a third platform can't repeat it.**
  This closes out the "Found, not fixed here" follow-up flagged in the PCE
  fix below: `decode_genesis_cram_word()`, `genesis_palettes.py`'s
  `GENESIS_LEVELS`, and a disconnected duplicate in `style.py`'s
  `_snap_to_genesis_color()` all reconstructed the Genesis 3-bit-per-channel
  grid by floor division, legalising {0, 36, **72**, 109, **145**, 182,
  **218**, 255} instead of the hardware-correct {0, 36, **73**, 109,
  **146**, 182, **219**, 255} -- the exact same defect as the PCE bug,
  independently reintroduced because the formula was hand-rolled a second
  time instead of shared.
  - Added `tools/pipeline/color_grid.py`: `channel_levels(bits)` and
    `quantize_channel(value, bits)`, a generic N-bit-per-channel grid
    primitive (`round(index * 255 / (2**bits - 1))`) extracted from the
    PCE fix's `PCE_CHANNEL_LEVELS`/`quantize_channel_to_pce`. `pce_format.py`
    now delegates to it at `bits=3` instead of computing its own copy
    (behaviour-identical -- `PCE_CHANNEL_LEVELS` is still exactly
    `(0, 36, 73, 109, 146, 182, 219, 255)`, byte-for-byte unchanged).
    Genericity is asserted directly: `channel_levels` is tested at
    `bits=2` and `bits=5` (neither platform this was extracted from uses
    either depth) and produces a correctly rounded, monotonically
    increasing, 0-to-255-spanning tuple with no PCE- or Genesis-specific
    special-casing.
  - `genesis_palettes.py`'s `GENESIS_LEVELS` is now `list(channel_levels(3))`
    instead of a hardcoded literal, so it cannot independently drift from
    the canonical grid again. `style.py`'s `_snap_to_genesis_color()` no
    longer keeps its own copy of the level list -- it delegates to
    `genesis_palettes.snap_to_genesis_color()`, removing the second,
    disconnected definition that let the two silently disagree.
    `snes_genesis_scene.py`'s `decode_genesis_cram_word()` now expands
    each channel via `channel_levels(3)` instead of `(value * 255) // 7`.
  - Every RGB tuple across `genesis_palettes.py`'s 6 predefined palettes
    (~90 tuples, ~126 individual channel values) that used a stale
    floor-divided channel (72, 145, or 218) was updated to the corrected
    value (73, 146, or 219). `tools/stitch_assets.py` and
    `tools/generate_sheet_direct.py`'s copy-pasted `EPOCH_HERO_DOG`
    palettes were first value-patched in lockstep, then -- once an
    adversarial review flagged that value-patching two more hardcoded
    copies doesn't close the actual drift risk that let this bug exist in
    four places at once -- replaced outright with
    `get_genesis_palette("epoch_hero_dog")` imports from
    `genesis_palettes.py`, so those two call sites can no longer diverge
    from the canonical table at all (verified: both files still parse and
    the import resolves to the same 16 entries the literals used to hold).
  - Fixed the two golden-value assertions this bug had baked into tests:
    `test_snes_genesis_scene.py`'s `decode_genesis_cram_word(0x0C22)` now
    expects `(36, 36, 219)`, not the old `(36, 36, 218)`; and
    `test_palette_reduction_proposals.py`'s
    `test_protected_color_resolves_through_genesis_snapping` now expects
    `(0, 204, 238)` to snap to `(0, 219, 255)`, not `(0, 218, 255)`.
  - **Ripple effect beyond the two named goldens.** Several other tests
    baked the old, wrong grid values into their fixtures as stand-ins for
    "already Genesis-valid" colours (`test_palette_plan.py` and
    `test_palette_preview.py`'s local `LEVELS` tuples;
    `test_palette_reduction_proposals.py`'s `RED_2`/`RED_4` constants and
    two inline literals). Once real colours stopped floor-dividing to
    themselves, those fixtures started getting re-snapped mid-test,
    changing downstream unique-colour counts, merge sequences, and one
    checked-in plan digest. All were updated to the corrected grid values;
    one test (`test_accumulated_target_cluster_reuse_changes_the_second_merge`)
    needed a wider colour gap, not just a mechanical +1, because the
    corrected grid genuinely changes which neighbour is CIELab-nearest at
    that specific point and the original margin was too thin to survive
    the fix. The `example_genesis_style.json` fixture behind
    `test_checked_in_sample_has_pinned_digest_and_no_absolute_paths` was
    left as-is (it's arbitrary art-direction input meant to be snapped,
    not a canonical grid table) and its pinned digest was updated to the
    new, correct snapped output instead.
  - Added `test_color_grid.py` and `test_genesis_palettes.py`. Regression
    tests pin the exact bug (`decode_genesis_cram_word` and
    `snap_to_genesis_color` accept the corrected values, reject the old
    floor-divided ones) and exhaustively check every predefined Genesis
    palette for stale channel values. Mutation-tested at 0% survival (4/4
    caught: floor-division in both `channel_levels` and `quantize_channel`,
    an off-by-one divisor, and reverting `decode_genesis_cram_word` to its
    old inline floor-division).
  - **`channel_levels`/`quantize_channel` now reject out-of-range bit
    depths instead of silently returning wrong-shaped output.** An
    adversarial genericity check found that `bits > 8` is accepted without
    error: `2 ** bits` indices have to round into only 256 possible 8-bit
    outputs, so by the pigeonhole principle the result silently stops
    being distinct/monotonically increasing (`channel_levels(9)` starts
    `(0, 0, 1, ...)`). An easy off-by-one -- passing a byte count instead
    of a bit count -- would silently produce a degenerate grid instead of
    an error. `bits` is now validated to `1 <= bits <= 8`; `bool` (an
    `int` subclass in Python) is also explicitly rejected rather than
    silently accepted as `0`/`1`. Regression-tested
    (`test_channel_levels_rejects_bit_depths_above_8`,
    `test_channel_levels_rejects_bool_as_bits`), and mutation-verified by
    reverting the guard and confirming both new tests fail.
  - **Deliberately not touched, full list (verified by direct source
    inspection, not left implicit).** The same systemic bug family --
    a platform hand-rolling its own channel-conversion formula instead of
    using a shared, round-based primitive -- was found independently
    reintroduced in at least seven more places, none touched by this fix:
    - **SNES, three separate hand-rolled copies**, all using a `<<3`/`*8`
      left-shift (not floor-division on a derived index) that undershoots
      the top of the range (index 31 -> 248, not 255):
      `platforms.py`'s `SNESConfig._rgb_to_snes`/`_snes_to_rgb`,
      `configs/snes_config.py`'s `snes_rgb_to_cgram`/`cgram_to_rgb`, and
      `palette_converter.py`'s `_rgb_to_snes`/`_rgb_to_snes_raw`/
      `snes_raw_to_rgb` -- three independent implementations of the same
      wrong formula in one codebase.
    - **Game Boy Color and Game Boy Advance**, `platforms.py`'s
      `GameBoyColorConfig._gbc_to_rgb` and `GBAConfig._gba_to_rgb`: the
      identical `<<3` shift bug (same 15-bit BGR555 format as SNES).
    - **`cross_platform.py`'s `_quantize_color`/`_encode_palette`**: a
      fourth, worse flavour -- bit-truncation via masking
      (`(v >> N) << N`) rather than any attempt to spread values across
      0-255, hitting Genesis (`bgr333`), Master System (`rgb222`), Game
      Gear (`rgb444`), and GBC (`rgb555`) all in one function. Max
      representable value for a 3-bit channel here is 224, not 255.
    - **`palette_manager.py`'s `export_c_header`**: a fifth independent
      hand-rolled Genesis 3-bit forward conversion (`(r >> 5) & 0x7`,
      truncation not round-to-nearest).
    - **`palette_converter.py`'s Genesis converter** (`_rgb_to_genesis`,
      `_rgb_to_genesis_raw`, `genesis_raw_to_rgb`): a *separate* bug from
      the one fixed above, in the same shift-then-multiply style as this
      file's SNES bug (`(value >> 5) * 36`) -- confirmed by direct
      execution that round-tripping pure white through
      `PaletteConverter().convert(..., PaletteFormat.GENESIS_9BIT)` yields
      `(252, 252, 252)`, not `(255, 255, 255)`, even though the very
      docstring comment above the code states the correct 8-level grid.
      Reachable from a real CLI entry point
      (`tools/convert_palette.py --platform genesis`), so not dead code.
    All are real, separately confirmed instances of the same systemic
    issue and are now straightforward follow-ups
    (`channel_levels(5)`/`quantize_channel(v, 5)` for the SNES/GBC/GBA
    family, `channel_levels(3)`/`quantize_channel(v, 3)` for the
    remaining Genesis/SMS/Game Gear cases) given the shared primitive now
    exists, but fixing seven more call sites across five files is out of
    scope for this change and tracked separately. Genesis VDP
    shadow/highlight (`genesis_shadow_highlight.py`, register 12/bit 3) is
    architecturally unrelated -- three non-linear, table-looked-up ares
    DAC curves, no division/floor/round formula anywhere in that path --
    and was correctly not touched.

- **Fixed `pce_grid_checker()` accepting/rejecting the wrong PCE colours.**
  `grid_checker(levels)` reconstructed the "legal" 8-bit representative of
  a channel step by floor division (`* 255 // (levels - 1)`), which for
  the PC Engine's 3-bit channel (8 levels) legalised {0, 36, **72**, 109,
  **145**, 182, **218**, 255} instead of the hardware-correct {0, 36,
  **73**, 109, **146**, 182, **219**, 255} -- confirmed three independent
  ways (`round(i*255/7)`, bit-replication, and live output from the
  now-built SuperFamiconv reference encoder). Reconstruction now rounds
  symmetrically with how the step index was derived, and is correct for
  any `levels`, not only 8.
  - Added `PCE_CHANNEL_LEVELS` and `quantize_channel_to_pce()` to
    `pce_format.py` as the one place this grid is now defined, computed
    rather than hardcoded, so future callers stop hand-rolling the same
    formula (the exact mistake that caused this bug in the first place).
  - **What this did and did not affect.** The actual NES-to-PCE colour
    *encode* path (`rgb888_to_grb333`, and zelda1-pce's own
    `nes-palette.ps1`) was never wrong -- both already rounded correctly.
    The bug was confined to this *validation* helper and to throwaway
    scratchpad scripts that mirrored its formula; no committed or shipped
    artifact in this repo or zelda1-pce depended on the wrong grid. A
    session-local bulk shading pass that reported "737/737 cells PCE-legal"
    was checked against the wrong grid and that specific claim doesn't
    hold, but its output was never committed, so nothing needs correcting.
  - Regression tests pin the exact bug (accepts (146,73,219), rejects the
    old (145,72,218)) and confirm correctness at other level counts.
    Mutation-tested at 0% survival (4/4 caught).
  - Added `tools/pipeline/tests/test_pce_superfamiconv_diff.py`, formalising
    the earlier one-off SuperFamiconv byte-diff as a permanent regression
    test: an 8x8/16-colour tile, remapped onto SuperFamiconv's own palette
    ordering (never trusting its native palette read-back, which is
    separately known-broken -- see the SuperFamiconv entry below), comes
    back byte-identical on both `encode_bg_tile()` output and the raw CRAM
    palette bytes. Skips gracefully if the built exe isn't present.
  - **Found, not fixed here:** the identical floor-division defect exists
    independently on the Genesis/Mega Drive side --
    `snes_genesis_scene.py`'s `decode_genesis_cram_word`, and separately
    `genesis_palettes.py`'s `GENESIS_LEVELS` constant (driving ~90 RGB
    tuples across 6 predefined palettes and every `snap_to_genesis_color`/
    `rgb_to_genesis_vdp` call), duplicated again in `style.py`'s
    `_snap_to_genesis_color` -- which runs in a real production path
    (`_extract_palette(..., snap_to_platform=True)`), and copy-pasted twice
    more in `tools/stitch_assets.py` and `tools/generate_sheet_direct.py`.
    Unlike the PCE case, this one *is* live in a production code path.
    Deliberately out of scope for this fix (a coordinated ~10-file change
    with its own golden-value test updates); tracked as a follow-up.

- Pinned four upstream reference checkouts under `D:\Code\.refs\` and
  recorded them in THIRD_PARTY_LICENSES.md, closing a
  reference-code-first gap: recent shading and palette work was written
  without inspecting permissively-licensed tools that already solve
  adjacent problems, and it showed twice -- ramp construction shipped a
  monotonicity defect, and Lospec ramp extraction was reinvented badly
  across two failed iterations.
  - **Optiroc/SuperFamiconv** (MIT) is now *built* as well as inspected.
    It has genuine PC Engine support (`Mode.h` declares `pce` and
    `pce_sprite`), giving us an independent implementation to byte-compare
    our own PCE encoder against — which has never been checked against
    anything external. Build on Windows via CMake + Ninja + MinGW g++; the
    bundled Makefile needs GNU make, which is absent here.
  - **rilden/tiledpalettequant** (MIT) solves tiled palette assignment,
    which ARDK has not built and the PCE's 16 background palettes require.
    Self-contained browser tool, no build step; `worker.js` holds the
    algorithm and already models a shared colour-zero constraint.
  - **Quickmarble/censor** (MIT) for palette analysis and ramp detection.
  - **krush62/KPal** — **GPL-3.0, not MIT as a research pass claimed.**
    Verified on the pinned commit. Recorded as clean-room/behaviour-only;
    no source may be copied into ARDK. Consulted solely for what its
    perceptual ramp-spacing achieves.

- Added `pipeline/sprite_form.py`: shading driven by light direction over
  thickness-normalised regions, replacing shade-inward-from-every-edge.
  - **Why.** A literature survey established that the existing approach in
    `sprite_shading` has a name, and it is a named beginner defect:
    radiating tone inward from the outline is *pillow shading* (Derek Yu:
    it "almost never occurs naturally in real life"), and uniform tier
    width is *banding*. That single diagnosis explains all three symptoms
    previously logged as separate — flat interiors, no sense of volume,
    subtle rather than sculpted — because distance-from-edge is constant
    across an interior and carries no light term at all.
  - **Segmentation is exact and free here.** The source is indexed art, so
    connected components of one palette colour *are* the parts of the
    figure. No luminance thresholding. This is precisely the segmentation
    the normal-map literature reports automated methods cannot recover
    from a finished image — our input format hands it to us.
  - **Thickness normalisation** scales each region's falloff by its own
    depth (the principle behind Teddy's inflation and the Shape Diameter
    Function), so a 2px limb and a 10px torso both round off. A fixed step
    count gives the limb a single flat tone.
  - Lighting is Valve's half-Lambert wrap, `((N·L + 1) / 2)²`, chosen
    because it stops the far side flattening when only 3-4 bands exist.
  - Alpha is still never written, so the silhouette guarantee is unchanged.
  - Measured against the previous method on Link and a dungeon enemy bank:
    both pass the gate at IoU 1.000, with form shading using *fewer*
    colours (8-10 vs 11-12 on Link) because tone is spent on the lit
    gradient rather than an outline rim.
  - `sprite_shading` is retained rather than replaced: its edge mode is
    still the right choice for background tiles, where "form" is not a
    meaningful notion for a wall texture.

- **Background tiles are now shadable.** Two modes were needed, because a
  background is not a small sprite:
  - `edges="material"` derives edges from colour boundaries instead of the
    alpha silhouette. Background tiles are fully opaque, so the existing
    alpha-boundary detection found no edges at all and would have shaded
    nothing. Transparency counts as a material here, so material mode
    still finds every edge alpha mode did.
  - `outside="extend"` continues the adjacent material past the image
    bounds rather than treating the border as an edge. Tiles butt against
    their neighbours on screen, so a border-as-edge rule would ring
    *every* tile with a highlight seam. `"empty"` (the default) keeps the
    sprite behaviour, where the image really does end at its bounds.
- **SSIM is no longer gated on below 16px.** `QualityReport` gained
  `structural_similarity_reliable`. SSIM compares local windows, and an
  8x8 background tile admits only a handful, so it scored near zero and
  even negative on shading that is demonstrably correct -- 38 valid tiles
  were being failed by a meaningless number. The score is still reported
  (marked `?` in summaries) but no longer causes a failure at that size;
  every other check still applies.
- **Whole-game background validation:** the deterministic pass now runs
  over all five background banks -- common, misc, demo, overworld and
  underworld -- at **516/516 tiles passing**, 1-13 colours from an
  original 1-4, all PCE-legal, with a dedicated seam check finding 6
  border artefacts out of 516 (1.2%) for later inspection.
  Combined with the sprite banks, that is **737 of 737 cells** across the
  game's entire tile and sprite art.

- **Pure black no longer collapses to a single tone.** `build_ramp()`
  scaled brightness multiplicatively, and zero times anything is zero, so
  a black material produced an identical colour at every tier and gained
  no depth at all. Real palettes do use black as a material -- Zelda's UW4
  sprite row is `0F 0F 18 28` -- and this was the sole cause of the only
  two failures in a 221-cell bulk run. Tier steps are now taken against
  `max(value, MIN_STEP_REFERENCE)`, so dark materials separate while
  bright ones ramp exactly as before.
- Added batch gating to `sprite_quality`: `gate_batch()` scores many
  original/enhanced pairs and returns a `BatchReport` with the pass rate,
  named failures, and a histogram of failure *reasons* -- a bulk run needs
  to know which failure dominates, not merely how many there were.
  `is_blank()` identifies unused padding cells, which sprite banks contain
  and which must be counted separately: scoring them as either passes or
  failures distorts the reported rate.
- **Whole-game validation.** The deterministic pass now runs over every
  sprite bank in the Zelda 1 port -- Link and items, the demo set, the
  overworld sprites, four underworld enemy banks and three boss banks --
  under each bank's own level palette: **221/221 cells pass, IoU 1.000 on
  every one**, 2-12 colours from an original 2-3, all PCE-legal, plus 3
  padding cells correctly skipped. The silhouette result is not a
  statistic but a structural consequence of never writing alpha, and it
  held across content nothing was tuned against.

- Added `pipeline/sprite_shading.py`: deterministic ramp shading, the
  non-generative route to colour depth. Shading tiers come from the
  sprite's own silhouette geometry and colours from hue-shifted ramps.
  - **Why this beats the generative path for the mechanical case:** only
    existing opaque pixels are recoloured and alpha is never touched, so
    the silhouette cannot move -- a guarantee rather than a measurement.
    It is reproducible with no seed, no API call and no cost, and the
    colour count is exactly `materials x tiers`, known before running.
  - **Root cause it fixes.** The generative pass was producing
    yellow-and-white highlights rather than shading, and the fault was the
    palette we supplied, not the model. Ramps built by scaling RGB
    brightness uniformly desaturate toward grey and push the top end to
    near-white; the forced palette therefore contained `#FFDA24` and
    `#FFFFFF` as its brightest entries and the model reached for them.
    Real pixel-art ramps hue-shift -- shadows one way around the wheel with
    rising saturation, highlights the other -- and stop short of pure
    white. `build_ramp()` does that, and `MAX_HIGHLIGHT_VALUE` /
    `MIN_HIGHLIGHT_SATURATION` keep highlights from blowing out.
  - Applied to all seven Link frames: **IoU 1.000 on every frame**, 3 -> 9
    colours, all PCE-legal, SSIM 0.886-0.912. Compare the generative pass
    on the same frames, which needed a per-frame strength choice and still
    drifted to 0.971 at worst.
  - Mutation-tested at 0% survival (10/10) after fixing four genuinely
    vacuous tests: binary 0/255 alpha could not detect an implementation
    that forced every pixel opaque; the HSV->RGB->8-bit round trip
    perturbs hue enough that "hue differs" passed with no shift applied;
    and a saturated base cannot reach white however far its value is
    pushed, so the white-avoidance check needed a near-grey base.
  - `shading_tiers()` now gradates inward from both edges rather than
    emitting only three distinct values. Previously a `tiers=5` request
    allocated five ramp entries and painted three, so asking for more
    depth silently bought none. Tier counts either side of the base now
    step further into the form; at `tiers=3` the behaviour is unchanged
    (only the outermost ring shades, keeping a broad authored interior,
    which is what classic pixel art does).
  - `shade_sprite()` forwards `value_spread` and `saturation_spread` to
    the ramp builder. They were accepted by `build_ramp()` but
    unreachable through the top-level call, so callers tuning contrast
    were silently ignored.
  - Measured across all seven Link frames, every variant at IoU 1.000:
    3 tiers gives 9 colours (SSIM 0.886-0.912), 4 gives 11-12
    (0.849-0.908), 5 gives 11-13 (0.808-0.867). Falling SSIM here is the
    shading doing its job, not damage -- more of the interior is being
    repainted.
  - **Hybrid pass validated.** Feeding the 5-tier shaded sprite as
    PixelLab's `init_image`, with the deterministic ramps as the forced
    `color_image`, gives the generator correctly-ramped hardware-legal art
    so its only remaining job is semantic detail geometry cannot infer.
    7/7 frames passed at 8-13 colours, IoU 0.970-1.000. That is a slight
    geometric regression against the pure deterministic pass in exchange
    for sharper faces and belts, so the two are complementary rather than
    ranked: deterministic for bulk conversion, hybrid where a sprite needs
    to read as a character.

- Added `pipeline/sprite_quality.py`, an automated pass/fail gate for
  enhanced sprite art. Judging generative output by eye does not scale
  past a handful of frames, and the failures that matter are not all
  visible: a sprite can look fine in isolation while its pose has moved,
  which breaks a port's collision and animation code because those are
  written against the original shape.
  - `silhouette_iou` — intersection-over-union of the opaque masks, the
    serious check. Catches pose and size drift.
  - `structural_similarity` — SSIM over luminance, masked so the
    transparent surround cannot inflate the score. Catches interior detail
    collapsing (readable eyes turning to a smear), which IoU cannot see.
  - Colour accounting — reports the gain, so an enhancement pass that
    returned the input unchanged is flagged as a wasted call rather than
    silently counted as success.
  - `max_colors` and a pluggable `palette_checker` (`pce_grid_checker()`
    ships) reject palettes the target hardware cannot encode.
  - No new dependencies: numpy, scikit-image and Pillow were already
    present.
  - Validated against the real PixelLab runs from this session. It agrees
    with the visual assessment and adds a tradeoff that was not visible by
    eye: `init_image_strength` 400 preserves the silhouette perfectly
    (IoU 1.000) for 6 colours, while 300 reaches 10 colours but drifts
    slightly (IoU 0.975). It also correctly fails the strength-600 run for
    gaining no colours at all.
- Added `tools/fetch_lospec_palettes.py`, mirroring the Lospec palette list
  (colour data only) to `profiles/palettes/lospec/`. These seed forced
  palettes for generation (`color_image`) and give quantizer targets that
  read as authored palettes rather than mechanically derived ramps. Lospec
  attaches no single blanket licence to submissions, so every record keeps
  `author`, `authorSlug` and `url`; see the generated README before
  shipping anything that uses one.
  - The mirror is now populated and committed: **3061 palettes** of 16
    colours or fewer (the ceiling of the console targets we export to),
    1.3 MB of colour data. Distribution by size: 4-colour 684, 16-colour
    515, 8-colour 383, 5-colour 251, 6-colour 202, with the rest spread
    across 2, 3, 7 and 9-15. The 4-colour group is directly usable as
    drop-in NES-era palettes, and the 16-colour group maps onto a full PCE
    sprite bank.

- `PixelLabClient.create_image_bitforge()` adds the image-to-image path for
  **enhancing existing art**, which the client previously could not do at
  all. The older `generate_image_bitforge()` targets v1, whose endpoint has
  no `init_image` parameter, so it can only generate fresh art; the new
  method targets v2's `/create-image-bitforge`.
  - `init_image` + `init_image_strength` seed generation with your own
    sprite so silhouette and pose survive. Measured behaviour on a 16x16
    NES sprite: ~600 returns the input essentially unchanged (4 colours, no
    shading), ~300 admits real shading while holding the pose, ~100 lets
    the pose drift. 300 is the documented default.
  - `color_image` forces the output palette, accepting either a PIL image
    or a list of RGB triples (rendered to a 1-pixel-tall swatch). This is
    not cosmetic: without it, hues drifted badly -- tan skin came back pink.
    With a swatch snapped to the PCE's 3-3-3 grid, every output pixel came
    back hardware-legal, so the result needs no lossy re-quantization.
  - `max_colors` rejects a forced palette wider than the target can encode,
    rather than generating art that cannot be exported.
  - v2 takes image inputs as `{"type","base64"}` objects rather than bare
    base64 strings, and returns `{"usage", "image"}`. The client's generic
    `_decode_image_response` mishandles that shape and silently yields no
    image, so this method decodes the response itself.
  - `GenerationResult` gained a `generations` field. PixelLab bills v2
    image calls against a monthly **generation allowance**, not the
    pay-as-you-go credit balance, and reports which pool each call used;
    verified live, where six calls consumed generations and left the credit
    balance untouched. Reporting only `cost_usd` misstated what was spent.
  - Mutation-tested at 0% survival (10/10). Proven end to end against the
    live API: a 3-colour NES sprite came back with 10 colours, all
    PCE-legal, pose intact.

- Added a desktop shell (`python tools/ardk_gui.py`) with a Credentials
  pane for storing API keys. Tkinter, so it adds no dependency to a
  repository whose other entry points are all CLI, and it works on macOS
  and Linux as well.
  - Structured as a shell plus a pane registry (`gui/app.py`'s `PANES`)
    rather than a single dialog, because the intent is to grow this into a
    real ARDK GUI. Adding a pane is one registry entry plus a `ttk.Frame`
    subclass; the shell stays unaware of what any pane does.
  - The pane is deliberately write-only about key material: it reports
    where each key resolves from and never renders a stored value. A
    "reveal" control would reintroduce exactly the shoulder-surfing and
    screenshot exposure that moving secrets out of the working tree
    removes. It also warns when an exported variable shadows a stored
    credential, which is otherwise a silent no-op -- you save a key, and
    nothing changes.
  - `describe_sources()` now returns structured `KeyStatus` records
    (service, env var, source, configured, keyring_shadowed) instead of
    display strings, and `delete_stored_key()` was added for the pane's
    delete action.
  - `--self-test` builds every pane and exits without showing a window, so
    the wiring is checkable in a headless run.
- **Known issue found while testing this:** ARDK can load the same source
  file twice under two module names (`configs.api_keys` and
  `tools.configs.api_keys` were both in `sys.modules`), because import
  roots are established ad hoc by per-file `sys.path.insert` calls with
  different anchors. Two copies means module-level state diverges --
  `set_api_key()`'s runtime override would be invisible to code holding
  the other copy. Not introduced here, but newly demonstrated;
  `test_gui_app.py` works around it by binding to the instance the GUI
  resolved. Worth fixing at the import-configuration level.

- API keys now resolve through the OS credential store instead of living in
  a `.env` file. `configs/api_keys.py` looks them up in three layers --
  runtime override, environment variable, then `keyring` (Windows
  Credential Manager / macOS Keychain / Secret Service) -- taking the first
  non-blank hit.
  - **Why:** this repository is routinely handed to AI coding agents with
    file-read access, and a `.env` in the working tree is exactly the kind
    of file that gets read and echoed into a transcript, log, or summary.
    `.gitignore` does nothing about that. Moving secrets out of the
    filesystem removes the accidental-disclosure path. It is explicitly
    *not* a defence against code running as the same user, which can read
    the credential store just as easily.
  - **Fixed along the way:** the old module snapshotted `os.environ` at
    import time, so a key exported after the process started stayed
    invisible for that process's whole life. Lookup is now live per call,
    which also means a newly stored credential works without restarting a
    long-running session.
  - Env vars still win over the keyring, so a per-shell export remains a
    valid override and CI keeps working unchanged. A missing or broken
    keyring backend degrades to "no key" rather than raising, so headless
    images without a credential store are unaffected. Blank-but-exported
    variables no longer mask a good stored credential.
  - `python tools/configs/api_keys.py store <service>` prompts without
    echoing and writes straight to the credential store; `status` reports
    where each key resolves from without printing values.
  - `PIXELLAB_API_KEY`/`POLLINATIONS_API_KEY`/`BFL_API_KEY` module
    constants are retained so existing callers keep working, but they are
    import-time snapshots and now deprecated; new code should call
    `get_api_key()`. `pixellab_client.py` was moved onto it so a stored
    PixelLab key is picked up per instance.
  - New dependency: `keyring`. Mutation-tested at 0% survival (8/8). One
    first-pass survivor exposed a genuinely vacuous test -- an autouse
    fixture stubbed the very function the broken-backend case meant to
    exercise, so the assertion never reached the error handling.

- Added a NES **source**-format codec (`tools/pipeline/nes_format.py`), the
  first import-side format in a pipeline that until now only encoded
  outward to targets. The motivating job is enhancement work on ported
  games: read original NES art, re-author it, re-export through an existing
  target codec. zelda1-pce is the proving ground, but nothing in the module
  is game-specific -- a Zelda 2 (or any other NES title) PCE port reuses it
  unchanged.
  - 2bpp planar tile decode/encode: plane 0 in bytes 0-7, plane 1 in bytes
    8-15, bit 7 leftmost, values 0-3. Cross-checked against zelda1-pce's
    `convert-nes2bpp.ps1`, whose output is byte-verified in MesenCE against
    real gameplay.
  - `group_tiles()` assembles decoded tiles under the NES sprite
    conventions (`tiles8x8`, `sprites8x16` tall-sprite pairs,
    `sprites16x16` metasprites) so callers stop hand-rolling pair math.
  - `parse_ppu_palette_transfer()` reads the standard full-palette VRAM
    transfer record (target `$3F00`, 32 bytes, four background then four
    sprite palettes, `$FF` terminator) into structured palettes. Placed
    here rather than in the consuming project deliberately: `$3F00` and the
    16/16 split are PPU hardware facts, so every NES-sourced port needs the
    same parse. `require_terminator=False` accommodates games whose
    transfer lists use a different sentinel.
  - The 64-entry master palette is a direct copy of fogleman/nes
    `nes/palette.go` (pinned, MIT -- see THIRD_PARTY_LICENSES.md), the same
    table zelda1-pce already uses, so both repos resolve NES color indices
    identically. `nes_color_to_grb333()` bridges to the PCE codec and is
    tested to agree with `pce_format.rgb888_to_grb333()` across all 64
    entries.
  - `apply_palette()` makes the sprite/background transparency rule
    explicit rather than assumed: index 0 is transparent for sprites but
    the opaque backdrop for backgrounds (`transparent_index=None`).
- Added `tools/pipeline/nes_preview.py` and the `tools/render_nes_sheet.py`
  CLI for rendering decoded patterns as palettized contact sheets. The
  preview renderer is deliberately a separate module so the codec itself
  stays PIL-free for importers that only need bytes. The CLI takes either
  explicit colors (`--palette 0F,29,27,17`) or a transfer-record file
  (`--palette-source`), so a project needs no glue code of its own to get a
  reference sheet.
- Added palette-budget analysis and per-cell recoloring, the pieces needed
  to answer "how much of this game's palette swapping does a wider target
  make unnecessary?"
  - `collect_palettes()` gathers the distinct palettes across several
    palette loads. A NES game reloads palettes per area because only four
    sprite rows exist at once, so the set it *authors* is usually larger
    than the set it can *show*; the distinct count is what a target's
    palette budget has to hold to end the swapping.
  - `render_sheet()` now takes either one `palette` for every cell (as
    before) or `cell_palettes` giving each cell its own, and
    `build_palette_matrix()` repeats one set of art once per palette. Both
    exist to show recolors together that were mutually exclusive on the
    source hardware.
  - First result, on Zelda 1: 12 distinct sprite palettes across all ten
    level blocks, against 4 the NES holds at once and 16 the PCE holds --
    so the entire authored set fits simultaneously with 4 banks spare.
- Test quality: both new modules were mutation-tested (8/8, 9/9, and 10/10
  mutations caught, 0% survival). The first pass had one survivor -- a
  removed up-front payload-length check still raised, but from a downstream
  per-tile error that misreported the caller's input size -- so the test now
  pins which check fires, not merely that something did.

- Unified the pipeline's four drifted platform-alias sources, closing a
  gap found by an independent Codex adversarial review of the CLI-wiring
  commits. Platform aliases were independently maintained in cli.py's
  argparse choices, `PipelineConfig._validate()`'s allowlist,
  `platforms.PLATFORMS`, and the console capability registry
  (`tools/configs/console_registry.py`) -- and had already drifted: 8 of
  `PLATFORMS`' 16 platform families (gba, neogeo, msx, lynx, cga,
  atari2600, gbc, amigaaga) were fully wired and resolvable via
  `get_platform()` directly, but `PipelineConfig(platform='gba')` and
  `--platform gba` both raised/rejected anyway, since cli.py and
  `_validate()` each hand-maintained a separate, narrower 8-family list.
  Investigated whether the console capability registry could become the
  single source of truth for all four locations (per its explicit design
  as the upstream fact source for Genesis and PCE's byte-exact codecs) and
  found this unrealistic for now: it models only 5 of 16 platform families
  and its `ConsoleTarget`/`DisplayDomain` dataclasses carry pure hardware-
  capability data with no equivalent to `PlatformConfig`'s executable
  image-encoding classmethods (`generate_tile_data`,
  `get_palette_rgb`, etc.), so it cannot replace `PLATFORMS`' dispatch
  role. Instead:
  - `platforms.PLATFORMS` is now the single source `cli.py`'s
    `--platform` choices and `PipelineConfig._validate()` both derive
    from (`sorted(PLATFORMS.keys())` / delegating to `get_platform()`)
    rather than hand-copying a separate list, so these two can no longer
    drift from `PLATFORMS` for anything already registered there.
  - `get_platform()`'s normalization now strips underscores in addition
    to hyphens/spaces, matching the registry's `normalize_console_token`,
    closing `pc_engine`/`mega_drive`-style aliases.
  - Added the specific alias gaps found against the registry for the 5
    platform families it models: `fc` (NES), `segagenesis`/`sega_genesis`
    (Genesis), `supernintendo`/`super_nintendo`/`super nintendo` (SNES),
    `turbografx16` (PCE, an exact spelling mismatch underscore-stripping
    alone can't fix). Game Boy was already fully aligned and needed no
    change.
  - Extended `PipelineConfig._validate()`'s canonical-form normalization
    (needed because `Pipeline.platform_config`'s actual dispatch and the
    c64/genesis/pce exact-string special cases elsewhere don't go through
    `get_platform()`'s stronger normalization) to cover the new
    behaviorally-significant aliases (`sega_genesis`->`genesis`,
    `turbografx16`/`pc_engine`->`pce`).
  - New `test_platforms_registry.py` (parametrized over every
    `PLATFORMS` entry) plus 2 new `PipelineConfig` tests. 6/6 mutations
    caught.
- Built a real PC Engine sprite palette quantizer, closing a semantic
  mismatch found by an independent Codex adversarial review of the
  CLI-wiring commits. `Pipeline._extract_palette` had no PC Engine special
  case (only C64 did), so PCE sprite export fell through to the generic,
  NES-only `PaletteExtractor.extract_from_image`, whose NES palette
  indices (0x00-0x3F) `PCEngineConfig.get_palette_rgb` then silently
  misinterpreted as raw 9-bit GRB333 CRAM words -- PCE sprite output
  colors were unrelated to the source art. Unlike C64's small fixed
  16-color VIC-II table, PCE has no small candidate palette to select
  from; colors must be genuinely quantized from the real pixels. Added
  `PaletteConverter.extract_pce_indices_from_image` (palette_converter.py,
  structurally parallel to the established `extract_c64_indices_from_image`
  pattern): samples real opaque pixel content, quantizes via
  `pce_format.rgb888_to_grb333`, ranks by frequency, dedupes colors that
  quantize to the same GRB333 lattice point, and pads to exactly
  `max_colors` entries. Wired into `_extract_palette` as a new `platform
  == 'pce'` branch (case-insensitive, ahead of the AI/generic paths).
  Also added `PCEngineConfig.sprite_transparent = True` (previously unset;
  only `C64Config` had it) so `SpriteConverter.index_sprite`'s existing
  `first_opaque_index` guard stops letting opaque pixels compete for
  palette slot 0 -- PC Engine hardware sprite color 0 is genuinely
  transparent (`index_zero_behavior: "transparent"` in the console
  capability registry's sprite access group), a different policy from the
  background group's shared-backdrop convention `pce_screen.py` already
  implements. 12 new tests (reservation, frequency ranking, dedup against
  both same-quantized-color duplicates and the reserved placeholder,
  padding, fully-transparent images, an end-to-end pipeline test proving
  a lossless red round-trip), plus 2 tests added after mutation testing
  surfaced real edge-case gaps (transparent-alpha RGB leakage, black
  colliding with the reserved slot). 6/6 mutations caught.
- Fixed PC Engine sprite export silently accepting hardware-invalid
  composite sizes. `PCEngineConfig.generate_sprite_data`'s guard only
  checked `width % 16 or height % 16`, so a size like 48x48 -- which tiles
  cleanly into 16x16 cells but is not a shape any real PCE sprite can be
  (hardware width is only ever 16 or 32) -- was silently accepted and
  encoded as a 3x3-cell sprite blob for a composite that cannot exist on
  real hardware. Added `PCEngineConfig.VALID_SPRITE_SIZES`, an explicit
  frozenset of the 8 real HuC6270 SATB composites (width in {16, 32},
  height in {16, 32, 48, 64} -- previously only prose in a docstring), and
  tightened `generate_sprite_data`'s guard to check membership in it. The
  existing, correct "not a 16-multiple falls back to background-tile
  format" behavior (e.g. 24x24) is unchanged and still covered by its
  existing test -- only sizes that tile cleanly but aren't real hardware
  composites now raise, propagating through
  `SpriteConverter.generate_sprite_or_tile_data`'s dispatcher rather than
  silently downgrading to a different, mislabeled byte format. Found by an
  independent Codex adversarial review of the CLI-wiring commits. 8 new
  tests (constant contents, all 8 valid sizes accepted, 4 invalid-but-16-
  multiple sizes rejected, dispatcher-level propagation), 3/3 mutations
  caught.
- Fixed the pipeline's dry-run safeguard not being enforced on image
  export. `Pipeline.process()` validated input/output paths but never
  called `Safeguards.check_dry_run()` before dispatching to
  `_process_image`/`_process_pce_background`/`_process_aseprite` -- unlike
  `generate()`, which correctly gates on it -- so `dry_run=True` (the CLI's
  documented default: "Dry-run is ON by default") silently did nothing for
  plain PNG/background/Aseprite conversion and wrote real files anyway.
  Added a single gate in `process()` (`Pipeline._dry_run_report_for_export`)
  covering all three real-write paths, mirroring `generate()`'s
  check_dry_run/DryRunActive/dry-run-report pattern; deliberately does not
  call `check_budget()` since that enforces PixelLab AI-generation cost
  limits, which local conversion never consumes. Batch mode
  (`process_batch()`) inherits the gate per-file through its existing
  per-file `process()` calls, producing one dry-run report per file rather
  than a single batch-level summary -- acceptable for now, flagged as a
  possible future UX refinement, not a correctness gap. 4 new tests
  (sprite export, background export, Aseprite dispatch, and a sanity check
  that `dry_run=False` still performs real writes), 3/3 mutations caught.
- Fixed two bugs in the PC Engine background export found by an independent
  Codex adversarial review of the CLI-wiring commits below: (1)
  `Pipeline._process_pce_background` pre-converted the source image to RGB
  before calling `optimize_pce_background_screen`, which silently defeated
  that function's own alpha-transparency rejection check (it inspects the
  raw input's mode before its own internal RGB conversion) -- genuinely
  transparent PNG backgrounds were encoding arbitrary garbage RGB in place
  of transparency instead of failing loudly; (2) the new `--background`
  platform gate compared `self.config.platform != 'pce'` case-sensitively,
  so `PipelineConfig(platform="PCE")` -- which `PipelineConfig` itself
  already accepts without normalizing, unlike its `gb`/`commodore64`/
  `megadrive` aliases -- was incorrectly rejected. 3 new tests. Several
  other real findings from the same review (a PCE sprite palette semantic
  mismatch, the sprite/tile dispatch's silent wrong-format fallback for
  invalid PCE sprite dimensions, and alias drift across four separate
  platform-name sources including the console capability registry) are
  larger, separable design tasks and were deliberately left for follow-up
  work rather than folded into this fix.
- Wired PC Engine through the pipeline CLI's actual image export path.
  Previously `pce_format`/`pce_screen`/`PCEngineConfig` existed only as
  library pieces with nothing end-to-end calling them. Two independent gaps
  closed:
  - **Sprite export.** `--platform pce` already dispatched through the
    registry, but three of its four aliases (`pcengine`/`turbografx`/`tg16`)
    were missing from cli.py's argparse `choices` *and* from
    `PipelineConfig._validate()`'s separate, previously-undiscovered
    allowlist/normalization list (a third gatekeeping list distinct from
    both the CLI and the `PLATFORMS` registry -- found by reading the actual
    validation code rather than trusting the registry alone). All four now
    parse and normalize to the canonical `'pce'`, matching the existing
    `gb`->`gameboy`/`commodore64`->`c64`/`megadrive`->`genesis` pattern
    (needed because some pipeline stages, like the c64 palette-extraction
    special case, compare against an exact platform string, not just a
    registry lookup). Separately, `_convert_sprites` unconditionally called
    `generate_tile_data` (the 8x8 background-tile codec) for every
    platform's sprite export; `PCEngineConfig` also defines
    `generate_sprite_data` (16x16 plane-sequential cells, a structurally
    different layout) but nothing ever called it. New
    `SpriteConverter.generate_sprite_or_tile_data` picks the sprite-cell
    format when the platform defines it and the image is a multiple of 16x16,
    else falls back to the generic tile format -- duck-typed on `hasattr` so
    every other platform's behavior is byte-for-byte unchanged.
  - **Background export (new capability).** PC Engine backgrounds need up
    to 16 independently-designed palette banks plus a per-tile bank
    assignment (`pce_screen.optimize_pce_background_screen`'s
    `PceBackgroundScreen`), not one global palette -- structurally
    incompatible with the generic `generate_tile_data(image) -> bytes`
    contract (a dataclass with three co-indexed arrays and a
    computed-per-image palette, not a `bytes` return). Added
    `pipeline.pce_export` (sibling to `c64_export.py`, matching that
    module's pure-functions-return-bytes/zero-file-I/O precedent rather than
    inventing a new pattern): `encode_pce_background_cram` (fixed 512-byte
    CRAM blob, bank `i`'s colors at a fixed `i*32` offset regardless of how
    many banks were actually used), `encode_pce_background_tiles`,
    `encode_pce_background_bank_table`, and `encode_pce_background_screen`
    bundling all three plus geometry into a `PceBackgroundExport` NamedTuple.
    New `--background`/`--pce-max-banks`/`--pce-colors-per-bank` CLI flags
    and matching `ExportConfig` fields; `Pipeline.process()` gains a
    hardcoded `generate_background_screen` + `platform == 'pce'` branch
    (mirroring the codebase's two existing hardcoded platform special cases:
    c64 palette extraction, genesis-only `.res` generation) dispatching to a
    new `Pipeline._process_pce_background`, which writes
    `background_chr.bin`/`background_bank.bin`/`background_pal.bin` plus
    `metadata.json`.
  - Design grounded in a 3-agent research pass (CLI dispatch flow, existing
    test conventions, PCE module APIs) synthesized into a concrete plan,
    which I then verified against and corrected in one place: the design's
    own text said file-writing should stay in `pipeline.py` while also
    listing a `write_pce_background_export` function inside `pce_export.py`
    that touches disk -- an internal contradiction. Resolved in favor of the
    stronger evidence (the actual `c64_export.py` precedent, which has zero
    file I/O) by keeping `pce_export.py` pure and moving the three
    `open(...).write(...)` calls into `Pipeline._process_pce_background`.
  - 40 new/extended tests across `test_pce_export.py` (new),
    `test_cli.py` (new -- first tests in this repo to exercise cli.py's
    argparse layer directly), and extensions to `test_pce_platform.py` /
    `test_core_pipeline.py`, including a monkeypatch-based call-site spy
    proving `_convert_sprites` actually calls the new dispatch method (byte
    length alone can't distinguish the old and new sprite formats for a
    16x16 image -- both happen to produce 128 bytes). 7/7 mutations caught
    (CRAM slot-offset arithmetic, bank-table source swap, tile-encoding
    truncation, sprite-dispatch modulo and hasattr-guard removal, inverted
    background-platform gate, removed alias normalization).
- Fixed a `NameError: name 'BoundingBox' is not defined` crash in
  `pipeline.processing`'s two sprite detectors (`FloodFillBackgroundDetector`
  and the content-row detector), triggered any time real (non-empty) sprite
  detection actually found content -- `BoundingBox` is defined in
  `pipeline.platforms` but was never imported into `processing.py`, only
  referenced. Affects every platform, not a PC Engine-specific bug; found
  while adding a genuine end-to-end sprite-export test (no prior test in this
  repo ran real, non-dry-run sprite detection through `Pipeline.process()`).
  Added `tests/test_processing.py` to pin the regression.
- Added `pipeline.pce_screen`, a per-tile PC Engine background palette-bank
  optimizer. Unlike the C64 multicolor solver's exhaustive search (tractable
  only because VIC-II's globals are chosen from a tiny fixed 16-entry
  palette), the PCE's 512-point CRAM lattice has no small candidate set to
  brute-force, so this is a genuine palette-*design* problem: dedup 8x8
  tiles by exact lattice-snapped content, greedily cluster by smallest
  color-set union until at most `max_banks` remain, design each cluster's
  15-color palette via k-means in CIELab space, then Lloyd-refine with an
  exact per-tile any-bank reassignment alternated against a palette
  recompute until stable. The shared backdrop occupies index 0 of every
  bank. 30 tests, mutation-verified (5 mutations across the squared-error
  metric, backdrop exclusion, clustering merge direction, unused-bank
  pruning, and the lab/rgb distance-metric mapping). One real algorithmic
  bug found and fixed during development: the Lloyd loop's assignment step
  was ranking banks by plain nearest-color distance while k-means (which
  recomputes each bank's palette) minimizes sum-of-*squared* distance —
  a mismatch between what the two alternating steps each optimize that
  broke the classical monotonicity guarantee. Two mutations (clustering
  merge direction, unused-bank pruning) initially survived because the
  algorithm's own correctness makes both scenarios hard to trigger through
  realistic image fixtures — each cluster's k-means palette is generally
  such a good local fit for its own members that a bank is essentially
  never organically starved of tiles by a better-fitting rival. Closed via
  targeted tests instead: a hand-built 3-signature case with a
  provably-diverging smallest-vs-largest union merge choice, and a
  white-box test that mocks `reassign_tiles_to_banks` to force an
  otherwise-unreachable all-tiles-on-one-bank assignment.
- Modernized `PCEngineConfig` (`pipeline.platforms`) onto the canonical
  `pipeline.pce_format` codec. The legacy stub delegated background tiles
  to the SNES encoder (a mismatched layout, mislabeled as sprite format)
  and had no sprite export at all. `generate_tile_data` now emits
  `pce_4bpp_planar` tiles and a new `generate_sprite_data` emits
  `pce_sprite_16x16_4bpp_planar` cells, both via `pce_format`; palette RGB
  conversion now decodes the real GRB333 channel layout and scales to the
  full 0-255 range (was a stale 7*36=252 ceiling). Identity/hardware
  metadata (full name, manufacturer, year, screen resolution, sprite
  limits, CPU) is populated to match the console registry's `pce` target.
  7 tests, mutation-verified (tile loop order, sprite-cell loop order,
  RGB channel divisor) after two of the three initial test fixtures
  turned out to have accidental symmetries that hid real mutations —
  documented in the test file so the gap doesn't recur.
- Added `pipeline.pce_format`, the byte-exact PC Engine codec for the
  registry's three `pce` format contracts: 32-byte `pce_4bpp_planar`
  background tiles (row-interleaved plane pairs), 128-byte
  `pce_sprite_16x16_4bpp_planar` cells (plane-sequential, right-byte-first
  rows), and `pce_grb333` 9-bit palette words with CRAM little-endian
  serialization plus an RGB888 quantizer. Layouts match the zelda1-pce
  port's MesenCE-verified converters; the palette channel order is pinned
  to ares color.cpp. Contract names and tile geometry are cross-checked
  against the console registry in the tests (16 cases,
  mutation-verified).
- Added the NEC PC Engine / TurboGrafx-16 (`pce`) base component and target
  to the console capability registry. Hardware facts are pinned to ares
  449b937 (ISC, facts-only: vdc.hpp, vce.hpp/vce.cpp, color.cpp, psg.hpp):
  64 KB VRAM, 512-entry 9-bit GRB CRAM (G bits 6-8, R 3-5, B 0-2) split
  16 background + 16 sprite banks of 16 colors, 4bpp 32-byte tiles with
  sprite-only flips, 64 SATB objects with a 16-object scanline limit and
  up to 32x64 sprite cells, HuC6280 CPU, and the 6-channel 32x5-bit
  wavetable PSG with two noise-capable channels and LFO. Format contracts:
  `pce_4bpp_planar`, `pce_sprite_16x16_4bpp_planar`, `pce_grb333`.
  Aliases: pc_engine, pcengine, turbografx16, turbografx, tg16.
- Added proof-gated `ardk.genesis-palette-deployment.v1` artifacts that turn a
  matching approved PalettePlan and source-replayed preview into complete
  Genesis CRAM bytes plus occupied-bank residency ranges. Deployments retain
  stable assignment/access-group identities, selected console context, and
  plan/approval/proof digests while leaving display-off/VBlank scheduling to
  runtime consumers.
- Added canonical Genesis VDP shadow/highlight capability data: VDP register
  control, sprite control-color indices, and exact normal/shadow/highlight DAC
  curves. Genesis palette deployments now include deterministic RGB8 analysis
  for all three modes while leaving activation explicitly consumer-owned and
  disabled by default.
- Added `ardk.genesis-scene-deployment.v1` runtime metadata to the pinned
  SNES-to-Genesis scene converter. Complete occupied-bank residency ranges and
  shadow/highlight analysis become runtime-ready only when the tracked target
  RGB preview hash verifies; bootstrap previews remain proof-only and
  unapproved.
- Added canonical `ardk.palette-preview-proof.v1` bundles bound to an exact
  PalettePlan and selected console context. The fixed bundle contains complete
  four-bank big-endian CRAM, scene-ordered row-major Genesis 4bpp assignment
  tiles, a target-byte-decoded RGBA contact sheet, and hashes for every
  companion artifact.
- Added deterministic native-word palette indices, explicit index-zero versus
  visible-black behavior, transparent tile padding, transitive reduction
  replay, source/digest revalidation, Sega CD/32X Genesis-VDP portability, and
  a combined approved-plan/verified-preview application gate.
- Added the dry-run-by-default `tools/preview_palettes.py` workflow with
  four-file collision preflight, forced-replacement protection for every input,
  and focused exact-byte, tamper, stale-source, approval, and portability
  regression coverage.
- Added deterministic, explainable whole-assignment cross-slot candidates to
  `ardk.palette-plan.v1`. Candidate legality comes from embedded console access
  groups; exact source/destination unions report released, added, and reused
  colors; canonical ranking is portable across Genesis VDP compositions.
- Kept candidates strictly advisory: baseline assignments, reductions, solver
  status, approval eligibility, and pixels remain unchanged, and every
  candidate requires complete replanning. Generator 1.0 empty/not-run artifacts
  remain loadable under the v1 schema.
- Added immutable, canonical `ardk.palette-plan.v1` artifacts with portable
  source fingerprints, stable assignment IDs, explicit console
  target/display/mode/access-group identity, native palette words, and
  replay-validated reduction records.
- Added separate digest-bound approval/rejection receipts. Planning remains
  non-mutating, blocked plans cannot be approved, and application now requires
  a matching verified indexed-preview bundle as a separate sidecar.
- Added the dry-run-by-default `tools/plan_palettes.py` command with atomic
  opt-in writes and overwrite refusal, plus portability, tamper, approval,
  Sega CD/32X identity, shadow/highlight capability drift, and CLI regression
  coverage.
- Hardened malformed-input reporting and protected every planner input,
  including the active console registry, from forced output replacement.
  External inputs now receive content-addressed locators outside an explicit or
  discovered project root, and noncanonical duplicate capability groups are
  rejected. Verified 5 focused Genesis palette-deployment tests, 292 related
  palette-plan/registry/scene/preview/deployment tests, and the canonical
  non-interactive suite (767 passed, 1 skipped).

## 3.8.0 - 2026-07-22

- Added a versioned, immutable console capability registry with strict aliases,
  canonical serialization, provenance, hardware/format/policy separation, and
  explicit display, resource, compute, and audio domains.
- Modeled Genesis, Sega CD, 32X, combined CD+32X, NES, SNES, and Game Boy
  targets. Sega CD inherits the Genesis VDP; 32X keeps its framebuffer separate
  and requires an explicit display selection in flat legacy workflows.
- Routed legacy config identity, platform limits, Genesis cross-platform export,
  broad pipeline specs, and art capability profiles through registry adapters.
  Unknown platforms no longer silently become NES, and Genesis/Mega Drive now
  share one runtime envelope.
- Added deterministic composition, immutable-data, schema-validation,
  role-aware palette access, linked-resource geometry, exact 32X framebuffer
  fit/RLE semantics, cross-workflow drift, dual import-path, and profile tests;
  recorded pinned ares, SGDK, and SuperFamiconv source provenance.

## 3.7.0 - 2026-07-21

- Added deterministic, non-mutating scene-level palette reduction proposals to
  the art optimizer. Over-budget PAL slots now report exact raw/scene-weighted
  usage, before/after unions, affected assets, ordered Genesis-valid merges,
  CIELab cost, target reuse, and constraint-blocked outcomes.
- Added hard protected-color handling and explicit protected-ramp colors,
  role binding, endpoint preservation, and minimum-step floors. Legacy
  semantic-only ramps are reported as unresolved instead of being guessed.
- Added an incremental, stale-safe candidate queue with cached CIELab distances
  so the reducer remains practical across the full 512-color Genesis CRAM
  space; scene results remain identical to full candidate rescoring.
- Fixed duplicate-path scene instances to retain their positional roles and
  multiplicity during palette planning; added exhaustive snapped-color counts
  to human/JSON analysis data.
- Hardened system and game profile validation for usable palette budgets and
  finite, non-boolean scoring weights.
- Added focused read-only, determinism, multiplicity, shared-color, ramp,
  profile, and CLI tests plus pinned MIT provenance for the Porytiles patterns
  used alongside SuperFamiconv research.

## 3.6.0 - 2026-07-21

- Added a strict, hash-pinned SNES 2/3/4bpp and BGR555 CGRAM to Genesis scene
  converter with explicit mixed-source tile ordering and deterministic
  nearest-or-truncated 5-bit to 3-bit palette policies.
- Added hardware-ready `.tiles.bin`, `.cram.bin`, `.map.bin`, and `.sat.bin`
  payloads plus metadata and a color PNG preview reconstructed from those exact
  target bytes. Map/SAT validation rejects wrapping, sprites use vertical-first
  tile order, and CLI writes remain opt-in through `--no-dry-run`.
- Added pinned-source provenance and complete MIT notices for Zelda3,
  SuperFamiconv, and SGDK; added ARDK's missing root MIT license and corrected
  the ecosystem plan's conflicting GPL recommendation.
- Verified 58 focused scene-contract tests and the 503-test canonical
  non-interactive suite (503 passed, 1 skipped).

## 2026-07-20

- Merged `origin/codex/art-optimization-contract` into the complete local C64
  feature line on canonical `master` with merge commit `b827c18`. The result
  retains the C64 palette, charset, layered-sprite, SID, and role-aware screen
  tooling alongside the art/scene optimizer, capability profiles, and palette
  planning contracts.
- Completed the semantic `tools.pipeline` integration by declaring the art
  profile contract types in the public export list and added regression tests
  for public imports, profile loading, scene path resolution, deterministic
  reporting, and read-only source asset handling.
- Retained local safety tags `c64-collapse-safety-b40b328`,
  `ardk-pre-all-branch-merge-f47cd6d`, and
  `ardk-art-optimization-e6f9c40`. No branch, tag, or worktree was deleted or
  pushed. Historical `origin/legacy-pre-split` remains deliberately excluded.
- Verified 113 focused C64 tests and the 445-test canonical non-interactive
  suite (445 passed, 1 skipped), including the new art optimizer integration
  coverage.

## 2026-07-19

- Fast-forwarded local `master` through the complete C64 feature line as a
  reversible holding step and retained the handoff documentation above it.
  This is not the final reconciliation: the separate art-optimization line and
  another branch being recovered from a different PC still need to be merged.
- Retained local safety tag `c64-collapse-safety-b40b328` at the complete C64
  commit; it is intentionally local and must not be pushed. No duplicate branch
  or worktree cleanup is authorized until every ARDK line is present.

## 2026-07-18

- Added an opt-in C64 role-aware screen bakeoff with full-resolution indexed
  role maps, solid or pair-aligned ordered target patterns, explicit split-pair
  admission, optional role-prioritized per-cell local colors, neutral/per-role
  fidelity metrics, deterministic hashes, and a dry-run-by-default CLI. The
  proven RGB optimizer remains unchanged.
- Corrected custom VICE-palette screen previews to render through the same
  palette used during optimization.
- Generalized the exact layered-hires split/reconstruction helpers to accept
  8- or 16-pixel-wide source frames and only the one to three opaque indices
  actually present. This preserves narrow NES objects without multicolor width
  doubling or empty VIC-II planes.
- Added an exact NES 8x16 OAM-record assembler with per-record and whole-object
  flips for source renderers that mirror or reverse sprite pairs.
- Added semantic VIC-II multicolor-sprite codes so shared colors and the
  sprite-local color are not confused at asset-generation boundaries.

All notable user-visible changes to ARDK are recorded here.

## 3.5.1 - 2026-07-16

- Hardened layered C64 sprite manifests with recursive duplicate-key rejection,
  disabled YAML aliases, sanitized parse/schema failures, case-insensitive ca65
  symbol collision checks, and bounded configurable resource limits.
- Added manifest-declared exact frame counts and required independent per-frame
  indexed SHA-256 references, verified before plane splitting and again after
  reconstruction. Metadata records the proof without reference pixels.
- Added missing/extra/hash mismatch, privacy sentinel, resource-limit,
  case-variant, and real 24-block ca65/ld65 integration coverage.

## 3.5.0 - 2026-07-16

- Added a strict, deterministic NES 2bpp to three-layer C64 hires sprite API
  and dry-run-by-default CLI.
- Added JSON/YAML manifests with pinned source and manifest hashes, exact
  four-tile 16x16 assembly, whole-frame horizontal flip, and lossless indexed
  reconstruction checks.
- Added 64-byte hires sprite block encoding/decoding, `$5800-$67FF` allocation
  checks, VIC bank pointer calculation, deterministic binary/ca65/metadata
  artifacts, and palette-variant verification through the existing ARDK
  NES-to-C64 converter.
- Added synthetic positive, negative, CLI integration, and reproducibility
  coverage. Generated layered-sprite derivatives are ignored by default.

## 3.4.0

- Added unified configuration (`.ardk.yaml`), CLI utilities, and progress and
  reporting support.
