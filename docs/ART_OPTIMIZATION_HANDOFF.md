# Art Optimization Handoff

Last updated: 2026-07-24

## Current Integration Status

The next C64-specific, source-pinned background-catalog follow-up is scoped in
`docs/C64_SOURCE_TILE_CATALOG_HANDOFF.md`. It is deliberately separate from the
active PC Engine capability line and from consumer-specific Zelda data.

- The original `codex/art-optimization-contract` line was fetched at
  `e6f9c40` and merged into local canonical `master` by merge commit `b827c18`.
- The merge preserves the independently developed C64 palette, charset,
  layered-sprite, SID, and role-aware screen tooling.
- The profile contract types are part of the declared `tools.pipeline` public
  API. The optimizer module remains deliberately lazy and is still invoked as
  `tools.pipeline.art_optimizer`.
- `tools/pipeline/tests/test_art_optimizer_integration.py` covers the merged
  public API, example profiles, scene path resolution, deterministic analysis,
  and byte-for-byte source asset preservation.
- The reduction-proposal work is integrated and provides deterministic,
  scene-weighted palette reductions in the existing dry-run report.
- `tools/pipeline/tests/test_palette_reduction_proposals.py` covers protected
  colors, hard ramp floors, multiplicity, shared colors, stable output, and CLI
  source preservation.
- The active `codex/palette-plan-v1` line adds the immutable
  `ardk.palette-plan.v1` artifact, portable source fingerprints, explicit
  console context, a separate digest-bound approval receipt, and the dedicated
  dry-run `tools/plan_palettes.py` command.
- `tools/pipeline/tests/test_palette_plan.py` covers canonical round trips,
  cross-root portability, source mutation, reduction replay, approval blocking,
  CLI writes/overwrite refusal, Sega CD/32X identity, and import compatibility.
- The current slice adds `ardk.palette-preview-proof.v1`: exact four-bank CRAM,
  row-major 8x8 packed assignment indices, a target-byte-decoded contact sheet,
  and a proof sidecar bound to the plan and every emitted artifact.
- `tools/pipeline/tests/test_palette_preview.py` covers exact CRAM/4bpp bytes,
  index-zero versus visible black, padding, transitive reduction replay,
  duplicate sources, portability, stale/tampered inputs, approval pairing,
  Genesis VDP composition targets, and bundle overwrite refusal.
- The first approved runtime exporter now emits
  `ardk.genesis-palette-deployment.v1`: complete proved CRAM plus occupied-bank
  residency ranges bound to the plan, approval, proof, and selected console
  context. Hardware write timing remains consumer-owned.
- This integration is local only. It has not been pushed and no preservation
  branch or worktree has been deleted.

## Branch

- Current implementation branch: `codex/palette-plan-v1`
- Parent capability-registry commit: `fb191d1`
- Original branch: `codex/art-optimization-contract`
- Merged local tip: `e6f9c40`
- Local merge commit: `b827c18`
- Base branch at time of work: `master`
- First pushed commit: `d95d357 Add art optimization contracts`
- PR URL helper: <https://github.com/Project12x/ARDK/pull/new/codex/art-optimization-contract>

## Purpose

This branch starts the ARDK art-optimization layer: a dry-run system that separates
stable hardware capability from per-game art direction, then evaluates real assets
against both.

The important design split:

- **System capability profile**: what the target system can physically do.
- **Game art direction profile**: what a specific game wants to look like inside that
  hardware envelope.

Genesis is the first proving ground, but the design is meant to generalize.

## New Files

- `tools/pipeline/art_profiles.py`: dataclass loader for system capability profiles,
  game art direction profiles, and merged optimization contracts.
- `tools/pipeline/art_optimizer.py`: dry-run image analyzer, scene analyzer, and
  first-pass palette slot planner.
- `tools/pipeline/palette_plan.py`: immutable canonical plan, validation,
  capability binding, source fingerprints, advisory cross-slot candidates,
  and approval receipts.
- `tools/pipeline/plan_palettes.py` and `tools/plan_palettes.py`: dedicated
  dry-run-by-default PalettePlan command and wrapper.
- `tools/pipeline/palette_preview.py`: digest-bound Genesis CRAM, indexed-tile,
  contact-sheet, validation, replay, and guarded bundle writes with best-effort
  rollback.
- `tools/pipeline/preview_palettes.py` and `tools/preview_palettes.py`:
  dry-run-by-default PalettePreviewProof command and wrapper.
- `tools/pipeline/tests/test_palette_preview.py`: exact-byte, portability,
  tamper, composition, gate, CLI, collision, and rollback coverage.
- `profiles/systems/genesis.json`: Genesis/Mega Drive capability profile.
- `profiles/games/example_genesis_style.json`: example game-specific art direction.
- `profiles/scenes/example_genesis_scene.json`: example visible-together scene manifest.
- `docs/ART_OPTIMIZATION_CONTRACT.md`: durable contract documentation.
- `docs/PALETTE_INTELLIGENCE_ROADMAP.md`: palette roadmap and external benchmark plan.
- `docs/PALETTE_PLAN_V1.md`: artifact schema, CLI, portability, composite-console
  rules, approval boundary, limitations, and reference record.
- `docs/PALETTE_PREVIEW_PROOF_V1.md`: preview artifact schema, byte layouts,
  source replay gate, CLI, limits, and provenance record.
- `docs/ECOSYSTEM_INTEGRATION_PLAN.md`: ecosystem/tool/library integration plan.

## Existing File Updated

- `tools/pipeline/__init__.py`: exports the art profile contract types.

`tools.pipeline.art_optimizer` is intentionally not eagerly re-exported from
`tools.pipeline.__init__` so `python -m tools.pipeline.art_optimizer` can run without
module preloading warnings.

## How To Run

Compile the new modules:

```powershell
python -m py_compile tools\pipeline\art_profiles.py tools\pipeline\art_optimizer.py
```

Analyze loose assets:

```powershell
python -m tools.pipeline.art_optimizer `
  --system-profile profiles/systems/genesis.json `
  --art-direction profiles/games/example_genesis_style.json `
  tools/epoch_hero_sprite.png
```

Analyze a scene manifest:

```powershell
python -m tools.pipeline.art_optimizer `
  --system-profile profiles/systems/genesis.json `
  --art-direction profiles/games/example_genesis_style.json `
  --scene-manifest profiles/scenes/example_genesis_scene.json
```

Emit JSON:

```powershell
python -m tools.pipeline.art_optimizer `
  --system-profile profiles/systems/genesis.json `
  --art-direction profiles/games/example_genesis_style.json `
  --scene-manifest profiles/scenes/example_genesis_scene.json `
  --json
```

## Current Behavior

The optimizer is dry-run only. It does not mutate, quantize, export, or overwrite art.

It currently reports:

- source color count,
- Genesis-snapped color count,
- estimated palettes needed,
- average and maximum CRAM snap error,
- conventional transparency/index-zero hints,
- 8x8 tile count,
- unique tile count with flip reuse,
- rough VRAM bytes,
- metasprite pressure,
- scene-level sprite scanline pressure,
- PAL0-PAL3 first-pass assignments,
- over-budget palette slot warnings,
- exhaustive snapped-color usage counts,
- scene-level palette reduction proposals for each over-budget slot,
- CIELab merge cost weighted by pixels and `max_simultaneous`,
- protected-color and protected-ramp assessments,
- explicit `proposed` or constraint-`blocked` outcomes in human and JSON reports.

Example result from the sample scene:

- `PAL0`: empty / reserved for world background.
- `PAL1`: hero assigned, over budget.
- `PAL2`: enemy assigned, over budget.
- `PAL3`: FX assigned, over budget.

This is expected: the sample files are useful because they create obvious pressure.

## Important Constraints

- JSON examples remain the portable default; YAML profiles/manifests are
  supported when PyYAML is installed and malformed YAML is reported cleanly.
- Scene manifest paths are resolved relative to the manifest file.
- The reducer is still a deterministic explainer: it proposes changes but never
  recolors or overwrites source art.
- Protected ramps are machine-enforced only when the profile declares ordered
  `colors`; semantic name-only ramps are reported as unresolved rather than guessed.
- The reducer still works inside existing slot assignments. PalettePlan now
  adds deterministic single-assignment move alternatives, but they remain
  advisory and require complete reduction/plan regeneration if selected.
  PalettePreviewProof now supplies exact indexed target-byte review without
  applying those alternatives. Palette mutation/improvement, asset splitting,
  source recoloring, and exporter consumption remain future work.
- Exact normal/shadow/highlight DAC analysis is now emitted for every Genesis
  palette deployment. Positioned-scene simulation, priority/control-sprite
  composition, and readability scoring remain; hardware activation is
  consumer-owned and disabled by default.
- `AGENTS.md` remains untracked and was intentionally excluded from commits.
- Git emits a warning about `C:\Users\estee/.config/git/ignore` permission denial; it
  did not block commits or pushes.

## Validation Used

```powershell
python -m py_compile tools\pipeline\art_profiles.py tools\pipeline\art_optimizer.py
python -m tools.pipeline.art_optimizer --system-profile profiles\systems\genesis.json --art-direction profiles\games\example_genesis_style.json --scene-manifest profiles\scenes\example_genesis_scene.json
python -c "from tools.pipeline.art_optimizer import load_and_analyze_scene; r=load_and_analyze_scene('profiles/systems/genesis.json','profiles/games/example_genesis_style.json','profiles/scenes/example_genesis_scene.json'); print(r.scene_summary['scene_id'], len(r.assets), r.verdict['palette_fit'])"
python -m pytest tools/pipeline/tests/test_palette_reduction_proposals.py tools/pipeline/tests/test_art_optimizer_integration.py -q
python -m pytest tools/pipeline/tests/test_palette_plan.py tools/pipeline/tests/test_console_registry.py tools/pipeline/tests/test_snes_genesis_scene.py tools/pipeline/tests/test_palette_preview.py -q
python -m pytest tools/pipeline/tests/test_palette_preview.py -q
python -m pytest tools/pipeline/tests tools/tests tools/test_premade_to_sgdk.py -q
```

Current result: the focused Genesis shadow/highlight, palette-deployment, and
registry suite passed 173 tests, and the canonical non-interactive suite passed
767 tests with 1 skipped test. The only warning is an existing Pillow
deprecation in `tools/premade_to_sgdk.py`.

## Completed Slice: Reduction Proposals

Each over-budget PAL slot now receives a non-mutating proposal containing exact
scene usage, protected colors and ramps, ordered merge candidates, perceptual
costs, affected assets, and before/after union colors. See
`docs/PALETTE_REDUCTION_PROPOSALS.md` for the report and profile contract.

The implementation uses pattern-only guidance from pinned MIT revisions of
SuperFamiconv and Porytiles. ARDK's reducer remains purpose-built because those
upstreams solve exact palette packing rather than semantic scene color merging.

## Completed Slice: PalettePlan v1

PalettePlan preserves the existing optimizer's assignments and reduction
records in a strict canonical envelope. It replaces absolute report paths with
portable source and assignment IDs; fingerprints every control/source file;
binds target, display domain, default mode, access groups, hardware banks, and
native palette format to the canonical console registry; and replay-validates
color merges during load.

Approval is an immutable sidecar receipt referencing the plan body digest. The
planner cannot emit approval, blocked plans cannot be approved, and the plan
always records that no pixels were applied and that an indexed preview is still
required. See `docs/PALETTE_PLAN_V1.md`.

## Completed Slice: Cross-Slot Move Candidates

PalettePlan generator 1.1 now evaluates independent whole-assignment moves out
of over-budget banks. Destination legality comes from the plan's embedded
palette access groups; both affected baseline unions are rebuilt exactly; and a
candidate is retained only when the destination fits and total excess strictly
improves. Canonical ranks report color release/reuse/addition, request
deviation, affected reductions, and why a new plan is required.

The baseline assignments, reductions, solver status, and approval eligibility
remain unchanged. Generator 1.0 artifacts with empty/not-run move fields remain
loadable.

## Completed Slice: PalettePreviewProof v1

The preview consumer rebuilds the exact plan and source identities, rejects
blocked or stale plans, assigns visible colors to deterministic local indices
1-15, reserves index zero, replays reduction merges transitively, and emits a
fixed four-file bundle. `indices.bin` contains real high-nibble-left Genesis
4bpp tiles in row-major tile order; the RGBA contact sheet is decoded from that
payload and the complete 128-byte CRAM file.

The proof binds the plan and selected console context plus every companion
artifact's byte length and SHA-256. It remains separate from approval, and no
source, plan, or approval object is mutated. Sega CD and composite 32X targets
reuse the same backend only when they explicitly select `genesis.vdp`; the 32X
framebuffer remains a separate future format. See
`docs/PALETTE_PREVIEW_PROOF_V1.md`.

## Next Slice

Consume the approved deployment artifact in a Genesis/SGDK or Sega CD runtime:
resolve a stable deployment ID, maintain CRAM bank residency by digest, and
publish initial versus visible updates through distinct display-off/VBlank
paths. Then define project and multi-scene palette policy above the existing
scene-level artifacts.
