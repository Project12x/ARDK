# Exact NES 2bpp to Layered C64 Hires Sprites

**Version:** 1.1

**ARDK release:** 3.5.1

**Last updated:** 2026-07-16

`tools/convert_nes_c64_sprites.py` converts a hash-pinned raw NES 2bpp tile
extract into exact 16x16 indexed frames represented by three co-located C64
hires sprites. It is a source-blind asset converter: the tool receives only the
authorized extract and a declarative layout manifest.

The converter never resizes, crops, antialiases, dithers, merges colors, or
uses C64 multicolor mode. Before splitting a frame into target planes, it
requires the assembled 256 indexed bytes to match that frame's independently
supplied `indexed_sha256`. It then reconstructs the indexed frame from the
generated planes and verifies the same hash again before any artifact can be
written.

## CLI

Conversion is a dry run by default. The manifest SHA-256 is supplied outside
the manifest so the exact manifest file can itself be pinned.

```bash
python tools/convert_nes_c64_sprites.py \
  --input private/synthetic_input.chr \
  --manifest private/synthetic_layout.json \
  --manifest-sha256 <64-hex-manifest-sha256> \
  --output-dir generated/synthetic_actor \
  --no-dry-run
```

The source SHA-256 is declared in the manifest. A successful write emits:

- `<asset>.sprites.bin`: frame-major, then layer-major 64-byte blocks;
- `<asset>.sprites.inc`: ca65 labels, data, pointer constants, palette
  constants, and link-time placement assertions;
- `<asset>.sprites.metadata.json`: deterministic output hashes, provenance,
  addresses, pointers, independent/assembled/reconstructed frame hashes,
  reference-verification status, and mapped C64 colors.

These generated derivatives are ignored by the repository patterns. Keep the
raw input and private manifest outside version control.

## Strict manifest contract

JSON, YAML, and YML are accepted. YAML support requires PyYAML. The schema is
strict: missing, unknown, and duplicate keys are rejected recursively so an
unsupported or ambiguous operation cannot be silently accepted. YAML aliases
are disabled. Parser and schema failures report only safe field/type and line/
column context; they do not reproduce manifest source lines or supplied values.

This generic eight-frame example uses synthetic names and placeholder hashes:

```json
{
  "schema": "ardk.nes2bpp-c64-layered-hires.v2",
  "asset": "synthetic_actor",
  "source": {
    "format": "nes-2bpp",
    "sha256": "<64-hex-source-sha256>"
  },
  "requirements": {
    "exact_frame_count": 8
  },
  "conversion": {
    "tile_width": 8,
    "tile_height": 8,
    "frame_width": 16,
    "frame_height": 16,
    "transparent_index": 0,
    "opaque_indices": [1, 2, 3],
    "bit_order": "msb-left",
    "plane_order": "low-then-high",
    "resize": false,
    "dither": false,
    "merge_colors": false,
    "sprite_mode": "hires",
    "placement": "top-left",
    "padding": "transparent"
  },
  "frames": [
    {"name": "frame_00", "tiles": [0, 1, 2, 3], "flip_horizontal": false, "indexed_sha256": "<64-hex-indexed-reference-sha256>"},
    {"name": "frame_01", "tiles": [4, 5, 6, 7], "flip_horizontal": false, "indexed_sha256": "<64-hex-indexed-reference-sha256>"},
    {"name": "frame_02", "tiles": [8, 9, 10, 11], "flip_horizontal": false, "indexed_sha256": "<64-hex-indexed-reference-sha256>"},
    {"name": "frame_03", "tiles": [12, 13, 14, 15], "flip_horizontal": false, "indexed_sha256": "<64-hex-indexed-reference-sha256>"},
    {"name": "frame_04", "tiles": [0, 1, 2, 3], "flip_horizontal": true, "indexed_sha256": "<64-hex-indexed-reference-sha256>"},
    {"name": "frame_05", "tiles": [4, 5, 6, 7], "flip_horizontal": true, "indexed_sha256": "<64-hex-indexed-reference-sha256>"},
    {"name": "frame_06", "tiles": [8, 9, 10, 11], "flip_horizontal": true, "indexed_sha256": "<64-hex-indexed-reference-sha256>"},
    {"name": "frame_07", "tiles": [12, 13, 14, 15], "flip_horizontal": true, "indexed_sha256": "<64-hex-indexed-reference-sha256>"}
  ],
  "palette": {
    "converter": "ardk-palette-converter",
    "source_format": "nes",
    "target_format": "c64",
    "c64_palette": "vice-3.10-colodore-pal",
    "variants": {
      "variant_a": {
        "source_values": [22, 39, 48],
        "target_values": [2, 8, 1]
      }
    }
  },
  "target": {
    "vic_bank_start": "$4000",
    "reservation_start": "$5800",
    "reservation_end": "$67FF",
    "allocation_start": "$5800",
    "allocation_end": "$5DFF",
    "ca65_segment": "SPRITES"
  }
}
```

NES decoding is explicit: each tile is 16 bytes, bytes 0-7 are the low
bitplane, bytes 8-15 are the high bitplane, and bit 7 is the leftmost pixel.
The four frame tiles are top-left, top-right, bottom-left, bottom-right.
`flip_horizontal` mirrors the completed 16x16 frame, not individual tiles.
`requirements.exact_frame_count` is generic and manifest-declared; the player
profile pins it to 8. Missing and extra frames are rejected. Every frame must
carry an independent SHA-256 of its canonical 16x16 indexed byte sequence.

`opaque_indices` defines layer order. Each frame must use exactly those three
indices plus the one transparent index. For every palette variant,
`source_values` has the same layer order. ARDK's existing NES-to-C64 palette
converter must calculate the pinned `target_values`, and all three target
values must remain distinct.

Every output mask begins at `(0, 0)` in a 24x21 sprite. Columns 16-23 and rows
16-20 are required to remain transparent. Each plane packs three bytes per row
with its left pixel in bit 7, followed by one zero byte, for exactly 64 bytes.

The allocation must use complete 64-byte blocks wholly inside the declared
reservation and the supported `$5800-$67FF` range. `allocation_end` must match
the exact non-deduplicated size: three blocks per frame. Pointer values are
calculated relative to `vic_bank_start`; `$5800` in bank `$4000` is pointer
`$60`.

The generated ca65 include selects the declared segment and asserts that the
linker places its first byte at `allocation_start`. The consuming project must
define that segment at the declared address. The converter deliberately does
not generate or modify an ld65 linker configuration.

Frame names, palette variant names, and every emitted ca65 symbol are checked
for case-insensitive collisions before emission.

## Resource limits

Manifest/source reads, tile count and tile index, parsed depth/collection/
string/node counts, frame and palette-variant counts, and binary output size
are bounded. Defaults accommodate the eight-frame player profile. The Python
API accepts a `LayeredSpriteLimits` instance; the CLI exposes matching
`--max-manifest-bytes`, `--max-source-bytes`, `--max-tile-count`,
`--max-tile-index`, `--max-manifest-depth`, `--max-collection-items`,
`--max-string-chars`, `--max-manifest-nodes`, `--max-frames`,
`--max-palette-variants`, and `--max-output-bytes` overrides. Overrides may
lower or raise defaults only within compiled safe maxima; the complete sprite
reservation still caps binary output at 4096 bytes and 21 three-layer frames.

## Python API

The low-level exact operations and the artifact pipeline are available from
`pipeline.c64_layered_sprite`:

```python
from pathlib import Path
from pipeline.c64_layered_sprite import (
    LayeredSpriteLimits,
    convert_pinned_files,
    write_bundle,
)

bundle = convert_pinned_files(
    Path("private/synthetic_input.chr"),
    Path("private/synthetic_layout.json"),
    "<64-hex-manifest-sha256>",
    limits=LayeredSpriteLimits(max_frames=8),
)
write_bundle(bundle, Path("generated/synthetic_actor"))
```

The low-level `split_indexed_frame` and `reconstruct_indexed_frame` helpers
also support exact 8×8, 8×16, 16×8, and 16×16 frames with one to three opaque
source indices. The manifest converter deliberately retains its stricter
three-layer 16×16 contract; narrow or sparse objects can use the helpers to
avoid C64 multicolor width doubling and omit empty hardware-sprite planes.

## Provenance and privacy

Reports and metadata contain hashes, sizes, target addresses, frame names,
independent-reference verification records, output layer hashes, and mapped
C64 indices. They do not contain raw source bytes, reference pixels,
tile-layout indices, or raw source palette values. Output has no timestamps or
absolute paths, so identical pinned inputs produce identical artifacts in
different directories.

## Reference implementation record

- Upstream repository: ARDK origin (configured as `D:\Code\RetroDev\ardk` at
  inspection time)
- Pinned commit: `4c86e7ed9c4fd0d4c4d15891f8848f72d2a365a9`
- License: MIT, as declared by the upstream `README.md`
- Files inspected: `tools/pipeline/c64_export.py`,
  `tools/pipeline/platforms.py`, `tools/pipeline/palette_converter.py`,
  `tools/convert_c64_charset.py`, `tools/convert_palette.py`, and
  `tools/pipeline/tests/test_c64_backend.py`
- Reuse mode: direct adaptation of the existing MSB-left C64 packing and
  63-byte-plus-zero-pad patterns; pattern reuse for palette conversion,
  deterministic ca65 emission, dry-run CLI behavior, and tests
- Hardening reuse mode: local integration. The pinned reference predates the
  layered manifest and has no compatible strict parser, resource-limit, exact
  profile-count, or independent frame-reference implementation to port.

No external game source, ROM disassembly, private asset, or private manifest
was inspected or incorporated.
