# Genesis Palette Deployment v1

Last updated: 2026-07-23

## Purpose

`ardk.genesis-palette-deployment.v1` is the first runtime-facing consumer of
the approved palette tuple:

```text
PalettePlan + approval receipt + source-replayed PalettePreviewProof
                              |
                              v
       complete CRAM image + occupied-bank residency ranges
```

It lets Genesis, Sega CD, and composite-console workflows consume ARDK palette
intelligence without copying planner logic into game code. The artifact does
not name game scenes or events and does not schedule hardware writes.

## Contract

`build_genesis_palette_deployment()` requires:

- the immutable `ardk.palette-plan.v1`;
- a matching approved `ardk.palette-plan-approval.v1` receipt;
- the matching `ardk.palette-preview-proof.v1` bundle; and
- the original source bytes needed to replay that proof.

Generation fails if any source, plan, approval, proof, or companion byte
differs. The result records their SHA-256 identities plus the selected console
context. It accepts only the `genesis.vdp` display domain and
`genesis_cram_word` format, including that display when composed with Sega CD
or 32X.

The binary artifact is the complete 128-byte, big-endian, four-bank CRAM image
proved by `PalettePreviewProof`. Residency metadata contains one ordered
32-byte range for each occupied palette bank. Every range records:

- the CRAM start entry and 16-color count;
- its offset, byte length, and SHA-256 in the complete image;
- stable PalettePlan assignment IDs; and
- palette access-group IDs.

Complete banks are the v1 residency unit. This matches the hardware’s four
16-color palette model and avoids inventing unstable subranges before animation
and fade policies are established.

## Shadow and Highlight Analysis

Each deployment includes deterministic RGB8 interpretations of every CRAM
entry in the Genesis VDP's normal, shadow, and highlight DAC modes. The
canonical console registry also records VDP register 12 bit 3 and the sprite
control-color indices used by the hardware.

This metadata proves how the palette values map through each DAC curve; it does
not enable the VDP feature. Activation is consumer-owned and disabled by
default. A consumer must select a mode explicitly and should review the
positioned scene in an emulator or on hardware before permitting shadow or
highlight publication.

## Consumer Responsibilities

A runtime or build integration maps its own stable resource/event identity to
`deployment_id`, validates the artifact and selected context, and owns:

- CRAM residency and replacement policy;
- initial display-off publication;
- visible-frame VBlank queueing and byte budgets;
- fade/range update timing; and
- explicit normal/shadow/highlight mode policy and VDP activation; and
- emulator or hardware validation.

ARDK never turns a deployment ID into a story or scene decision. The same
artifact can therefore feed SGDK, a Sega CD Main CPU, or a 32X composition
using the base Genesis VDP.

## Python API

```python
from tools.pipeline import (
    build_genesis_palette_deployment,
    write_genesis_palette_deployment,
)

deployment = build_genesis_palette_deployment(
    plan,
    approval,
    preview_bundle,
    source_images,
    deployment_id="intro.title.palette",
)
write_genesis_palette_deployment(deployment, "artifacts/title")
```

The writer emits:

- `title.palette-deployment.cram.bin`
- `title.palette-deployment.json`

Writes are atomic and refuse existing outputs unless `overwrite=True`.

## Current Boundary

Version 1 does not select move candidates, approve plans, derive partial
animation ranges, allocate CRAM banks dynamically, emit SGDK declarations, or
write hardware. Those remain separate policy and backend layers.

The next integration is a runtime consumer that resolves a deployment ID,
tracks which bank digest is resident, and chooses display-off or VBlank-safe
publication.

## Reference-Code-First Record

The artifact and approval boundary are ARDK-native. Reuse mode is
**internal-direct-reuse** for ARDK’s PalettePlan and PalettePreviewProof gates,
plus **facts-only** use of:

- Stephane-D/SGDK, commit
  `9c26b394f100744814863e44ecf8ec065aafb279`, MIT.
- Inspected `inc/pal.h` and `src/pal.c` for 64-word CRAM geometry,
  16-color palette ranges, start/count addressing, and queued palette-update
  semantics.
- ares-emulator/ares, commit
  `449b93716fb162632de2fd43bf2eba2064fa43f2`, ISC.
- Inspected `ares/md/vdp/{vdp.hpp,color.cpp,dac.cpp}` for the shadow/highlight
  enable bit, control-color indices, and exact three-mode DAC curves.

No SGDK or ares source was copied.
