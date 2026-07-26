# C64 Role-Aware Tile Lookup Tables

`tools.pipeline.c64_tile_lut` builds target-facing VIC-II background-tile
assets from small semantic-role-aware samples.  It is a library API, not a
game converter: it contains no game, ROM, map, room, or project-specific
content.  The checked-in tests use synthetic 8x8 images and role maps only.

The helper delegates every individual tile to the existing
`optimize_c64_role_screen` / `optimize_c64_multicolor_screen` path.  It does
not reproduce VIC-II packing itself.  Its additional responsibilities are to
fix one profile-wide `$D021/$D022/$D023` color context, deduplicate packed
character bytes globally, and expose a deterministic lookup ABI.

## API and key ABI

```python
from PIL import Image
from tools.pipeline.c64_screen_bakeoff import C64RolePattern
from tools.pipeline.c64_tile_lut import (
    C64TileLutKey,
    C64TileLutProfile,
    C64TileLutSample,
    C64TileLutVariant,
    build_c64_tile_lut,
)

variant = C64TileLutVariant({
    0: C64RolePattern.solid(0),
    1: C64RolePattern.solid(5),
    2: C64RolePattern.solid(8),
    3: C64RolePattern.solid(1),
})
profile = C64TileLutProfile(
    profile_id="outdoor",
    background=0,
    shared_colors=(5, 8),
    variants=(variant, variant, variant, variant),
    local_candidates=(1,),
)
sample = C64TileLutSample(
    C64TileLutKey("outdoor", attribute_role=0, tile_id=0x12),
    Image.new("RGB", (8, 8), (0, 0, 0)),
    Image.new("L", (8, 8), 0),
)
bundle = build_c64_tile_lut((profile,), (sample,))
artifacts = bundle.artifacts("tiles")
```

Each key is `(profile_id, attribute_role, tile_id)`:

- `attribute_role` is exactly 0–3.
- `tile_id` is exactly 0–255.
- each profile occupies 1024 entries, laid out as
  `attribute_role * 256 + tile_id`;
- profiles are sorted by `profile_id`, so the descriptor-table position is the
  profile index and the LUT slice begins at `profile_index * 1024`.

Every profile fixes the background and two shared VIC-II colors.  Its four
variants supply the semantic role patterns and optional local-color priority
rules used by the existing role-aware optimizer.  Samples must be exactly 8x8
and role maps must be `L` or `P` images.  The normal pair-collapse rule still
applies: split role pairs are rejected unless that profile variant explicitly
allows the base optimizer to resolve them.

## Emitted assets

`C64TileLutBundle.artifacts()` returns bytes without writing files:

- `*.charset.bin` — exactly 2 KiB: up to 256 eight-byte VIC-II characters,
  followed by zero padding.
- `*.characters.lut.bin` — one character index byte per fixed-stride lookup
  entry.
- `*.colors.lut.bin` — one legal color-RAM byte per entry: `$08`–`$0F`
  selects multicolor characters and `$00`–`$07` selects hires characters
  while the screen remains in VIC-II multicolor text mode.
- `*.validity.lut.bin` — one byte per entry, `0` or `1`; this is required
  because character index zero is valid.
- `*.profiles.bin` — three bytes per profile in sorted profile order:
  `$D021` background, `$D022` shared color, `$D023` shared color.
- `*.metadata.json` — canonical path-free JSON with the profile descriptors,
  source fingerprints, byte counts, layout contract, and SHA-256 for every
  binary artifact.

`bundle.artifact_hashes` additionally hashes the canonical metadata itself.
The metadata deliberately does not contain host paths.

The charset's hard limit is the VIC-II's full **256 characters / 2 KiB**.  The
helper has no separate 64-character HUD or UI cap.  If more than 256 unique
packed characters are needed, construction fails before returning any bundle.

## Determinism and conflict policy

The builder normalizes a sample to RGB source bytes and raw 8-bit role-map
bytes, sorts profiles and keys, packs through the established role-aware API,
and assigns unique packed characters in lexicographic byte order.  Equivalent
input ordering therefore emits byte-identical assets and metadata.

Repeating a key with identical normalized source and role-map bytes is allowed
and resolves to one entry.  Repeating it with different normalized bytes is an
error, even if the current color policy would happen to pack both to the same
target character.  That prevents order-dependent or silently discarded source
variants.

`C64TileLutSample(target_mode="hires")` preserves all eight horizontal source
pixels as a 1bpp character. `hires_background_role` selects the transparent
semantic role and `hires_color` selects the foreground color. Hires and
multicolor samples share one deduplicated charset, allowing sharp fonts and
HUD glyphs alongside four-color scene tiles.

## Scope and provenance

This is an internal extension of ARDK's existing C64 role-aware screen backend
at parent commit `4df331bfd76f715a427f86a113d99b754c97dcb7`.  It directly
uses `tools/pipeline/c64_screen_bakeoff.py`, which delegates legal character
packing to `tools/pipeline/c64_screen.py` and `tools/pipeline/c64_export.py`.
No external implementation or copyrighted game data was copied.  Reuse mode:
direct internal extension.
