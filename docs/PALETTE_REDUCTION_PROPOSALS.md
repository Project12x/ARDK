# Scene Palette Reduction Proposals

Status: built and tested in ARDK 3.7.0. The implementation is diagnostic and
non-mutating.

## Purpose

`tools.pipeline.art_optimizer` now turns a Genesis palette-slot budget warning
into a deterministic scene-level reduction proposal. It analyzes the complete
union of colors assigned to PAL0-PAL3, proposes merges into colors already
present in that slot, and records the visual cost and affected assets. It never
rewrites source images or silently approves an aesthetic tradeoff.

The report is emitted through the existing human and JSON interfaces. A slot
that already fits receives no reduction proposal.

## Scene Model

For each over-budget slot, ARDK:

1. snaps every visible source color through the canonical Genesis CRAM policy;
2. retains an exhaustive snapped-color histogram for every asset;
3. unions shared colors once at the slot level;
4. weights each asset's pixels by its scene-manifest `max_simultaneous` value;
5. resolves protected colors and explicit protected ramps;
6. greedily removes one eligible representative at a time until the slot fits
   or every remaining merge violates a hard constraint.

Candidate costs are maintained incrementally in a lazy, versioned priority
queue. Symmetric CIELab distances are cached, accumulated cluster costs are
updated after each merge, and stale queue entries are rejected before use. This
preserves full rescoring semantics without cubic scene-size behavior.

Scene multiplicity changes the cost of damaging a color. It does not create
duplicate CRAM entries. A color shared by two assets is one union node whose
usage and affected-asset list include both assets.

## Merge Cost and Determinism

Merge targets must be existing hardware-valid colors in the same PAL slot. For
each candidate, ARDK recomputes the full cluster error using its deterministic
CIELab implementation:

```text
weighted_error_delta = sum(DeltaE(original_snapped, candidate_target)
                         - DeltaE(original_snapped, current_representative))
                       * pixel_count * max_simultaneous

score = palette_fit_weight * weighted_error_delta / scene_weighted_pixels
        / (1 + palette_reuse_weight * target_cluster_reuse_share)
```

The reuse share counts every original color already represented by the target
cluster, so later merge steps reflect the actual accumulated proposal. Reuse is
applied divisively rather than subtracted, so it can prefer an already-common
target without turning positive perceptual damage into a negative score.
Candidates are ordered by score, weighted error, source RGB, target RGB, and
stable affected-asset identifiers. PAL slots, colors, assets, protections, and
merge records are emitted in stable order.

## Protected Colors

Game profiles may declare immutable visible colors:

```json
{
  "protected_colors": [
    {
      "name": "outline_black",
      "rgb": [0, 0, 0],
      "role": "silhouette_anchor"
    }
  ]
}
```

The declared RGB is snapped through the same CRAM path as source art. A present
protected color may receive other colors, but it is never selected as a merge
source. Definitions that collide after snapping share one locked constraint,
while each named assessment remains in the report with a collision note.
The conventional transparency color is reported as `reserved_index_zero`; it
does not consume one of the 15 visible entries.

Protection matching is deliberately exact after target snapping. ARDK does not
apply unbounded nearest-color protection; a future opt-in tolerance policy must
record its resolved match and distance explicitly.

## Protected Ramps

Machine-enforced ramps use an ordered `colors` list and may be restricted to
specific asset roles:

```json
{
  "protected_ramps": [
    {
      "name": "player_skin_or_face",
      "role": "player_readability",
      "asset_roles": ["player"],
      "minimum_steps": 3,
      "colors": [
        [255, 218, 182],
        [218, 182, 145],
        [182, 109, 72]
      ]
    }
  ]
}
```

ARDK preserves the first and last present colors as ramp endpoints. Interior
colors may only merge into another member of the same ramp, and never below
`minimum_steps`. If the source already has fewer steps than requested, all
present steps are retained and the report marks the ramp `below_minimum`.

Older name/role-only declarations remain valid profile data, but they are
reported as `unresolved`. ARDK deliberately does not infer hues from semantic
names. Add `colors` before approving the proposal.

## Report Contract

`palette_reduction_proposals` contains one record per over-budget slot:

- slot budget and before/after union colors;
- exact raw and scene-weighted color usage;
- protected-color resolution;
- protected-ramp status and remaining steps;
- ordered source-to-target merge records;
- affected assets, pixel weights, DeltaE, reuse credit, and score;
- total/average proposed perceptual error;
- `proposed` or `blocked` status and remaining excess.

`PALETTE_REDUCTION_CONSTRAINT_BLOCKED` is emitted when hard constraints prevent
the proposal from reaching the hardware budget.

Run the existing dry-run CLI:

```powershell
python -m tools.pipeline.art_optimizer `
  --system-profile profiles/systems/genesis.json `
  --art-direction profiles/games/example_genesis_style.json `
  --scene-manifest profiles/scenes/example_genesis_scene.json
```

Add `--json` for the machine report. `--output` is the only option that writes a
report file; source art and input manifests remain untouched.

## Reference-Code-First Record

The design was checked against permissively licensed implementations before
coding:

- Optiroc/SuperFamiconv, commit
  `d903daf1b74c9ec6db7949fe62af2f0b58bdc23b`, MIT. Inspected
  `src/Palette.cpp`, `src/Palette.h`, `src/Common.h`, and `src/Mode.h` for
  target snapping, exact-set union, subset verification, and deterministic
  packing concerns.
- grunt-lucas/porytiles, commit
  `ba9a4d7cf1ff087901a97a15f39d302b8ffa0cc2`, MIT. Inspected
  `porytiles/lib/domain/packing/services/best_fusion_strategy.cpp`,
  `porytiles/lib/domain/packing/algorithms/packing_metrics.cpp`,
  `porytiles/lib/domain/packing/services/backtracking_strategy.cpp`,
  `porytiles/lib/domain/packing/services/palette_packer.cpp`,
  `porytiles/include/porytiles/domain/packing/models/palette_hint.hpp`,
  `porytiles/include/porytiles/domain/packing/models/prefilled_palette.hpp`, and
  `porytiles/lib/domain/services/anim_key_frame_mangler.cpp` for
  multiplicity-aware reuse, locked entries, atomic palette/color hints adapted
  as ARDK ramp constraints, deterministic ordering, and explicit change
  records.

Reuse mode is **pattern-only**; no upstream source was copied. ARDK uses its own
greedy reducer because both references solve exact tile/palette packing, while
this feature must merge scene-wide colors under ARDK-specific semantic ramp,
art-direction, and reporting contracts. Full notices are recorded in
`THIRD_PARTY_LICENSES.md`.

## Deliberate Next Work

This raw optimizer slice still proposes in-slot reduction only. Its output is
now persisted by canonical `PalettePlan` artifacts, and PalettePlan generator
1.1 derives deterministic advisory whole-assignment moves from the unchanged
baseline unions. Those candidates do not rewrite this report or reuse its
reductions after a hypothetical move; selection requires complete plan and
reduction regeneration.

The pipeline does not yet recolor images, search unused nearby CRAM colors for
palette improvement, split assets into variants, or apply a move. The separate
`ardk.palette-preview-proof.v1` bundle now reconstructs an indexed contact
sheet from planned CRAM and packed tile bytes without mutating this report. The
next boundary is exporter/recolor consumption of the matching approved tuple.
