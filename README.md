# ARDK — Agentic Retro Dev Kit

### Keep a fighter registered through an extension

The offline Python module [sparse_cel](tools/sparse_cel.py) accepts the same
4bpp indexed buffers as the tile exporter. Use one pivot and one reduction
fraction across the animation. These are pixel coordinates from the upper
left corner. Subtract any crop origin from the pivot first.

```python
from tools.sparse_cel import reduce_registered, pack_8x16

left, top, raster = reduce_registered(pixels, pivot=(cx, cy), scale=(11, 50))
for x, y, patterns in pack_8x16(raster, limit=9):
    emit(left + x, top + y, patterns)
```

The example emits offsets in pattern pixels. For double-size sprites multiply
both offsets by two at placement. Index zero is clear. The area vote discards
coverage below 25% and resolves equal weights to the lower index. Fine features
can vanish in reduction. Packing alone is lossless. Each object holds two
consecutive Game Gear tiles (64 bytes). Horizontal and vertical bands compete
on peak scanline occupancy, then total objects. If neither fits, a bounded
staggered search can still fail with ValueError. The caller must check total
scanline use across actors and effects. No engine or game is bundled.

For an opt-in line budget pass, supply a pure function to
`pack_8x16(raster, limit=12, line_cost=cost)`. It ranks tuples of signed
object tops relative to the input raster. For example, return the number
of intervals covering a contested line, then the object count as a tie
breaker. Lower costs win. Extra mirrored searches and sliding transparent
margins can trade build time and object count for less overlap. Check
the actual returned objects with their screen offsets in the consumer.

### Port indexed cels, tiles and bitplanes

Use [indexed_cel.py](tools/indexed_cel.py) for index-preserving offline
export. It takes a nonempty 2D unsigned-byte buffer in height × width order
(including a NumPy uint8 view). The Python standard library suffices.
Indices must fit 0–15, or 0–3 for 2bpp. No palette conversion, tile
deduplication or clipping occurs. For Game Gear hardware tiles, choose
`pack_tiles` explicitly. The legacy `CrossPlatformExporter._encode_tiles`
continues to pack nibble pairs for every 4bpp target.

```python
from tools.indexed_cel import indexed_bounds, pack_cel, pack_tiles, pack_planes

bounds = indexed_bounds(pixels)
cel = pack_cel(pixels, pivot=(24, 40), layout="ps1", flip=True)
if cel is not None:
    assert len(cel.data) == cel.pitch * cel.height
```

`indexed_bounds` returns (left, top, right, bottom) with exclusive ends.
Zero is transparent. Bounds and trimmed cels return `None` for blank input.
`pack_cel` defaults to pivot (0, 0), trim=True and flip=False. Use trim=False
to keep every edge, including blank buffers. Signed dx and dy are the crop
origin minus the pivot in pixels. Horizontal flip changes dx to −dx − width
before transparent right padding. Width and height exclude padding. Pitch
counts bytes per row. Callers check field widths before narrowing offsets.

| Cel layout | Row alignment in pixels | Minimum row pixels | Left nibble |
| --- | ---: | ---: | --- |
| packed | 2 | 2 | high |
| saturn | 8 | 8 | high |
| ps1 | 8 | 16 | low |
| ps2 | 32 | 32 | low |
| 3do | 8 | 16 | high |
| jaguar | 16 | 16 | high |

`gs_clut(colors, depth=8)` returns a padded PS2 palette in CSM1 order for a
4bpp or 8bpp texture.
For 8-bit textures with one palette per page, [indexed_pages.py](tools/indexed_pages.py)
packs uint32 cels without changing a colour. Colour 0 is transparent.
`pack_pages(images, size=(1024, 256), groups=sets, row_align=64)` returns the
pages and one placement per input. It opens a page when a palette fills.

`pack_tiles(pixels, layout=..., depth=4)` returns bytes in row-major cell
order. Both dimensions must be exact multiples of the cell size. Bit 7 is
leftmost and planes start at zero unless specified below.

| Layout | Cell | Byte order within a cell |
| --- | --- | --- |
| snes | 8×8 | Plane pair, row, plane within pair. Also accepts depth=2. |
| gamegear | 8×8 | Row, plane |
| virtualboy | 8×8 | Pass depth=2 explicitly. VIP stores each row as a little-endian 16-bit word with the leftmost index in bits 1:0. |
| pce | 16×16 | Sprite plane, row, right byte then left byte |
| neogeo | 16×16 | Right then left half, row, planes 0/2/1/3. Bit 0 is leftmost. |

`pack_planes(pixels, layout=...)` returns four planes as bytes for widths
divisible by eight. Choose `aga` for row/plane/byte or `planar` for
plane/row/byte. Both put plane zero first and bit 7 on the left.
These functions leave palette assignment, compression and hardware setup
to each port.

### Encode a change to resident words

Call `encode_word_delta(previous, current)` from `tools/word_delta.py`
with equal-length Python bytes containing 1..65535 complete 16-bit words.
Store the returned bytes and their **word count** (`len(patch) // 2`).
An identical pair returns empty bytes. There is no terminator.

Start at word zero in an exact copy of the previous buffer. Each record
has two big-endian unsigned 16-bit counts. Skip the first count of resident
words, then overwrite the next count (always positive) with that many
literal words in original byte order. Continue from the end of the write.
Stop at the supplied stream length and leave any remaining suffix intact.
Check both stream and destination bounds before copying. Seeking requires
the matching base or a replay from a known full buffer.

Gaps of one or two words stay in a run because a new header costs two
words. A full change to 5120 bytes costs 5124 bytes. The caller selects
full buffers or patches and owns offsets. The encoder raises ValueError
if the encoded stream exceeds 65535 words.

### Export a fixed articulated sprite layout

Import `export_rig` from `tools/rig_export.py` (Python standard library).
Pass a C identifier and a list of groups in anchor order. Each group is a
nonempty list of tuples `(x, y, w, h, tileBase, offset, palette, priority)`.
Use signed 16-bit pixel offsets, 1..4 tiles per dimension, an integer or C
identifier for the base tile, a nonnegative tile offset, palette 0..3 and
a boolean priority. Define any symbolic tile bases before including the
returned C header. The complete run must fit indices 0..2047. The caller
still owns tile residency and any tighter VRAM limit.

For `export_rig("bird", groups)`, include the result with Astral's
`md_articulated.h`. Check `md_rig_fits(prefix, limit, BIRD_PIECES,
BIRD_ENTRIES, BIRD_COLUMNS)` once before calling `bird_emit(sat, prefix,
anchors)`. Independent anchors can align their busiest rows, so the bounds
sum each group's peak full widths and entry counts. For an exactly known
prefix, guard its layout, include its costs in all three totals and pass
zero prefix to preflight only. On refusal use the game's existing fallback.

Supply one screen-space anchor per group and keep every translated sum
within signed 16 bits. Only translation is dynamic. The SDK clips individual
pieces, so an anchor alone never guarantees a hidden group. The returned
index is the next free global SAT slot. The composer terminates the final
link and owns submission. These H40 limits do not establish frame timing.

To use SGDK for fully visible groups, generate the header with
`export_rig("bird", groups, sgdk=True)`. After the same admission check,
call `n = bird_emit(vdpSpriteCache, n, anchors);` and terminate the list
after composing the frame. One bounds check per anchor covers every
translated rectangle in the 320×224 viewport. Fully visible groups use
`VDP_setSpriteFull`. A partly visible or hidden group uses `md_rig_put`
per piece with the original 32-pixel guard. A separate SAT buffer always
uses that fallback because SGDK writes its global cache. Leave `sgdk` off
to retain the original generated code. Measure each route in the game.

## Animation editor

Under **Scene SAT** in the assembly preview load a JSON array of [screen Y, size nibble] pairs or an object containing top_y_size_nibble. Use a signed screen Y in -128..383 and native sprite sizes 0..15. The inspector adds the visible parts at the current actor origin to the captured list. Remove the existing actor from that list before estimating a replacement. The background sample stays fixed. DMA and tiles refer to the actor only.

### Author a gameplay clip

In the shared Tiled project open orchard.tmj, field.tmj, kite-coast.tmx or freight.tmx and choose **Preview MDActor in ARDK**. Standalone equivalent from ARDK is `py -3.12 -B tools/character.py PATH/character.json --preview cut`. Use an existing clip, such as wind for the courier or aim for Freight.

Select a clip and step exposures or play at nominal 60 Hz. Select Hit, Hurt or Attach to drag the center over a reference pose. Enter optional box half sizes numerically. Clear an optional field to disable it. Press Enter to apply changes in memory. Reset from disk restores this exposure from the opened snapshot. Save package updates the source JSON after a stale-file check. Rebuild via Tiled. Use the game exporter for new art or changing pose IDs. A game may reserve an event bit or require a specific total duration.

For a first edit, keep the total ticks fixed and move one attachment by a pixel. Compare the candidate before saving, then rebuild the saved map with **Build and Run current room**. Check the game result at the event tick. A centered reference cell shows one pose and heading. The live renderer can combine several parts, mirror them or adjust them to match terrain.

| Game | Map | Package | Example |
| --- | --- | --- | --- |
| Clockwork Sanctuary | game/orchard.tmj | game/hero/character.json | cut, adjust contact half-width |
| Epoch Wilds | game/field.tmj | game/hero/character.json | cut, keep eight ticks and one pulse |
| Kite Coast | assets/original_room/kite-coast.tmx | assets/courier/character.json | give, move the spool attachment |
| Heavy Freight | assets/showcases/freight/production/freight.tmx | assets/showcases/freight/production/hero/character.json | aim, inspect upper-body recoil |

Compare in Studio writes a new review take under a chosen folder. Saved and Candidate must have equal duration. The Reference and Attach landmarks compare signed offsets from the two packages, absent points default to pivot. The reported shift is a difference from the saved value. Check actual ink registration separately. Candidate JSON is retained in the take. Return to ARDK to save an approved edit.

The desk accepts a same-directory poses.png (or sources.sheet) of horizontal square cells indexed by pose, or individual sources.pose0, pose1 etc. The pivot is the cell center. Native gameplay can layer the upper and lower body independently, resolve facing and apply elevation. The contact editor uses a single reference, so verify actual combat in the game.

Run `py -3.12 -B tools/character.py character.json generated.h`. Include the resulting header with Astral MD inc/md_character.h. Keep the JSON in source control and edit that file between builds.

```json
{"schema":"md-character/1","name":"hero","clips":{"reach":[
  {"pose":0,"ticks":2},
  {"pose":1,"ticks":3,"event":1,"attach":[15,-3],"hit":[13,-3,7,5],"hurt":[0,0,4,8]}
]}}
```

The compiler emits hero_reach and HERO_REACH_TICKS. Sample the zero-based tick via md_character_sample(&hero_reach, tick, dx, dy). Direction signs project the forward component on both axes, then the down component adds to Y. Boxes are [forward, down, half width, half height] in pixels, inclusive, with positive radii. Omitted boxes are inactive. The consumer checks elevation, target identity, cooldown and interruptions. Only dispatch event bits once on the entering tick of an exposure. The caller chooses the MegaSound cue and controls pause or looping. Optional sources is a dictionary of relative source paths by role, omitted from the ROM. Keep clip names unique ignoring ASCII case. Up to 128 clips, 255 exposures per clip and 255 ticks per exposure.

Use a separate output file. A hard link to the package will be rejected. Keep generated C names distinct within a package. For example, clips `go` and `go_frames` conflict because the first clip already uses the second name for its frame array. If validation fails, the previous header remains on disk. Check the compiler exit status before building.

### Draw a part, add an exposure and place attachments

Use the local tools in [the authoring lock](tools/animation-tools.lock.json). Keep a fresh game assembly and an empty work folder. The optional stdio server runs under Python with mcp==2.3.0. Configure your MCP client to launch the following command from the ARDK checkout, substituting absolute paths.

```powershell
python -B tools/aseprite_mcp.py ASSEMBLY.json IMAGE_ID EMPTY_DIRECTORY --aseprite D:/Tools/Aseprite/1.3.18.6/aseprite.exe
```

Call `read_part` for the exact ink table and rows. Send `draw_pose` a rows array with one hex digit per pixel, 0 clear. This single-part tool accepts no caller scripts or output paths. Aseprite batch writes edited.aseprite, reopens it and returns edited.png. To revise manually, save a copy of the master and export a same-size PNG with the same inks. The separate aseprite-live-mcp 0.2.0 environment can inspect one or more masters via `python -B tools/aseprite_inspect.py --exe EXE --scratch DIR MASTER.aseprite`. It uses headless stdio with a disposable task directory. No live relay or trusted extension is required.

Example from the Heavy Freight checkout using the pre-edit kick assembly at ed18071. Use fresh output names and the actual current part and free pose numbers on later revisions.

```powershell
$t = 'D:/Code/RetroDev/ardk/tools'
py -3.12 -B "$t/author_animation.py" apply preview/actor.assembly.json candidate --image light1 --edited edited.png --state kick --split 1 --pose 25 --after-ticks 1 --replacement lightStar --track muzzle 2 -21 24 --track lift 2 2 0
py -3.12 -B "$t/author_animation.py" correct candidate/actor.assembly.json variant --image lightStar --state kick --add-track glint --track glint 2 -1 2
```

`apply` splits a hold across all views, swaps the named drawing only on the new pose and keeps the entry pulse on the first cel. Other facings inherit their current drawing. `correct` accepts an optional --edited PNG affecting every use of that part. Track edits use zero-based post-split indices and signed pixel pairs. Adding a channel starts it at zero. Assign the channel in the game's presentation code or assembly parts to move something.

Use candidate/tree.json with --assembly candidate/actor.assembly.json in both Studio commands below. The assembly editor refreshes H40 estimates with the visible parts on every redraw. Studio reads md-budget.json on motion/2 for the prepared view and phase. It counts padded 8px columns, up to 4×4 tiles per sprite, 80 sprites total, 20 per line and 40 columns per line. Full upload bytes assume every tile changes. Check actual residency, DMA and whole-scene pressure in the native replay. Reprepare after any drawing, exposure or track edit. Adopt part.json through the game art bake and the reviewed tree through its animation exporter. A saved drawing by itself never changes a ROM.

### Direct a character in Production Suite

Work from the standalone game checkout. Regenerate its `preview/actor.assembly.json` first (see the game's HOWTO). Use an unused folder for each take. The bridge reads the real indexed parts, orientation, masks and offsets for one selected state, view and phase. It creates a private Studio production with the original and proposed holds on the same fixed-pivot strip.

```powershell
$bridge = 'D:/Code/RetroDev/ardk/tools/studio_animation.py'
$tree = 'assets/showcases/freight/production/trooper.json'
py -3.12 -B $bridge prepare $tree review/landing --state plant --view 0 --ticks 1 1 4 3 2 1
py -3.12 -B $bridge review $tree review/landing --output review/landing/candidate.json
```

The example assumes a 12-tick, six-exposure plant. View and phase count from zero. Use 1–255 ticks per cel, up to 64 cels and 600 total ticks. The two variants must have identical total duration. Stay within 64 pixels of the pivot on either side. This is one sampled view with fixed phase. Game-driven stride, occlusion, actual hits and sprite admission still require a replay.

The `review` JSON includes `cue_ticks`. For each named frame event that
fires, `before` and `after` list zero-based entry ticks for one traversal
of the selected state. For example, `"strike":{"before":[2],"after":[1]}`
means a one-tick advance. Each set bit named in `metadata.cues` counts
on every frame entry, including adjacent entries. Holds add no pulses.
Windows, pose events and unnamed bits are excluded. No matches yields `{}`.

Open the folder in Animation & Character Studio with the Mega Drive profile. Compare motion/2 with motion/1. Edit the Directed variant's tick values in motion.sprite.json, or use Check model, Correct clip and Director's Set ms to adjust motion/2. Pass a saved timing-only `.correction.json` with `review --recipe PATH`. Whole milliseconds must represent 60 Hz ticks within half a millisecond (17, 33, 50, 67 …). Zero in a correction keeps the source exposure. Paint layers require separate art export. The automatic model page is a first-pose reference only.

Review invokes Studio's real headless pixel comparison and Director timelines via Godot 4.8 stable. Use `--godot` and `--studio` for alternate trusted local installations. The bridge rejects stale source digests, mismatched cells and changed total length. It validates a new ARDK document through the existing native exporter. Compare the candidate against the source, adopt only the selected timing changes, regenerate the assembly and build from Tiled. Events follow their cels, so check contact and cue timing in game. Retain the source revision and printed receipt to replay this take. For another pass prepare a new folder from the newly matched tree and assembly.

### Preview an assembled actor

Use **Open JSON** with a local `preview/actor.assembly.json` to see the game
art attached to its animation tree. Choose an **Assembly** view and a scripted
**Playback**, then Play or Step. Raw cel and PNG grid inspection remain available.
Download saves the edited tree only. Review it against the game file below,
replace that source when ready, then regenerate the assembly and picker.

Each game exports its own indexed pixels, palette and sprite layout.
Run the corresponding command in that game's root with its local inputs
available. See the game HOWTO for bake and ROM prerequisites.

| Game | Command |
|---|---|
| Kite Coast | `python -B tools/kite_coast/preview_courier.py` |
| Heavy Freight | `python -B tools/export_trooper.py` |
| Epoch Wilds | `python -B tools/wolf_preview.py` |
| Clockwork Sanctuary | `python -B game/wolf_preview.py` |

For the sibling checkout layout, run this from ARDK and open
`preview/animation.html` in your browser.

```powershell
python -B tools/animation_workbench.py ../../kite-coast/preview/actor.assembly.json ../../heavy-freight/preview/actor.assembly.json ../../epoch-wilds/preview/actor.assembly.json ../../clockwork-sanctuary/preview/actor.assembly.json
```

Keep this generated page private. It embeds local art and reads the scripts
in the adjacent tools directory. It snapshots up to 16 distinctly named
assemblies, 8 MiB each and 32 MiB combined. No server or ROM build is needed.

The `ardk-assembly-1` layout in `tools/animation_assembly.js` draws ordered
parts per pose using signed pixel offsets, direction vectors, flips, tracks
and window masks. Stride phases use a preview clock. Successful bites and
shots are assumed. Check actual contact, AI, shadows, camera, occlusion and
sprite admission in the game.

### Authoring cues

Optional document metadata.cues maps simple C names to distinct single bits
such as {"step":1,"charge":2}. The compiler emits treeName_cue_step and
treeName_cue_charge. Frame triples already carry a one-shot mask in their
third field. Use state metadata.windows for an array of 16-bit levels,
one per frame, zero in omitted states. Read md_anim_active(&player,
&treeName_windows) after stepping. A final held frame retains its level.
For distance-driven sprites, document metadata.pose_events is an array
indexed by the final resolved pose (1 to 256 entries). Call
md_anim_pose_events(&treeName_pose_events, previous, current) once per
accepted pose change. This is separate from graph events. Raw unlabelled
bits are legal. No new tables for documents without these keys.
Requires Astral MD d34308add5d07771b52cec5c83ec65034fe597c0 for new tables.

In **Animation cues**, choose **Name a bit**, give it a C identifier and
a free power of two. Click that name under **Entry** to pulse once, or
**Active** to keep the bit set for every tick of this frame. A single bit
can serve both purposes. Editing the numeric field sets the entire mask.
For example, an entry mask of 1 and active masks [1,3,0] on a three-cel
recoil clip start the flash, taper it on the next cel and switch it off
on the last. The game must still confirm the shot.

Use **Index** and **Pose** to map an externally selected pose, such as
a stride driven by distance. This table is independent of clip timing.
The editor lists its assignments but cannot predict game-selected poses.
The **Recent cues** list retains the last eight changes in live or
scripted playback. Restart clears the list. Duplicating a frame copies
both entry and window masks. Clear the duplicate entry if the action
should happen only once.

Open [Animation](tools/animation_editor.html) directly in a desktop browser.
Keep animation_editor.js, animation_assembly.js and animation_preview.js alongside it. No server or external assets required.
Choose **Open JSON** and pick a game document from a sibling checkout.

| Game | File |
|---|---|
| Clockwork Sanctuary | game/wolf_tree.json |
| Epoch Wilds | game/wolf.json |
| Kite Coast | tools/kite_coast/courier.json |
| Heavy Freight | assets/showcases/freight/production/trooper.json |

Choose a state and scrub its timeline. Edit pose, duration in game ticks,
event bits, transition targets and priorities. Select a track to preview
its offset. **Place point** uses the raw cel center as origin. Click in
the preview or enter signed pixel offsets. Duplicate and delete keep the
frame and its tracks together. Undo retains the last 24 edits in memory.

Choose **Attachment point** to keep the raw cel still and mark the active
track with a cross. **Move cel** applies that same offset to the image.
**Forward** uses full X reach along the selected direction plus screen-down
Y. For example Wilds [6,-9] projects to [-6,-15] facing up left. Use Right
for pre-oriented screen coordinates such as Heavy Freight recoil, even
when the character looks left. This control does not flip the artwork.
During playback a missing selected track stays neutral. **Place point**
always edits raw coordinates. A vertical projection cannot be inverted
unambiguously. These view settings are local and never enter the JSON.

For a point on a moving cel, set **Point origin** to the body track.
In Wilds, select leap, choose muzzle, then choose Attachment point and
origin lift. The cel moves with lift and the cross follows the jaw.
At the fourth leap frame facing up left, the body is at (-6,-15)
and the jaw is at (-16,-22) pixels relative to the preview center.
Keep Fixed for absolute sockets. Selecting the origin itself shows its
own displacement once. Place point works on the selected local pair.

Optionally load a local uniform PNG grid. Set width and height in pixels,
the first cel index in start, and integer zoom. The preview shows raw
row-major cels. It cannot reproduce game-specific pose numbers, split
sprites, directional mapping, mirroring or camera transforms.

**Playback** offers a selected clip, live flags and named input sequences.
Try Heavy Freight's **Recoil interrupted** at 12 ticks/s. Step from tick 13
to 14 to see impact interrupt kick. **Live flags** lets you hold a flag or
pulse it for one update. Restart clears the inputs. The trace shows the
one-based simulation tick, active flags, winning rule, state and event bits.
The scrubber is local to the selected clip. Scrubbing, choosing a clip or
editing the document exits simulation.

**Transition map** follows the active state. Click an incoming state on the
left or an exit destination on the right to inspect it. Click the condition
to focus the editable rule, including rules declared on a parent. The
number is priority. The map and player use the same ordering, highest
first, with the nearest state winning equal priorities and document order
breaking remaining ties. A circular arrow means restart the current clip.

Add up to 32 optional entries to `metadata.previews` in JSON. For example,
a document with a flag called `run` can include
`{"name":"Stop after stride","steps":[[12,["run"]],[8,[]]]}`.
Each step holds its complete flag set for 1–255 ticks, up to 1200 ticks
per sequence. Every sequence starts with a fresh player. These inputs are
editor-only. The clock is approximate wall time, and game physics and
external pose overrides do not run here.

**Download JSON** creates a copy. Review the diff and compile it using
genesis_anim_document.export_document before replacing the game's document.
Respect the game's reserved poses and bindings. Rebuild through that game's
normal exporter to check gameplay. Loading a new document resets undo.
The browser may ask for confirmation when leaving after a download.

For large Mega Drive plane animations use
`tools.pipeline.genesis_animation_pack.pack_plane_animation(frames, width, height, tile_budget=2048)`.
Supply one shared 16-index palette externally and unpacked byte frames
in row order, 8..512 pixels per axis in multiples of eight. The immutable
result holds a fixed pattern bank, frame banks, a first map and self-contained
row patches. Counts are 8-pixel tiles. Two pages protect the displayed
pose. For SAT animation keep using `pack_animation`. See
`tools/pipeline/tests/test_genesis_plane_animation.py` for round-trip checks.

ARDK is a Python toolchain for converting graphics and music into console data,
planning hardware palettes, and orchestrating game builds. Its primary target is
Sega Genesis / Mega Drive (SGDK). Offline tools also convert SNES scene data to
Genesis tiles and palettes, generate C64 VIC-II graphics and SID music, and
prepare experimental indexed sprite and room bundles for 32X ports. The 32X
converters take normalized inputs from the consuming port. AI image generation
is optional.

> This repo holds the **tooling only**. It was split out of the original
> mono-repo (`SurvivorNES`). Related repos:
>
> | Repo | Contents |
> |------|----------|
> | **epoch** | The flagship Genesis game (SGDK/C), built with these tools |
> | **ardk-assets** | Generated/processed graphics (the old `gfx/` working output) |
> | **ardk-demos** | Small SGDK test projects (`genesis_demo`, `tech_demo_440`) |
> | **ardk-nes-prototype** | The original NES/6502 + multi-platform HAL engine (archived) |

## Requirements

- **Python 3.10+** — for the asset pipeline (`pip install -r requirements-ai.txt`)
- **SGDK** — only needed to build a game; set the `GDK` environment variable
  (<https://github.com/Stephane-D/SGDK>)
- **API keys** for optional AI image generation can be stored in the OS credential
  store with `python tools/configs/api_keys.py store pixellab` (or `pollinations`).
  A runtime override or a nonblank service environment variable takes precedence.

### Shared paid-image contract (optional)

ARDK's legacy local/free provider package remains usable after the documented
requirements install. The opt-in PixelLab v2 and OpenRouter image adapters also
require the shared first-party visual contract at the exact commit recorded in
`VISUAL_TOOLCHAIN_PIN.txt`. Install it from the shared tooling checkout, then
verify its source identity before selecting either paid adapter:

```powershell
python -m pip install --no-deps D:\Code\gamedev\visual-toolchain
git -C D:\Code\gamedev\visual-toolchain rev-parse HEAD
# must equal the sole value in ARDK\VISUAL_TOOLCHAIN_PIN.txt
```

`python -m tools.pipeline.cli generate plan` is still zero-network and
zero-write, but it refuses an absent or mismatched shared contract. `execute`
also requires an explicit provider allowlist, ZDR/data-collection/fallback
protections, positive per-call/session budgets, and an output root; it does not
select an HTTP transport on its own.

## Layout

```text
ardk/
├── tools/
│   ├── ardk_generator.py    # AI asset generation CLI (character/background/parallax/...)
│   ├── ardk_build.py        # Cross-platform build orchestrator
│   ├── pipeline/            # Asset pipeline package (canonical) — entry: pipeline/cli.py
│   ├── asset_generators/    # PixelLab + Pollinations clients, tier/prompt system
│   ├── configs/             # Canonical console capabilities, legacy limits, API keys
│   └── ...                  # Emulator automation, tile optimizers, misc scripts
├── docs/                    # Architecture, pipeline reference, providers/models
└── artifacts/               # Debug captures (VRAM dumps, automation output)
```

## Canonical entry points

```bash
# Generate a character sprite sheet (AI). Dry-run is ON by default everywhere.
python tools/ardk_generator.py character "neon cyborg knight" -o out/ --platform genesis

# Process an existing sprite through the pipeline (use --no-dry-run to actually write)
python -m tools.pipeline.cli sprite.png -o ../epoch/res/sprites/ --platform genesis --no-dry-run

# Convert raw NES palette indices to deterministic C64/VICE indices and ca65 source
python tools/convert_palette.py --source nes --target c64 --values "0x0F,0x16,0x27,0x30" \
  --output-format ca65 --name room --output room_palette.s --no-dry-run

# Export deterministic C64 hires/multicolor character data
python tools/convert_c64_charset.py --input characters.json --output-format ca65 \
  --output characters.s --no-dry-run

# Jointly optimize a legal VIC-II multicolor character screen
python tools/convert_c64_screen.py --input room.png --output-dir generated/room \
  --no-dry-run

# Bake off an indexed semantic-role mapping without changing the base optimizer
python tools/convert_c64_role_screen.py --input room.png --role-map roles.png \
  --role-target 0=0 --role-target 1=5 --role-target 2=8,1,1,1 \
  --background-candidates 0 --shared-candidates 5,8 \
  --local-candidates 1,6 --local-role-priority 3=6 \
  --output-dir generated/room-role --no-dry-run

# Arrange a neutral chip score for a 50 Hz SID player and emit MIDI/target data
python tools/convert_c64_music.py --input title.json --frame-rate 50 \
  --output-dir generated/title-pal --no-dry-run

# Convert pinned NES 2bpp frames to three exact C64 hires sprite layers
python tools/convert_nes_c64_sprites.py --input synthetic_input.chr \
  --manifest synthetic_layout.json --manifest-sha256 <64-hex-sha256> \
  --output-dir generated/synthetic_actor --no-dry-run

# Convert pinned SNES planar/CGRAM extracts to Genesis-native scene payloads
python tools/convert_snes_genesis_scene.py \
  --source title_tiles=extract/title.3bpp --source title_cgram=extract/title.cgram \
  --manifest scenes/title.json --manifest-sha256 <64-hex-sha256> \
  --output-dir generated/title --no-dry-run

# Analyze a visible-together Genesis scene and propose palette reductions
python -m tools.pipeline.art_optimizer \
  --system-profile profiles/systems/genesis.json \
  --art-direction profiles/games/example_genesis_style.json \
  --scene-manifest profiles/scenes/example_genesis_scene.json

# Emit a canonical source-pinned PalettePlan (dry-run unless writing is explicit)
python tools/plan_palettes.py \
  --system-profile profiles/systems/genesis.json \
  --art-direction profiles/games/example_genesis_style.json \
  --scene-manifest profiles/scenes/example_genesis_scene.json --json

# Prove exact CRAM/index bytes and render their target-color contact sheet
python tools/preview_palettes.py \
  --palette-plan artifacts/example.palette-plan.json \
  --system-profile profiles/systems/genesis.json \
  --art-direction profiles/games/example_genesis_style.json \
  --scene-manifest profiles/scenes/example_genesis_scene.json \
  --output-prefix artifacts/example

# Build a game for a platform
python tools/ardk_build.py --platform genesis
```

**Safety:** the pipeline enforces a dry-run-by-default + per-run cost/generation
budget that cannot be bypassed. Pass `--no-dry-run` only when you intend to write
files or spend on API calls.

> **Deprecated:** `tools/unified_pipeline.py` and several older one-off scripts
> are superseded by `tools/pipeline/` + `tools/asset_generators/`. See
> `tools/DEPRECATED.md`.

The C64 palette backend targets the 16 VIC-II indices using VICE 3.10's shipped
Colodore PAL RGB values by default. Pass `--vice-palette path/to/palette.vpl` to
match another VICE palette while preserving the same hardware indices.

The C64 charset exporter accepts indexed images or JSON character grids. Hires
cells use 8×8 pixels with codes 0-1; multicolor cells use logical 4×8 pixels or
doubled 8×8 previews with codes 0-3. A VIC-II character bank is capped at 256
characters / 2 KiB.

The [multicolor screen optimizer](docs/C64_MULTICOLOR_SCREENS.md) selects the
three screen-wide VIC-II colors together with each cell's legal color-RAM
color, measures the horizontal pair collapse using CIE Lab distance, then packs
and deduplicates the resulting character bank. It emits screen RAM, color RAM,
metadata, and a rendered preview with dry-run behavior by default.

Indexed retro art can use the same backend through an explicit full-resolution
role-map sidecar. Solid or pair-aligned 2×2 target patterns preserve declared
background, terrain, water, and accent intent while the original optimizer
continues to own legal VIC-II packing. Neutral source error, per-role error,
chroma delta, split-pair loss, and exact hashes make aesthetic candidates
comparable instead of silently replacing the ordinary RGB optimum.

The generic [C64 role-aware tile LUT helper](docs/C64_TILE_LUTS.md) composes
that proven packing path into fixed-stride `(profile_id, attribute_role,
tile_id)` character/color/validity tables. It emits a deterministic padded
256-character / 2 KiB charset, profile display descriptors, and path-free
hash metadata from caller-provided 8×8 samples only; it contains no game or
map content and deliberately has no separate legacy 64-character UI cap.

The [exact layered-sprite converter](docs/C64_LAYERED_SPRITES.md) decodes
hash-pinned NES 2bpp tiles with explicit plane/bit order, assembles declarative
16×16 frames, and emits three disjoint top-left-padded C64 hires sprite blocks
per frame. Exact indexed reconstruction, palette mapping, allocation, pointer,
padding, and reproducibility checks are mandatory; lossy operations and
multicolor output are rejected.

The offline `tools/pipeline/genesis_sprite_bands.py` helper takes column-major
Genesis tiles (eight 32-bit words per tile), a width in tiles and band heights
in tiles. Each band becomes one contiguous column-major hardware sprite.
For a 4 by 4 tile frame, `pack_sprite_bands(words, 4, (3, 1))` puts the
boots at tile offset 12 so a renderer can select the upper and lower poses independently.
For a pose bank, `trim_sprite_bands(frames, width_tiles, band_heights)`
returns fixed SAT rectangles and one compact word array per pose. Rectangle
coordinates and tile offsets are relative to the original frame. For a
horizontal flip, place each piece at `width_tiles - x - width` and set its
hardware flip bit. A band transparent throughout the bank needs no SAT entry.
For a scene with a known sprite allowance, call
`plan_sprite_bands(frames, width_tiles, height_tiles, max_entries=4, max_line_sprites=2, max_line_columns=6)`.
It finds the fewest pattern tiles across legal horizontal bands and column splits
under those limits. Ties prefer fewer SAT entries. Each pose uses the same layout.
An infeasible budget raises a value error before export.

For independently cropped animation poses with a shared resident pattern bank,
call `pack_animation` from `tools.pipeline.genesis_animation_pack`:

```python
packed = pack_animation(frames, reserve_sprites=4, reserve_columns=10, reserve_total=12)
```

Supply equal-size Pillow P frames from 1 to 512 pixels per axis, with palette
indices 0 through 15. Index 0 is transparent. Palette colors are the caller's
responsibility. The helper evaluates tight, grid-aligned, individually trimmed,
and shared sprite-band layouts, then compares a bounded set of combinations
for reuse of identical native sprite runs. A pose that has no feasible candidate
raises an error identifying the pose.

`packed.patterns` is a bank of consecutive 32-byte patterns. Each entry in
`packed.poses` is one frame's tuple of sprites, with pixel offsets `x` and `y`
on the input canvas, `width` and `height` in tiles, and a bank-relative `tile`
index. Each rectangle's pattern run is column-major. A transparent pose uses no
entries. `layout_choices` records feasible geometries and the layout selected
for each frame. The pack reports peak total sprite entries, peak line entries
and tile columns, and the pose and pixel-line numbers reaching each line peak.
These counts cover each full fetch rectangle and exclude the reserved gameplay
allowance. The game chooses the palette and bank slot and owns the VRAM upload.

The [SNES-to-Genesis scene converter](docs/SNES_GENESIS_SCENES.md) decodes
hash-pinned SNES 2/3/4bpp and BGR555 CGRAM extracts, applies an explicit target
tile order, and emits Genesis tile, CRAM, map, SAT, metadata, and preview
artifacts. Its preview is reconstructed from the emitted target bytes so color,
endianness, flips, transparency, and vertical-first hardware sprite ordering
are exercised before emulator integration.

The [scene palette reducer](docs/PALETTE_REDUCTION_PROPOSALS.md) analyzes each
PAL slot's full visible color union, weights perceptual merge cost by scene
multiplicity, preserves declared colors and ramp floors, and emits deterministic
human/JSON proposals. It is dry-run only: no source image is recolored or
overwritten.

The [console capability registry](docs/CONSOLE_CAPABILITY_REGISTRY.md) gives
palette planners, exporters, generators, and validators one versioned hardware
contract. Sega CD inherits the Genesis VDP; 32X adds a separate framebuffer
display domain, so composite targets cannot be flattened into an imaginary
single palette. NES, SNES, and Game Boy profiles prove the same API is not
Genesis-specific, with explicit background/sprite palette-access groups where
the hardware exposes different banks to each role.

The [PalettePlan v1 artifact](docs/PALETTE_PLAN_V1.md) turns scene analysis into
canonical, source-pinned, hashable hardware-bank proposals. It carries explicit
target/domain/mode/access-group identity, normalizes machine paths to stable
assignment IDs, and ranks hardware-legal whole-assignment moves that relieve
palette pressure without changing the baseline. Candidates are advisory and
require plan/reduction regeneration if selected. Approval stays in a separate
digest-bound receipt. The
`tools/plan_palettes.py` command is dry-run by default and does not recolor or
overwrite source art. Same-volume files outside the discovered project root
use content-addressed locators, so host directory layouts do not enter plans.

The [PalettePreviewProof v1 bundle](docs/PALETTE_PREVIEW_PROOF_V1.md) gives an
unblocked PalettePlan deterministic final indices without applying advisory
moves. It emits all four big-endian CRAM banks, scene-ordered row-major 8x8
Genesis 4bpp assignment tiles, and an RGBA contact sheet reconstructed by
decoding those exact payloads. Index zero remains transparent/layer-through,
including when visible black has the same `0x0000` CRAM word at a nonzero
index. The canonical proof binds the plan, selected console context, and every
artifact hash. Preview and approval remain independent sidecars; exporters
must eventually require a matching verified tuple. `tools/preview_palettes.py`
is dry-run by default and preflights all four outputs before an opt-in write.

Verified single-assignment Genesis proofs can then use the reusable
`tools.pipeline.genesis_plane` compactor to emit a deterministic flip-aware
tile bank, row-stride-aware rectangular plane-map fragment, and proof-bound
metadata without re-quantizing the proved indices.

The [SID music pipeline](docs/C64_SID_MUSIC.md) preserves a richer neutral
event score while emitting assigned MIDI and a compact frame-timed SID command
stream. It deterministically reduces the common two-pulse/triangle/noise source
shape to three SID voices and emits separate PAL or NTSC timing bundles.

## License

MIT License


### Mega Drive cross-axis scenery tilt

`tools/pipeline/genesis_scroll_tilt.py` takes up to 256 authored angles in hundredths of a degree, from −800 through +800, and a viewport pivot in pixels. Each pose produces 224 signed horizontal offsets and 20 signed vertical offsets. The vertical track samples the centers of the H40 two-cell columns. Both tracks use the VDP's register signs.

Use the offsets on a scenery plane with bleed on the exposed edges. Each engine supplies its own base camera offsets, transfer budget and neutral state on scene exit.
