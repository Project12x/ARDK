# PalettePlan v1

Last updated: 2026-07-22

## Purpose

`PalettePlan` is ARDK's stable handoff between scene analysis and guarded
palette preview/application/export. It records exact source byte identities, console capability
identity, current hardware-bank assignments, baseline colors, deterministic
in-slot reduction proposals, deterministic advisory cross-slot moves, and the
tradeoffs reported by the existing scene optimizer.

Generation is non-mutating. It does not recolor images, assign palette indices,
write CRAM resources, or claim that a visual preview has passed.

The separate [`PalettePreviewProof v1`](PALETTE_PREVIEW_PROOF_V1.md) consumer
now performs the first exact-byte interpretation of this artifact. It leaves
the plan unchanged while assigning deterministic indices, writing in-memory
CRAM/tile payloads, and reconstructing a contact sheet from those bytes.

## Command

Preview a plan without writing anything:

```powershell
python tools\plan_palettes.py `
  --system-profile profiles\systems\genesis.json `
  --art-direction profiles\games\example_genesis_style.json `
  --scene-manifest profiles\scenes\example_genesis_scene.json
```

Print canonical JSON while keeping diagnostics on stderr:

```powershell
python tools\plan_palettes.py `
  --system-profile profiles\systems\genesis.json `
  --art-direction profiles\games\example_genesis_style.json `
  --scene-manifest profiles\scenes\example_genesis_scene.json `
  --json
```

Writing requires both an output path and the explicit write switch:

```powershell
python tools\plan_palettes.py `
  --system-profile profiles\systems\genesis.json `
  --art-direction profiles\games\example_genesis_style.json `
  --scene-manifest profiles\scenes\example_genesis_scene.json `
  --output artifacts\example.palette-plan.json `
  --no-dry-run
```

Existing outputs are refused unless `--force` is also supplied. Writes are
atomic. Source profiles, manifests, and images are fingerprinted before and
after analysis so a concurrent source change cannot silently enter the plan.
The portable project boundary is auto-discovered from the nearest `.ardk.yaml`
or `.git`; pass `--project-root` to set it explicitly. Inputs outside that
boundary use `external/<content-hash-prefix>/<filename>` locators rather than
leaking machine directory layouts.

## Canonical Artifact

The top-level envelope is deliberately small:

```json
{
  "schema": "ardk.palette-plan.v1",
  "digest": {
    "algorithm": "sha256",
    "value": "<SHA-256 of the canonical plan body>"
  },
  "plan": {}
}
```

Canonical JSON uses sorted object keys, ASCII escaping, finite standard-JSON
numbers, LF line endings, and a final newline. The digest envelope is excluded
from its own hash. `PalettePlan` deep-freezes objects and arrays, returns
defensive copies from `to_dict()`, and derives Python hashing from the stable
body digest.

The plan body contains:

- planner name, schema/algorithm version, and reference reuse mode;
- the exact console target, display domain, default mode, palette access
  groups, palette format, full target digest, and selected-context digest;
- raw SHA-256 and byte length for the system profile, art-direction profile,
  scene manifest, and every unique visible source asset;
- manifest-relative POSIX source locators rather than checkout-root paths;
- one stable assignment per visible scene occurrence, including scene index,
  source, semantic role, sprite/background hardware role, multiplicity,
  requested bank, chosen hardware bank, and access group;
- every physical palette bank, its baseline and proposed hardware-valid RGB +
  native CRAM values, assignment IDs, budget, and reduction reference;
- normalized analyses and reduction records whose asset references use stable
  assignment IDs instead of absolute paths;
- canonically ranked, explainable single-assignment `move_candidates` and an
  explicit `cross_slot_assignment: single-move-candidates` marker showing that
  the bounded search ran even when no candidate qualifies;
- `not-applied`, `approval_required`, and `indexed_preview_required` guards.

Reduction records are replay-validated on load. Merge steps must be contiguous,
both colors must exist at the time of each merge, the replayed final set must
match the slot's proposed colors, and original/proposed/required/applied counts,
remaining excess, status, and slot budget must agree.

## Advisory Cross-Slot Candidates

Generator 1.1 performs a bounded search over independent, whole-assignment
moves. A candidate is emitted only when all of these conditions hold:

- the source bank is over its baseline usable-color budget;
- the destination bank is exposed by that assignment's access group in the
  embedded console capability context;
- rebuilding the destination's baseline union with the assignment still fits
  its budget without another reduction; and
- combined source-plus-destination excess strictly decreases.

The planner rebuilds both unions from assignment membership. It never subtracts
an asset's colors naively, so a color also used by an assignment left in the
source bank remains there. Every record reports released, added, and reused
hardware-valid colors; before/after color and excess counts; affected reduction
IDs; request deviation; and `requires_replan: true`.

Candidates use baseline snapped-color unions, not the current reduced palettes.
They are alternatives, not a simultaneous move set, and they do not modify
`assignments`, `slots`, `reduction_proposals`, `solver.status`, or approval
eligibility. Selecting one must regenerate the entire plan, reductions, digest,
indexed preview, and approval. In particular, a candidate that could relieve a
blocked baseline does not make that baseline approvable.

Ordering is deterministic and integer-only: greater excess reduction, lower
remaining source excess, preserving a requested bank, fewer destination colors
added, greater destination reuse, scene index, then hardware-bank index. A
requested bank is currently an art-direction preference, not a hard lock;
deviations remain visible and rank later. Genesis sprite/background bank sharing
is evaluated from hardware access groups. Game policy such as
`sprite_background_separation` is not misrepresented as a hardware restriction
in this slice.

The schema remains `ardk.palette-plan.v1` because both candidate and solver
fields were reserved in the original artifact. The reader continues to accept
canonical generator 1.0 plans only with an empty candidate array and the legacy
`not-run` marker.

## Capability Identity and Portability

The plan does not treat a console name as enough identity. Its selected context
binds:

```text
(target_id, display_domain_id, mode_id, palette_access_group_ids)
```

It also stores:

- the complete canonical `ConsoleTarget` digest for audit history; and
- a narrower selected-context digest covering the chosen mode, palette block,
  access-group records, palette resource, and format contract.

The narrower digest is a conservative exporter compatibility key. It binds the
selected identity and complete palette context, including descriptive fields,
so it can change even when emitted bytes would not. It is intentionally not a
claim of byte-level equivalence; exporters must reject context drift unless
they perform a more specific compatibility check.

Every assignment names its exact sprite/background access group, and every
slot records the union of groups that use it. This preserves hardware role
semantics on consoles whose sprite and background banks differ instead of
flattening them into one fictional limit table.

## Sega CD and 32X

- Sega CD plans select target `genesis+sega_cd` and display domain
  `genesis.vdp`; Sega CD adds storage/compute/audio resources but no independent
  display producer.
- Genesis + 32X and Sega CD + 32X plans must select a display domain explicitly.
  The current palette algorithm accepts `genesis.vdp` only.
- `sega_32x.framebuffer` is intentionally rejected by this planner. Its indexed
  and direct RGB555 modes need a framebuffer-specific solver and cannot be
  represented honestly as four Genesis CRAM banks.

## Approval Boundary

Approval is not a mutable field inside `PalettePlan`. It is a separate immutable
`ardk.palette-plan-approval.v1` receipt containing the plan digest, decision,
reviewer, and optional note. Absence of a receipt means pending review.

```python
from tools.pipeline import (
    PalettePlan,
    PalettePlanApproval,
    require_approved_plan,
)

plan = PalettePlan.load("artifacts/example.palette-plan.json")
approval = PalettePlanApproval.approve(
    plan,
    reviewed_by="art-director",
    note="Indexed target preview reviewed",
)
require_approved_plan(plan, approval)
```

Approving or rejecting a plan does not alter its JSON or digest. A receipt for a
different digest is invalid. Palette-reduction-blocked plans cannot be approved.
The `plan-palettes` command has no approval switch; review remains a distinct
act. Approval accepts this palette proposal only; it does not certify unrelated
asset checks, exporter readiness, or the indexed preview.

The receipt's SHA-256 envelope detects accidental modification. It is not a
digital signature and does not authenticate `reviewed_by`; workflows that need
reviewer identity assurance must provide trusted storage or signing separately.

Future recolorers and exporters must require both the matching approved receipt
and a verified indexed target-preview bundle. `PalettePreviewProof v1` now
provides that proof boundary; no recolorer or exporter consumes it yet.

Preview generation itself does not require approval. It is valid to generate
the exact target-byte preview for review and then issue the separate approval
receipt. Approval continues to cover the palette proposal, while the proof
establishes which deterministic bytes and pixels were derived from it.

## Current Limits and Next Work

PalettePlan v1 captures the existing deterministic assignment and in-slot
reducer plus bounded single-assignment move alternatives. It does not yet:

- select or apply a move candidate, combine moves, or rerun reductions for a
  hypothetical assignment;
- improve palettes by exploring nearby hardware colors;
- embed final indices, CRAM/tile payloads, or preview pixels; the immutable
  `PalettePreviewProof` sidecar owns those derived artifacts;
- recolor source assets;
- feed `PaletteManager`, SGDK resources, or most other exporters. The first
  approved consumer is now `ardk.genesis-palette-deployment.v1`.

Canonical final indices, index-zero behavior, complete CRAM bytes, packed 8x8
4bpp assignment payloads, and a byte-reconstructed contact sheet now live in
the separate `ardk.palette-preview-proof.v1` bundle. Application remains
blocked unless that matching bundle and an approved receipt are supplied.
The Genesis palette-deployment exporter now enforces that tuple and emits
runtime residency metadata; recolor integration and multi-scene policy follow.

## Reference-Code-First Record

The artifact design is ARDK-native because neither permissive reference has a
versioned, canonical, source-pinned, approval-aware plan format. Reuse mode is
**pattern-only**; no upstream source was copied.

- Optiroc/SuperFamiconv, commit
  `d903daf1b74c9ec6db7949fe62af2f0b58bdc23b`, MIT. Inspected
  `src/Palette.cpp` and `src/Palette.h` again for explicit palette reuse,
  hardware subpalette identity, reduced-color subset checks, color-zero
  treatment, and palette-to-map handoff.
- grunt-lucas/porytiles, commit
  `ba9a4d7cf1ff087901a97a15f39d302b8ffa0cc2`, MIT. Inspected
  `porytiles/lib/domain/packing/services/overload_and_remove_strategy.cpp`,
  `porytiles/include/porytiles/domain/packing/services/overload_and_remove_strategy.hpp`,
  `porytiles/lib/domain/packing/services/best_fusion_strategy.cpp`, and
  `porytiles/include/porytiles/domain/packing/models/prefilled_palette.hpp`
  again for whole-item reassignment, exact union rebuilds after removal,
  capacity-gated destinations, fixed entries, explicit hardware indices, and
  deterministic tie-breaks.

ARDK directly reuses its own canonical JSON and target-digest machinery from
`tools/configs/console_registry.py`, plus its strict source-hash/artifact
patterns from `tools/pipeline/snes_genesis_scene.py` and
`tools/pipeline/c64_layered_sprite.py`.

The existing MIT notices, pinned revisions, inspected-file inventory, and reuse
modes remain in `THIRD_PARTY_LICENSES.md`.

## Related Documents

- [Console Capability Registry](CONSOLE_CAPABILITY_REGISTRY.md)
- [Palette Reduction Proposals](PALETTE_REDUCTION_PROPOSALS.md)
- [PalettePreviewProof v1](PALETTE_PREVIEW_PROOF_V1.md)
- [Art Optimization Contract](ART_OPTIMIZATION_CONTRACT.md)
- [Palette Intelligence Roadmap](PALETTE_INTELLIGENCE_ROADMAP.md)
