# Experimental ARDK native 32X room backend

This backend accepts normalized tiles and native descriptors. It
does not extract a game room, parse SNES mappings, create screenshots, or prove
Zelda integration. It imports ARDK's existing pinned
`pipeline.snes_genesis_scene.load_pinned_scene_manifest` rather than copying a
parser. Inspected ARDK revision `5ef22e28f7a3446e82dd826a6c852bef009cf9f8`,
MIT, copyright 2026 Eric Steenwerth; see `LICENSE` and
`THIRD_PARTY_LICENSES.md`. The declared revision in
metadata is supplied by the caller and is not independent checkout verification.
The CLI loads its adjacent backend under ARDK's `pipeline` package. Do not treat
the supplied revision as a verified pin: the caller must check the checkout,
source state, parser and dependencies independently.

```powershell
python tools/convert_native32x_room.py `
  --manifest path/to/manifest.json --manifest-sha256 <sha256> `
  --atlas path/to/source-atlas.bin --ardk-revision 5ef22e28f7a3446e82dd826a6c852bef009cf9f8 `
  --output-dir path/to/new-output
```

Dry run prints validated metadata and writes nothing. Pass `--write` to create
the output directory and five payload/metadata files; it must not already
exist, and its parent must exist. A write failure may leave a partial new
directory; inspect it before retrying. `metadata.json` hashes the CLI as well
as the backend and parser. No CLI is installed in the ARDK checkout by this
staging operation.

`convert(manifest_path, manifest_sha256, atlas_path, ardk_revision)` returns
an immutable `Bundle` of byte strings; it performs no writes. Import this file
as `pipeline.native32x_room` under the actual ARDK package. The existing ARDK
parser supplies pinned-hash, duplicate-key and bounded parsing; its 256 KiB,
32768-node and per-collection limits remain in force. Inputs are a hash-pinned
JSON/YAML manifest and raw atlas of 1..65536 row-major 8x8 tiles, 64 bytes
per tile, bounded by 4 MiB. Source bytes are palette-relative indices and zero
means transparent. The exact manifest structure is:

```json
{"schema":"ardk.native32x.room.v1","atlas_sha256":"<sha256>",
 "width":32,"height":32,
 "descriptors":[{"tile":0,"palette_base":0,"rank":0,"flip":0},
                {"tile":1,"palette_base":16,"rank":7,"flip":1}],
 "layers":[["1024 integer handles"],["1024 integer handles"]]}
```

The arrays shown symbolically must contain actual integers. Width and height
are independently 32 or 64 tiles; the two row-major layers share dimensions.
There are 1..2048 descriptors. A handle indexes that array. Layer 0 requires
rank 0; layer 1 requires 7 or 11. Flip bit 0 is horizontal, bit 1 vertical.
Source index 0 stays transparent. Every nonzero index is added to palette_base
offline and must fit 1..255. Opaque index 0 cannot be represented; producers
must establish transparency semantics and reject unsupported sources.

The result consists of four ROM payloads, each aligned to at least 4 bytes:

- `atlas`: deduplicated 64-byte tiles containing final palette indices.
- `descriptors`: 8-byte big-endian `>IBBBB` records: atlas byte offset,
  reserved zero, rank, flip, actual maximum output index. No palette addition
  is needed at runtime.
- `layers[0]` and `layers[1]`: each contains width*height big-endian uint16
  descriptor handles. Copy these into writable native state at room load.

The sum of these four payloads must not exceed 4 MiB; this is a format cap,
not evidence that the cartridge has that much free space. Metadata records
source, output, parser and backend SHA-256 hashes, dimensions and counts.
Consumers must validate lengths, record offsets, reserved bytes, maxima,
indices, ranks, handles and alignment, and establish immutable pixel lifetime.
Palette identity, room/save variants, mutation patches, live sprites, bank
invalidation, total ROM/RAM fit and physical-hardware validation remain the
consumer's obligations. The game may use color index 0 as its backdrop but
this format cannot draw an opaque index-0 pixel.
