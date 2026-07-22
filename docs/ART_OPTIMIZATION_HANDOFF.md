# Art Optimization Handoff

Last updated: 2026-07-21

## Current Integration Status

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
- The active `codex/palette-reduction-proposals` line adds deterministic,
  scene-weighted palette reduction proposals to the existing dry-run report.
- `tools/pipeline/tests/test_palette_reduction_proposals.py` covers protected
  colors, hard ramp floors, multiplicity, shared colors, stable output, and CLI
  source preservation.
- This integration is local only. It has not been pushed and no preservation
  branch or worktree has been deleted.

## Branch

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
- `profiles/systems/genesis.json`: Genesis/Mega Drive capability profile.
- `profiles/games/example_genesis_style.json`: example game-specific art direction.
- `profiles/scenes/example_genesis_scene.json`: example visible-together scene manifest.
- `docs/ART_OPTIMIZATION_CONTRACT.md`: durable contract documentation.
- `docs/PALETTE_INTELLIGENCE_ROADMAP.md`: palette roadmap and external benchmark plan.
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

- JSON examples are used because PyYAML was not installed locally.
- YAML profiles/manifests are supported only when PyYAML is installed.
- Scene manifest paths are resolved relative to the manifest file.
- The reducer is still a deterministic explainer: it proposes changes but never
  recolors or overwrites source art.
- Protected ramps are machine-enforced only when the profile declares ordered
  `colors`; semantic name-only ramps are reported as unresolved rather than guessed.
- The current reducer works inside existing slot assignments. Cross-slot moves,
  palette mutation/improvement, asset splitting, and a persistent global
  `PalettePlan` remain future work.
- Shadow/highlight mode is represented as a scoring concern, not yet simulated.
- `AGENTS.md` remains untracked and was intentionally excluded from commits.
- Git emits a warning about `C:\Users\estee/.config/git/ignore` permission denial; it
  did not block commits or pushes.

## Validation Used

```powershell
python -m py_compile tools\pipeline\art_profiles.py tools\pipeline\art_optimizer.py
python -m tools.pipeline.art_optimizer --system-profile profiles\systems\genesis.json --art-direction profiles\games\example_genesis_style.json --scene-manifest profiles\scenes\example_genesis_scene.json
python -c "from tools.pipeline.art_optimizer import load_and_analyze_scene; r=load_and_analyze_scene('profiles/systems/genesis.json','profiles/games/example_genesis_style.json','profiles/scenes/example_genesis_scene.json'); print(r.scene_summary['scene_id'], len(r.assets), r.verdict['palette_fit'])"
python -m pytest tools/pipeline/tests/test_palette_reduction_proposals.py tools/pipeline/tests/test_art_optimizer_integration.py -q
python -m pytest tools/pipeline/tests tools/tests tools/test_premade_to_sgdk.py -q
```

Current result: 20 focused tests passed; the canonical non-interactive suite
passed 520 tests with 1 skipped test. The only warning is an existing Pillow
deprecation in `tools/premade_to_sgdk.py`.

## Completed Slice: Reduction Proposals

Each over-budget PAL slot now receives a non-mutating proposal containing exact
scene usage, protected colors and ramps, ordered merge candidates, perceptual
costs, affected assets, and before/after union colors. See
`docs/PALETTE_REDUCTION_PROPOSALS.md` for the report and profile contract.

The implementation uses pattern-only guidance from pinned MIT revisions of
SuperFamiconv and Porytiles. ARDK's reducer remains purpose-built because those
upstreams solve exact palette packing rather than semantic scene color merging.

## Next Slice

Create the stable, hashable `PalettePlan` artifact and a dedicated
`plan-palettes` command. It should preserve the current reduction proposal as a
reviewable input, add cross-slot assignment/move candidates, and establish the
contract later used by palette improvement and exporters. Do not apply recolors
until the plan has an explicit approval boundary and indexed preview proof.
