# Console Capability Registry

Status: built and tested in ARDK 3.8.0.

Canonical data: `profiles/capabilities/console_registry.v1.json`

Python API: `tools/configs/console_registry.py`

## Purpose

ARDK workflows must agree on hardware facts without assuming that every target
looks like one flat tile-and-palette console. The registry is the shared boundary
for palette planning, asset generation, exporters, validators, build tooling, and
emulator-oriented diagnostics.

The first slice consolidates the facts needed by the current Genesis work and
proves the model with Sega CD, 32X, NES, SNES, and Game Boy targets. Existing
legacy tables remain compatibility surfaces while they are migrated; they are no
longer the architecture to extend.

## Data Boundaries

Each component keeps four namespaces separate:

- `hardware_envelope`: physical display, memory, compute, and audio domains.
- `format_contracts`: native tile, palette, sprite, or framebuffer encodings.
- `policy_defaults`: ARDK choices such as practical budgets and preferred modes.
- `integrations`: exporter, toolchain, and emulator identifiers.

Display contracts link to namespaced resource domains rather than repeating
unrelated memory totals. For example, `genesis.vdp` points to `genesis.vram`
and `genesis.cram`; the loader proves that their byte, entry, bank, word, and
color geometry agrees. This makes the same hardware envelope usable by an
asset exporter, palette planner, runtime allocator, or emulator diagnostic
without forcing those workflows to share implementation code.

The `genesis.vdp` graphics contract also carries the hardware
shadow/highlight capability: VDP register 12 bit 3, the four sprite
control-color indices, and the exact normal/shadow/highlight RGB8 DAC curves.
Because Sega CD and 32X compositions reuse that display domain, every workflow
sees the same validated capability instead of maintaining console-specific
copies. The registry describes support; scene policy still decides whether to
enable it.

For example, the Genesis VDP has 64 KiB of VRAM and 2,048 addressable tile
indices. ARDK's 1,600-tile practical art budget is policy. Likewise, the roughly
7,500-byte NTSC H40 DMA budget is a conservative workflow default, not a new
silicon limit.

Game art direction remains outside this registry. Mood, palette language,
dithering taste, and protected ramps belong in game/scene profiles.

## Components and Targets

A component owns namespaced capability domains. A target is an ordered,
validated composition containing exactly one base console and zero or more
compatible add-ons.

| Canonical target | Components | Display domains |
|---|---|---|
| `genesis` | `genesis` | `genesis.vdp` |
| `genesis+sega_cd` | `genesis`, `sega_cd` | `genesis.vdp` |
| `genesis+sega_32x` | `genesis`, `sega_32x` | `genesis.vdp`, `sega_32x.framebuffer` |
| `genesis+sega_cd+sega_32x` | all three | `genesis.vdp`, `sega_32x.framebuffer` |
| `nes` | `nes` | `nes.ppu` |
| `snes` | `snes` | `snes.ppu` |
| `game_boy` | `game_boy` | `game_boy.ppu` |

Aliases such as `Mega Drive`, `MD`, `Sega CD`, `Mega-CD`, `32X`, `SFC`, and
`DMG` resolve to canonical targets. Normalization is limited to case, outer
whitespace, and runs of spaces/hyphens/underscores. It never fuzzy-matches a
misspelling to some other machine.

Component order and alias spelling cannot change target serialization:

```python
from tools.configs.console_registry import compose_console_target

target = compose_console_target("32x", "mega-cd", "mega drive")
assert target.target_id == "genesis+sega_cd+sega_32x"
assert target.component_ids == ("genesis", "sega_cd", "sega_32x")
```

The combined Sega CD + 32X target is marked experimental policy. The hardware
composition is representable, but each build/emulator workflow must still prove
its own support.

## Display Domains Are Not Flattened

Sega CD adds program RAM, Word RAM, PCM/CDC/backup memory, a sub-CPU, stamp
engine, PCM audio, and CD-DA. It does not add a new final display. Its target
therefore exposes the Genesis VDP unchanged.

32X adds an overlay framebuffer producer with indexed, direct RGB555, and RLE
modes. It does not turn Genesis CRAM into a 256-entry palette. A 32X target has
two independent display domains and no implicit default:

```python
from tools.configs.console_registry import get_console_target

target = get_console_target("32x")

# Explicitly choose the tile/CRAM workflow.
md = target.get_display_domain("genesis.vdp")

# Or choose the framebuffer workflow.
mars = target.get_display_domain("sega_32x.framebuffer")
```

Calling `target.get_display_domain()` without a selector raises
`AmbiguousDisplayDomainError` for 32X targets. This is intentional protection
against inventing a synthetic maximum of unrelated hardware.

Each 32X framebuffer bank is 131,072 bytes: a 256-word/512-byte line table plus
65,280 payload words. At 320 pixels wide, an indexed 8-bit 224- or 240-line
frame fits. Direct RGB555 can hold only 204 unique full-width lines, so neither
a 320x224 nor 320x240 direct frame fits in one bank without line reuse or a
different rendering plan. RLE uses one 16-bit record per run—an 8-bit
stored-plus-one length and an 8-bit palette index—so its fit is explicitly
content-dependent. The 240-line modes are PAL-only; 224-line modes are valid in
both NTSC and PAL workflows.

Transparency is also domain/layer specific. The registry records Genesis plane,
sprite, and backdrop behavior separately rather than reducing it to one Boolean.

## Workflow API

```python
from tools.configs.console_registry import (
    canonical_json,
    get_console_registry,
    get_console_target,
)

registry = get_console_registry()
target = get_console_target("Sega CD")

assert target.target_id == "genesis+sega_cd"
assert target.display_domain_ids == ("genesis.vdp",)

graphics = target.get_display_domain().capabilities["graphics"]
assert graphics["palettes"]["banks"] == 4

# Stable manifest/log/cache representation.
payload = canonical_json(target)
digest = target.digest
```

Registry and target objects are immutable. `to_dict()` returns a defensive,
JSON-native copy so a consumer cannot mutate shared process state.

Unknown target names raise `UnknownConsoleError`. Invalid component sets raise
`InvalidConsoleTargetError`. There is no fallback target.

### Plane-map limits and fragment layout

Genesis plane maps are now canonical display-domain data rather than a
workflow-local constant. The registry records the six legal complete-plane
cell geometries, the 4,096-cell maximum, 16-bit big-endian name words, and the
tightly packed row-major rectangular-fragment upload contract. Sega CD and 32X
workflows selecting `genesis.vdp` therefore receive the same limits.

Consumers should use the typed projection rather than parse nested JSON:

```python
from tools.configs.console_registry import get_plane_map_capabilities

planes = get_plane_map_capabilities("Sega CD", "genesis.vdp")
layout = planes.fragment_layout(40, 28)

assert layout.plane_columns == 64
assert layout.plane_rows == 32
assert layout.source_row_stride_bytes == 80
assert layout.destination_row_stride_bytes == 128
assert layout.requires_row_stride_copy
```

`smallest_geometry_for()` derives the smallest legal containing plane;
`require_geometry()` validates an explicitly selected complete plane; and
`fragment_layout()` reports byte counts and source/destination row strides.
Fragments that fit within 4,096 cells but cannot fit any legal VDP geometry are
rejected. `SystemCapabilityProfile.from_console_registry()` projects the same
mapping through its `planes` field. The checked-in Genesis profile temporarily
retains its older `scroll_planes`, `fixed_planes`, `plane_sizes_tiles`, and
`tile_attributes` keys as read-only migration aliases.

## Legacy Adapters

`ConsoleTarget.legacy_tile_graphics()` is a one-way adapter for old workflows
that require a flat tile-console shape. It is valid only for an explicitly
selected `tilemap_vdp` domain.

```python
genesis = get_console_target("genesis").legacy_tile_graphics()
assert genesis.max_unique_tiles == 2048
assert genesis.colors_per_palette == 16
```

The adapter refuses a framebuffer domain. For a multi-display 32X target it also
refuses to guess which display the caller meant.

It likewise refuses to merge palette banks that different rendering roles
cannot access. NES, SNES, and Game Boy callers must select a palette access
group:

```python
nes_bg = get_console_target("nes").legacy_tile_graphics(
    palette_access_group="background",
)
nes_obj = get_console_target("nes").legacy_tile_graphics(
    palette_access_group="sprite",
)

from tools.pipeline.art_profiles import SystemCapabilityProfile

gb_obj = SystemCapabilityProfile.from_console_registry(
    "game_boy",
    palette_access_group="sprite",
)
```

An omitted role on those heterogeneous targets raises
`InvalidConsoleTargetError` with code `ambiguous_palette_access_group`; an
unknown role raises `unknown_palette_access_group`. A role projection is a
workflow view, not a whole-scene palette pool—mixed background/sprite planning
should retain both groups and their roles.

Current migrated seams:

- `tools/configs/platform_registry.py` gets aliases and tier identity from the
  canonical target records.
- `tools/configs/platform_limits.py` resolves canonical aliases, unifies Genesis
  and Mega Drive, rejects composite flattening, and no longer falls back to NES.
- `tools/pipeline/cross_platform.py` builds its Genesis exporter `PlatformSpec`
  from `genesis.vdp`.
- `tools/pipeline/platforms.py` loads the intended legacy JSON location and pins
  its shared Genesis facts to the registry.
- `tools/pipeline/art_profiles.py` can create registry-backed system profiles and
  validates the checked-in Genesis profile for drift. Profiles retain canonical
  target, display-domain, and optional palette-access-group references.
- `tools/pipeline/art_optimizer.py` reads registry-backed policy defaults before
  duplicated legacy profile fields, so practical tile budgets cannot vary by
  call site. It also dispatches color snapping by the selected display's
  encoding, including Genesis-VDP workflows on Sega CD and 32X targets.

Both documented import roots (`pipeline`/`configs` and
`tools.pipeline`/`tools.configs`) resolve to one package graph, including
stateful leaf modules. Legacy `PLATFORM_SPECS` values remain real dictionaries;
their checked-in backing JSON is drift-tested against the canonical Genesis
projection so first-use membership and JSON serialization preserve the old API.

Codec implementations and toolchain commands remain local to their workflows.
They should assert against registry facts during migration, then keep byte-exact
golden tests. Hardware capability data must not absorb commands, aesthetics, or
project budgets simply to remove every old dictionary at once.

## Validation Rules

The loader enforces the following invariants before exposing data:

- supported schema ID and positive registry version;
- unique canonical component and target IDs;
- collision-free normalized aliases;
- namespaced domain ownership (`owner.domain`);
- exactly one base component per target;
- explicit add-on compatibility;
- an explicit composition policy when multiple displays are present;
- positive display dimensions and memory sizes;
- tile byte size consistent with width, height, and bit depth;
- valid palette bank geometry and transparency indices;
- complete palette access-group coverage with valid role-specific bank ranges;
  groups may overlap when roles share physical banks;
- display-to-resource links with matching VRAM, palette entry, byte, word, and
  color-space geometry;
- exact framebuffer bank, line-table, payload, pixel-format, direct-color, and
  RLE record geometry;
- unique legal plane geometries, a consistent maximum cell count, byte-aligned
  name words, and the supported row-major rectangular-fragment stride contract;
- format-contract IDs matching the display formats they describe;
- policy tiers and budgets that are valid for the effective target display;
- complete pinned source records and provenance references;
- standard finite JSON values and canonical, ASCII-safe serialization;
- duplicate JSON key rejection and a bounded input size.

Tests additionally pin alias resolution, deterministic component ordering,
immutable/defensive data, canonical serialization, Sega composite boundaries,
exact Genesis/NES/Game Boy/32X display envelopes, import identity, legacy
dataclass behavior, and adversarial resource/policy/provenance drift.

## Reference-Code-First Record

The registry architecture is ARDK-specific, so upstream emulator/tool source is
used as a facts and format oracle rather than copied. A direct source port would
couple workflow-neutral descriptors to emulator device state or converter CLI
structures, an architecture mismatch that would make composition harder.

### ares

- Repository: <https://github.com/ares-emulator/ares>
- Pinned commit: `449b93716fb162632de2fd43bf2eba2064fa43f2`
- License: ISC
- Inspected: `ares/md/vdp/{vdp.hpp,sprite.cpp,color.cpp}`,
  `ares/md/mcd/{mcd.hpp,mcd.cpp,pcm.cpp}`,
  `ares/md/m32x/{m32x.hpp,m32x.cpp,vdp.cpp}`,
  `ares/gb/ppu/{ppu.hpp,ppu.cpp,dmg.cpp}`,
  `ares/fc/ppu/{ppu.hpp,ppu.cpp,sprite.cpp}`, and the corresponding Master
  System/SNES PPU files recorded in `THIRD_PARTY_LICENSES.md`.
- Reuse mode: facts-only/pattern-only; no source copied.

### SGDK

- Repository: <https://github.com/Stephane-D/SGDK>
- Pinned commit: `9c26b394f100744814863e44ecf8ec065aafb279`
- License: MIT
- Inspected: `inc/sprite_eng.h`, `inc/vdp_spr.h`, `inc/pal.h`, `inc/vdp.h`,
  `src/vdp.c`, `inc/vdp_tile.h`, `src/vdp_tile.c`, ImageUtil, `Tile.java`,
  `Tileset.java`, and `Palette.java` resource compiler sources.
- Reuse mode: facts/format oracle; no new source copied for this layer.

### SuperFamiconv

- Repository: <https://github.com/Optiroc/SuperFamiconv>
- Pinned commit: `d903daf1b74c9ec6db7949fe62af2f0b58bdc23b`
- License: MIT
- Inspected: mode, tile, map, palette, common, and color sources listed in
  `THIRD_PARTY_LICENSES.md`.
- Reuse mode: format oracle/pattern-only; no new source copied.

Full license notices and inspected paths are preserved in
`THIRD_PARTY_LICENSES.md`.

## Next Migration

The next capability-layer pass should add a deterministic drift auditor for
remaining descriptors in `tools/pipeline/validation.py`, palette-manager,
prompt, tier, and generator tables, then migrate them one workflow at a time.
Codec implementations, audio/tool command details, and some non-Genesis legacy
profiles are intentionally still local. The palette planner should consume an
explicit `(target_id, display_domain_id, mode_id, palette_access_group_id)` (or
an equivalent semantic role) instead of importing Genesis constants directly.
