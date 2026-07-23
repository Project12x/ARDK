# SNES-to-Genesis Scene Bundles

ARDK can convert exact, hash-pinned SNES planar graphics and CGRAM extracts
into a Genesis-native scene bundle. This backend is intended for research
ports, asset studies, and reproducible vertical slices. It does not know ROM
addresses, game-specific tables, or Zelda-specific layouts; extraction stays
in the consuming project.

## Contract

The converter accepts mixed SNES 2bpp, 3bpp, and 4bpp tile blobs plus SNES
little-endian BGR555 palette blobs. A strict manifest selects and orders tiles,
assigns complete 16-color Genesis palette slots, fills one rectangular plane
map, and declares zero to 80 hardware sprites.

Planar sources use native SNES byte layout: each row's plane 0/1 bytes are
adjacent, 3bpp plane 2 follows the first 16 bytes, and 4bpp plane 2/3 row pairs
follow them; bit 7 is the left pixel. A raw VRAM capture must therefore
serialize each SNES VRAM word low byte then high byte in increasing word order.

It emits exactly six artifacts:

- `<asset>.tiles.bin`: 32 bytes per Genesis 4bpp tile, left pixel in the high
  nibble. Upload this at `target.vram_tile_base`.
- `<asset>.cram.bin`: all four 16-color CRAM slots, 128 bytes, big-endian.
- `<asset>.map.bin`: big-endian Genesis name words in row-major order. The
  metadata carries its exact width and height.
- `<asset>.sat.bin`: 8-byte SAT records with automatic links for SAT index base
  zero. Multi-tile sprite patterns are interpreted in Genesis vertical-first
  (column-major) order. A scene with zero logical sprites still emits one
  offscreen link-zero record so uploading it terminates and masks a stale SAT.
- `<asset>.metadata.json`: source pins, policies, provenance, counts, and exact
  hashes without local paths or timestamps. It also contains a
  `ardk.genesis-scene-deployment.v1` runtime section with complete occupied
  CRAM-bank ranges and normal/shadow/highlight palette analysis.
- `<asset>.preview.png`: a preview rendered by decoding the five target
  payloads above, not by rendering source RGB pixels.

Palette color code zero is see-through for both scroll planes and sprites, as
specified by Sega's
[Genesis Software Manual](https://nemesis.hacking-cult.org/MegaDrive/Documentation/GenesisSoftwareManual.pdf).
A transparent plane pixel reveals `target.backdrop_cram_index` in this
one-plane preview and never blocks a sprite. Low-priority sprites remain behind
opaque high-priority plane pixels, and lower SAT indices win sprite overlap.

## CLI

The CLI is dry-run by default:

```bash
python tools/convert_snes_genesis_scene.py \
  --source title_tiles=extract/title.3bpp \
  --source title_cgram=extract/title.cgram \
  --manifest scenes/title.json \
  --manifest-sha256 <64-hex-sha256> \
  --output-dir generated/title
```

Add `--no-dry-run` only after the report is correct. Every manifest source name
must have exactly one `--source NAME=PATH` binding; missing, duplicate, and
extra bindings fail before conversion.

## Manifest v1

All objects use exact keys. Unknown keys are rejected. JSON duplicate keys,
YAML duplicate keys, and YAML aliases are rejected.

```json
{
  "schema": "ardk.snes-genesis-scene.v1",
  "asset": "title_scene",
  "sources": {
    "tiles2": {
      "format": "snes-planar-2bpp",
      "sha256": "<source hash>"
    },
    "tiles3": {
      "format": "snes-planar-3bpp",
      "sha256": "<source hash>"
    },
    "cgram": {
      "format": "snes-cgram-le",
      "sha256": "<source hash>"
    }
  },
  "requirements": {
    "tile_count": 5,
    "map_entries": 4,
    "sprite_count": 1,
    "target_preview_rgb_sha256": null
  },
  "conversion": {
    "tile_width": 8,
    "tile_height": 8,
    "bit_order": "msb-left",
    "genesis_nibble_order": "high-left",
    "palette_quantization": "nearest-5to3",
    "snes_index_policy": "identity",
    "resize": false,
    "dither": false,
    "deduplicate": false
  },
  "tiles": [
    {"source": "tiles2", "index": 0},
    {"source": "tiles3", "index": 0},
    {"source": "tiles3", "index": 1},
    {"source": "tiles3", "index": 2},
    {"source": "tiles3", "index": 3}
  ],
  "palettes": [
    {
      "name": "title",
      "source": "cgram",
      "first_color": 0,
      "color_count": 16,
      "target_slot": 0
    }
  ],
  "map": {
    "width": 2,
    "height": 2,
    "entries": [
      {"tile": 0, "palette": 0, "priority": false, "h_flip": false, "v_flip": false},
      {"tile": 0, "palette": 0, "priority": false, "h_flip": true,  "v_flip": false},
      {"tile": 0, "palette": 0, "priority": false, "h_flip": false, "v_flip": true},
      {"tile": 0, "palette": 0, "priority": false, "h_flip": true,  "v_flip": true}
    ]
  },
  "sprites": [
    {
      "x": 8,
      "y": 8,
      "width_tiles": 2,
      "height_tiles": 2,
      "tile": 1,
      "palette": 0,
      "priority": true,
      "h_flip": false,
      "v_flip": false
    }
  ],
  "target": {
    "vram_tile_base": 1,
    "horizontal_mode": "H40",
    "display_height": 224,
    "preview_width": 32,
    "preview_height": 32,
    "backdrop_cram_index": 0
  }
}
```

`tiles` is deliberately an explicit target-order list. A consumer can mix
source depths and reorder a source object's row-major tile set into Genesis
sprite column-major order without teaching ARDK about that game's object
format. `map.entries[].tile` and `sprites[].tile` are local indices into this
list; ARDK adds `target.vram_tile_base` while packing target words.

`map.width` and `map.height` describe the emitted rectangular map fragment and
its row stride. Dimensions such as the small example above are not complete
VDP plane sizes; upload them with a row-stride-aware rectangular map API. A
consumer that wants a full plane image should declare and fill a hardware-legal
32-, 64-, or 128-tile plane shape within the VDP's 4096-cell limit. SAT links
assume the records are installed starting at hardware SAT entry zero.

`target.horizontal_mode` is mandatory. `H32` permits at most 64 sprites, 16
sprites and 256 sprite pixels per scanline, and previews up to 256 pixels wide.
`H40` permits 80, 20, 320, and 320 respectively. `target.display_height` is
224 or 240 and bounds scanline validation; the preview may be a smaller crop.
ARDK rejects a manifest whose SAT would exceed these target-mode limits rather
than previewing sprites the VDP would drop.

Each palette declaration copies exactly 16 consecutive SNES colors into one
unique target slot. `nearest-5to3` uses `(channel5 * 7 + 15) // 31` and usually
gives the closest hardware level. `truncate-msb` uses `channel5 >> 2` for
projects that require the traditional raw-converter policy. The selected
policy is mandatory and recorded in metadata.

`conversion.snes_index_policy` is also mandatory. `identity` copies decoded
SNES palette indices directly. `nonzero-high-bit` keeps index zero transparent
and maps each nonzero 2bpp/3bpp index into the target palette's upper bank
(`1..7` becomes `9..15`); it also moves the corresponding source palette
colors into entries `9..15`, leaving target entries `1..8` clear. This makes
source-engine conventions such as a 3bpp high-palette upload explicit and
reproducible rather than hiding them in a project-local tile rewrite. The
policy is rejected for 4bpp input, whose
indices already occupy the full Genesis range.

Set `requirements.target_preview_rgb_sha256` to `null` only while bootstrapping
a layout. The dry-run report provides the canonical raw-RGB hash. Inspect the
preview, copy that hash into the manifest, recompute the manifest pin, and then
require it for integration. A non-null mismatch fails before any files are
written.

The runtime deployment section follows the same boundary. A verified non-null
preview pin makes it `runtime-ready`; a null pin makes it
`proof-only-unapproved`. Runtime consumers must reject the latter. The
deployment records complete 16-color bank ranges because those are stable VDP
residency units. Shadow/highlight output is analyzed under all three DAC curves,
but register-12 activation and control-color/priority composition remain
consumer-owned and disabled by default.

## Reference provenance

The implementation was checked against permissively licensed, pinned source:

- `snesrev/zelda3` at
  `fbbb3f967a51fafe642e6140d0753979e73b4090`: close-port of SNES planar decode
  conventions from `assets/sprite_sheets.py`.
- `Optiroc/SuperFamiconv` at
  `d903daf1b74c9ec6db7949fe62af2f0b58bdc23b`: pattern-only cross-check of tile,
  palette, and map handling. Its Mega Drive output byte conventions are not
  used as golden target bytes.
- `Stephane-D/SGDK` at
  `9c26b394f100744814863e44ecf8ec065aafb279`: close-port/pattern verification
  of high-nibble-left packing in `ImageUtil.java` and vertical-first sprite
  ordering in `Tileset.java`; `sprite_eng.h` and `vdp_spr.h` verify the H32/H40
  total, per-scanline, and pixel limits.

All three are MIT-licensed. Full notices and exact inspected paths are in
[`THIRD_PARTY_LICENSES.md`](../THIRD_PARTY_LICENSES.md). Nintendo ROMs and
derived game assets are inputs/outputs owned by their respective rightsholders;
they are not covered by ARDK's MIT license.

## v1 boundaries

This exact bridge does not decompress a ROM, discover game-specific addresses,
merge colors, or optimize a scene that exceeds Genesis limits. It emits one
rectangular target map plus a SAT and accepts at most four complete target
palette slots. SNES frames using two independently layered background maps or
more than four simultaneously relevant palette lines need a separate captured
scene adapter and an explicit palette/layer-reduction or precomposition stage
before this v1 backend can represent them honestly.
