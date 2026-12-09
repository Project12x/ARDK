# ARDK 32X sprite backend

This ARDK Python pipeline backend consumes an already normalized 8bpp atlas
and explicit ordered frame records, and emits versioned 32X sprite data. It
does not parse Zelda assets or SNES address mappings. It is currently staged
for synthetic testing and is not integrated into ARDK or Zelda; no game data
is included. Outputs belong in an owner-authorized, ignored build directory.

## Inputs

The atlas is nonempty row-major 8x8 tiles, exactly 64 bytes per tile, at most
4 MiB. There may be at most 2,048 frames and 2,048 draw records total; ARDK's inherited parser also
limits the manifest to 256 KiB, 32,768 nodes and 8,192 items per collection.
Whitespace counts toward the byte limit. A strict hash-pinned JSON/YAML
manifest has exactly these fields:

```json
{"schema":"ardk.native32x.sprite.v2","atlas_sha256":"<64 hex digits>",
 "frames":[{"id":0,"name":"walk","records":[
   {"tile":0,"x":-2,"y":3,"rank":10,"flip":1,"palette_base":128}]}]}
```

Frame IDs are unique integers from 0 to 2047; names are unique identifiers of
1..64 ASCII letters, digits or underscores, starting with a letter or underscore.
Frame order and each frame's front-to-back record order follow the manifest.
Frame IDs may be sparse, and a present frame may have zero records. Coordinates
are signed 16-bit offsets from the consumer's actor anchor to the tile's top-left
pixel: positive x goes right and positive y goes down. The consumer supplies the
anchor and orders actors globally; record order only orders tiles within one
frame. The exporter does not resolve ordering between actors. Rank is
2, 6, 10, or 14; flip bit 0 is horizontal and bit 1 vertical. Index zero is
transparent *before* adding the palette base; nonzero source index plus base
must fit 0..255. The global 32X palette is consumer-supplied. This backend does
not quantize colors, emit a Genesis SAT or assume Genesis palette lines.

## Output contract

`atlas.bin` is the exact pinned input. `frames.bin` is an indexed table from
ID 0 through the highest supplied ID. Each entry is 8-byte big-endian `>IHH`:
byte offset into `records.bin`, record count, reserved zero. A missing ID is
`0xffffffff, 0, 0`; an empty present frame has a real offset and count zero.
`metadata.json` maps IDs to names in `frame_names`; a game
build may generate compile-time name constants. Runtime lookup by numeric ID is
O(1): check ID against `frame_table_entries`, read entry `frames + 8*id`,
reject the sentinel, then use its byte offset and count.

Each `records.bin` entry is 12 bytes,
big endian `>IhhBBBB`: byte offset into atlas, x, y, rank, flip, default
palette base, and verified maximum source index. The consumer may select a
different priority or palette base for a frame without converting pixels; it
must still require rank in the permitted set and `base + maximum <= 255`.
It must test source index zero before adding the base. Align the ROM base of
all three binaries to at least 4 bytes (e.g. SH-2 GAS `.align 2`). Before use,
the C consumer must validate table length, frame offset and count against the
record payload length, reserved fields, tile offsets against atlas length and
record fields; decode the byte order explicitly or use an ABI-verified big-endian
reader. Do not cast packed bytes to a C struct without alignment and static
size/offset checks. `metadata.json` records
both source hashes, output hash, sizes, declared ARDK revision and SHA-256 of
the imported parser, backend and companion CLI source files. A declared
revision is not verification of the whole ARDK checkout; the consuming build
must separately pin/check the checkout, source/dependency set and output hashes.
The 4 MiB per-atlas cap is a parser limit, not proof that atlas plus game code,
records, and other assets fit the target's total cartridge address budget.

Dry run is the default. The write mode creates a new output directory and
refuses existing destinations; an I/O failure can leave a partial new
directory, which the caller must inspect before retrying.

```powershell
$env:PYTHONPATH = 'tools'
python -m unittest discover -s tools/pipeline/tests -p 'test_native32x.py'
```

Invoke the CLI from the ARDK checkout with:

```powershell
python tools/convert_native32x.py --manifest path/to/manifest.json --manifest-sha256 <sha256> --atlas path/to/atlas.bin --ardk-revision dfd4083df4762a0c983033d7336c10ab116bf457 --output-dir path/to/new-output
```

Pass `--write` only for a new output directory. No preview or media is created.

## Provenance and limits

The candidate imports the existing public `load_pinned_scene_manifest` from
`tools/pipeline/snes_genesis_scene.py` in ARDK at the declared candidate source
revision `dfd4083df4762a0c983033d7336c10ab116bf457`; no planar decoder or
manifest parser was copied. ARDK root license is MIT, Copyright 2026 Eric
Steenwerth; its `THIRD_PARTY_LICENSES.md` records the upstream MIT decoder
provenance. The parser module still carries a Genesis-specific name and error
type: factoring a neutral public manifest module is an ARDK integration task.
ARDK metadata identifies files read at conversion time, not a tested consumer
pin; freeze the checkout during conversion and verify the complete input set.
The owner-supplied source and generated game data have separate rights.
Importing `pipeline` executes ARDK's broad package initializer, which imports
modules using Pillow and NumPy; those dependencies are inherited even for JSON
input. YAML input additionally requires PyYAML. A lightweight neutral parser
module inside ARDK would reduce this coupling; it is not included or duplicated
by this backend. The synthetic tests use temporary directories and remove them
on cleanup.

No runtime reader, room exporter, palette solver, clipping, or hardware
acceptance is provided. This backend is not wired into Zelda. Static
ordered frame records are a format building block, not proof that Link equipment,
layer priority, global actor ordering, or mutable gameplay state are covered.

## CPS3 16x16 cell input

`tools/importers/cps3_cells.py` converts a decoded CPS3 cell set into this backend. It does
not parse the CPS3 graphics ROM: the caller supplies an indexed (mode P) 8bpp sheet per
frame, already decoded, plus a hash-pinned `ardk.cps3.cells.v1` manifest.

```json
{"schema":"ardk.cps3.cells.v1",
 "frames":[{"id":0,"name":"walk","palette_base":64,"flip":0,"x":-8,"y":-32,"image":"frame0.png"}]}
```

Each 16x16 cell is split into four 8x8 tiles in top-left, top-right, bottom-left,
bottom-right order, and the atlas, records and frame table are serialized by
`pipeline.native32x`; the importer does not reimplement the bundle format. Index zero is
transparent before `palette_base` is added. `rank` defaults to 10 and may be overridden per
frame. A frame owns every cell in its sheet, so a 32x32 sheet composes one 32x32 sprite.

```powershell
$env:PYTHONPATH = 'tools'
python tools/importers/cps3_cells.py --input cells.json --input-sha256 <sha256> `
  --ardk-revision <40-hex> --output-dir out --write
```

Limits: tiles are emitted 1:1 (the 32X consumer applies the CPS3 per-axis zoom), the input
must be indexed, tiles are not deduplicated, and no palette solving or quantization is done.
The cell origin is `(x+8, y+8)` from the frame anchor; pre-adjust x/y for a different source
convention. Tests: `python -m unittest discover -s tools/pipeline/tests -p 'test_cps3_cells.py'`.
