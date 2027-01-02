# ARDK development state

2027-01-02. Active development, durable ARDK/indexed_cel.export and
ARDK/indexed_pages.pack. PS2 cel rows, CSM1 palettes and exact-palette
texture pages, first used by the Into the Pit PS2 port. Offline Python,
pages need NumPy. Run
`python -I -B -m pytest -p no:cacheprovider -q tools/pipeline/tests/test_indexed_pages.py tools/pipeline/tests/test_indexed_cel.py`.
The host gate checks bytes and round trips. It has not been checked on GS
hardware or an emulator. The port owns GS memory placement and residency.

2027-01-01. Active development, ARDK/sparse_cel.pack_8x16.
Optional `line_cost` supports the Into the Pit 44% Game Gear study. The
host test decodes every tile of a contested two-object example and checks
that seven rival objects now fit alongside it. The consumer still owns the
combined scanline test. The default uses the original search. Run
`python -m pytest tools/pipeline/tests/test_sparse_cel.py` for the focused gate.

2027-01-01. Active development, durable ARDK/indexed_cel.export.
`tools/indexed_cel.py` now accepts `pack_tiles(pixels, layout="virtualboy", depth=2)`.
The host gate checks the Into the Pit VIP vector, four-tile order and
rejection of bad dimensions, depth and indices. Run
`python -I -B -m unittest discover -s tools/pipeline/tests -p test_indexed_cel.py`.
The port owns bank parity and native playback checks.

2027-01-01. Active development, durable ARDK/jaguar_spans.export.
Standalone Python tools/jaguar_spans.py takes column-major indexed bytes,
emits byte-pair coverage limits and a conservative horizontal aperture
over an explicit vertical band. split_steps accepts big-endian 16.16
blitter records, checks phase independence and emits two phrase banks
without changing starts or correction pointers. Run
`python -B tools/test_jaguar_spans.py` for hole and lossless round-trip
checks. The Jaguar caller owns portal eligibility and DMA layout. No
runtime or artwork dependency. Provider tests do not qualify hardware.

2027-01-01. Active development, ARDK/indexed_cel.sparse. Offline Python
tools/sparse_cel.py adds a fixed-pivot rational reduction and lossless 8x16
object export for the Into the Pit Game Gear comparison. Indexed output and
signed placement are durable. The sampling look is exploratory. The game
owns display size, effect priority, residency and scanline checks. Run
`python -I -B -m pytest -p no:cacheprovider -q tools/pipeline/tests/test_indexed_cel.py tools/pipeline/tests/test_sparse_cel.py`.
The game-side adoption and physical hardware verdict are separate.

2027-01-01. Active development, durable ARDK/indexed_cel.export.
The standalone Python buffer API in `tools/indexed_cel.py` keeps 4bpp
indices and signed pixel offsets through cropping, mirroring and packing.
The Into the Pit ports supplied the layouts. Consumer bank comparison and
target acceptance belong to the game coordinator. No game inputs bundled.
The common plane encoder keeps the module standalone. Checks compare its
PCE sprite words to `pipeline/pce_format.py` and decode SNES tiles with
`pipeline/snes_genesis_scene.py`. Legacy cross_platform.py bytes are unchanged.
Python 3.14 passed 18 focused cases plus 10 subtests with
`python -I -B -m pytest -p no:cacheprovider -q tools/pipeline/tests/test_indexed_cel.py tools/pipeline/tests/test_cross_platform.py tools/pipeline/tests/test_pce_format.py tools/pipeline/tests/test_snes_genesis_scene.py -k "indexed_cel or cross_platform or sprite_cell or snes_planar_vectors"`.

Active development, durable ARDK/animation.editor. Studio review now
reports `cue_ticks` for named entry pulses. Python 3.12 passed
`python -I -B -m unittest discover -s tools/pipeline/tests -p test_studio_animation.py -k test_named_entry_ticks -v`
with a Studio stand-in, checking a strike shifted from tick 2 to 1,
repeated counter entries and the native candidate header digest.
Sanctuary owns actual Studio takes and gameplay verification.

2026-12-29. Active development, durable ARDK/word_delta.export.
Python 3.12 passed 4/4 host tests for exact records, synthetic 5120-byte
strip reconstruction, unsigned word limits and input rejection. Run
`python -I -B -m unittest discover -s tools/pipeline/tests -p test_word_delta.py -v`.
Into the Pit is the intended consumer. Actual phase sizes, target replay
and timing are separate integration checks.

2026-12-22. Active development, durable ARDK/rig.export. Standalone
`tools/rig_export.py` emits fixed geometry and H40 bounds for translated
anchors. Sprint 59 adds keyword-only `sgdk=True` for the global sprite
cache. Default flight header bytes match f58675d. Python 3.12 and GCC
passed 4/4 checks including generated C against Astral 2308cab
`inc/md_articulated.h` (SHA256
`d9b367daef8a5da9699d6140a15a1c3d923d2b58fcfa091cf2106ba00c2c7558`).
Set ASTRAL_MD_ROOT to that SDK checkout with gcc on PATH, then run
`python -I -B -m unittest discover -s tools/pipeline/tests -p test_rig_export.py -v`.
Without both, the host test skips. A host stand-in checks SGDK call counts,
full SAT parity, links and alternate buffers. API reference checked 2026-12-22
against Stephane-D/SGDK `inc/vdp_spr.h` and `src/vdp_spr.c` at
`9c26b394f100744814863e44ecf8ec065aafb279`. The generated code calls the
game's SGDK. Native performance requires consumer measurement.
Kite Coast 09dd7f0 flight geometry
requires 28 slots, 14 entries and 35 tile columns per line before its courier.
Game benchmark and deployment remain separate. Pending catalogue entry in
docs/ACTIVE/ARDK.md and CAPABILITIES.md.

2026-12-19. Active development. Python 3.12 focused exporter checks pass 15/15 (character 5, actions 3, encounter 3, world 4). Character validation now checks generated C names and file identity. The CLI regression covers 255 exposures of 255 ticks, rejected extra exposure, retained header and hard-linked source protection. Run `python -I -B -m unittest discover -s tools/pipeline/tests -p test_character.py -v` and repeat with `-p "test_astral_*.py"`. This checks offline export only. Existing SDK pins remain unchanged.

2026-12-16. Active development. Sprint 4 adds ardk/world for durable astral-world/1 exports. Four Python 3.12 tests pass including byte-identical output after level reordering. MdLevel field order checked against Astral MD 6ed6a3485e0ddb5db4c96602ce65848c32be5339. Consumer integration remains separate. Pending ARDK/world in docs/ACTIVE/ARDK.md and CAPABILITIES.md. See docs/ASTRAL_S4.md.

2026-12-16. Active development. Sprint 3 adds ardk/actions for durable astral-actions/1 exports. Three focused Python 3.12 tests pass including isolated CLI generation. Astral MD helper signatures checked at 74ff1b3fc4ffb554afc90126e66b5be457dd2c60. Consumer builds and runtime acceptance belong to integration. Pending ARDK/actions in docs/ACTIVE/ARDK.md and CAPABILITIES.md. See docs/ASTRAL_S3.md.

2026-12-16. Sprint 2 exposes ardk/encounter in astral.s1.json. Tool bytes at d497a4500ff69234155fdffd4343702efc0051ba are unchanged. The cross-language host check covers 393216 row/tick pairs. Consumer evidence belongs to Astral MD docs/SPRINT_2.md.

2026-12-15. Active development. The standalone offline encounter compiler passes three focused Python 3.12 tests including isolated CLI export. The durable astral-encounter/1 interchange feeds the separately supplied md_encounter.h. Consumer C integration and gameplay remain outside this check. Pending portfolio addition ARDK/encounter.compile in docs/ACTIVE/ARDK.md and CAPABILITIES.md. See docs/ASTRAL_S1.md for limits and reproduction.

2026-12-15. Character package integration at 269d7d59e007cdbf3584578135dea1495ee8d4ca. Pending ARDK/animation.editor in docs/ACTIVE/ARDK.md and CAPABILITIES.md. The four local engines.lock.json files selected tools/character.py at aa160b28253b2964ebd2a067e5d2644ac4468a41 and inc/md_character.h at Astral MD e748d77181d5ec55dd849adc92baffb73f2948ba. The compiler runs offline. The C header samples the clip in game ticks. Game adapters own the pose banks, action restrictions, hit resolution and sound dispatch.

Headless Edge passed assembly load, scene load, Y placement and clear on all four preview/actor.assembly.json exports. At Y 144 over the same 33-sprite Sanctuary docs/warden-h40.json capture, the opening poses reached these totals, peak line entries and peak line tile columns.

| Assembly | Total | Entries | Columns |
| --- | ---: | ---: | ---: |
| Sanctuary wolf | 34 | 14 | 38 |
| Wilds wolf | 34 | 14 | 38 |
| Kite courier | 35 | 14 | 38 |
| Freight trooper | 36 | 15 | 40 |

These are additive placement estimates for individual assemblies. They retain every captured sprite. Use each game's own replay for actual scene pressure. The separate character desk uses centered reference sheets. Manual editor acceptance and physical hardware remain open.

2026-12-15. Active development over 76014e6aa9736a2722030d50b747da3789466e0e. Pending ARDK/animation.editor in docs/ACTIVE/ARDK.md and CAPABILITIES.md. tools/character_desk.py, Python/Tk 8.6 and existing Pillow. Tiled 49474facaa5ac02ee0460e923b73849d61fb89ba supplies paths and clip. All four live maps passed hidden Tk selection, stepping, drag, scratch saves and rejection after external writes. Used the existing CLI and installed Tk to avoid a new authoring dependency. Context7 absent, reviewed official Python tkinter and Pillow ImageTk docs. Studio CLI studio/pose_rig.gd and studio/sheet_format.gd reviewed at 567a9dc (grid edits underway), Suite observed at fcf5b8446035eb823f4f92dfaa2d7ab5eced3a3c after tests. Godot stable reported the deliberate three-pixel shift in four game takes. Existing wolf-carry rig detected seven pixels and preserved the actor budget. This snapshot review does not claim live synchronization or manual acceptance. Game builds pin aa160b2 for standalone compilation only. Use the full current checkout for interactive preview.

2026-12-15. Pending ARDK/animation.editor in docs/ACTIVE/ARDK.md and CAPABILITIES.md. Browser scene estimate over aa160b28253b2964ebd2a067e5d2644ac4468a41, active development. Verified Sanctuary docs/warden-h40.json field 4006 against Astral tools/md_sat_audit.py at 0a4b4aa. 33 total, 13 entries and 34 columns per line became 34/14/38 with the wolf at Y144. 64x64 overload flagged line 128. Node DOM and canvas simulations, no browser or hardware assertion.

2026-12-15. Active development. Durable md-character/1 in tools/character.py over 3d1071500728e79778b33c625023dd18af83e7f0. Pending ARDK/animation.editor in docs/ACTIVE/ARDK.md and CAPABILITIES.md. Reused the local genesis_anim_document.py constraints and Astral projection convention. Existing assembly and PhwibblesGodot/animation-library handle visual timing but lack a joint, fixed-size 68000 contact table. Saved index unavailable, checked the root catalogue. No third-party runtime or new dependency. The four local character.json files compiled with GCC against inc/md_character.h and passed a first-sample smoke check during development. Each game owns hit policy, routing, art and a separate replay.

2026-12-15. Active development, durable interchange and volatile visual tuning. Pending ARDK/animation.editor in docs/ACTIVE/ARDK.md and CAPABILITIES.md. Over 0f2d80b2aa9c32f21345789d1d2e1ed51c95e1c4 the Python CLI and local stdio tools in README extend timing review to indexed drawings, poses and signed attachment channels. Browser assembly preview estimates actor demand live. tools/studio_animation.py saves exposure rows for ProductionSuite studio/agent.gd 319603deb658956365f31ab8b244ce7ed4f66c5b. Saved catalogue unavailable. Checked local PhwibblesGodot tools/aseprite_review_agent.py and 2026-12-13 production tool review. Selected external Aseprite batch and restricted local MCP because its indexed inputs stay explicit and the live relay would require arbitrary Lua access.

Pins in tools/animation-tools.lock.json. Checked official Pillow Image, Aseprite CLI/Sprite/Palette and MCP SDK migration docs as Context7 unavailable. MIT modelcontextprotocol/python-sdk 9d18f6cc55b52ee062d6b653d4c3eb3209cc95ab src/mcp/server/mcpserver/server.py inspected for API only. oaktreegames/aseprite-live-mcp MIT SECURITY.md, tools/inspect.py and backends/headless.py for separate stdio inspection. Aseprite self-build under EULA, Tiled GPL-2.0-or-later and Godot MIT external only. Four indexed masters created and inspected (three 32x32, one 8x16). Eight Python animation tests and 20 views across four assembly previews passed. Game-owned ROM and gallery evidence in Clockwork Sanctuary, Epoch Wilds, Kite Coast and Heavy Freight. Selected parts only. Automatic Studio paint flattening, bus timing and console acceptance remain outside these checks.

2026-12-14. Active development. Pending portfolio ARDK/animation.editor in docs/ACTIVE/ARDK.md and CAPABILITIES.md. The optional Python/Pillow tool tools/studio_animation.py adds an offline editable Studio comparison to the existing assembly preview. Source based on 61c263d8b3327adfaae6215fce5885e25eb99cfd. Reuses the local assembly projection from tools/animation_assembly.js, pipeline/genesis_anim_document.py and private ProductionSuite 91c121ff14f144a38466597f87277dbadaafd023 via studio/agent.gd (production.gd, director.gd, sheet_format.gd, correction.gd). No Studio code or art bundled. Saved portfolio index unavailable. Local review covered ARDK and the actual Studio inputs.

Verified 2 bridge tests and 4 document tests. On Heavy Freight d68874b the native indexed plant passed the Godot comparison and Director returned 1/1/4/3/2/1 ticks. A separate timing-only Studio correction on that revised assembly returned 2/1/3/3/2/1 without changing game sources. A changed source was rejected. Consumer targets include Heavy Freight, Kite Coast, Clockwork Sanctuary and Epoch Wilds. Game-owned receipts cover their launches. No claim of interactive acceptance, arbitrary paint import or physical hardware verification.

2026-12-14. Active development. ARDK/animation.editor now previews local
ardk-assembly-1 documents with native multipart art in browser JS. Optional
Python CLI tools/animation_workbench.py builds an ignored private picker.
Reuses the existing timeline and game exporters. No new runtime dependency.
Pending docs/ACTIVE/ARDK.md and CAPABILITIES.md under this editor key.
Offline inputs from Kite Coast a89f0d8, Heavy Freight a93f6f0, Epoch Wilds
2371a49 and Clockwork Sanctuary 4fb9d5b. Edge exercised 20 views,
1038 frame/view/phase cases at default zoom without clipping and 2268
script ticks. Checked switching, cancelled discard, synthetic pixels,
seven invalid inputs and document-only save. No new cartridge or hardware
proof. Game-specific stride timing and successful effect assumptions limit
parity. The standalone compiler and Astral runtime pins are unchanged.

2026-12-14. ARDK/animation.editor delta on 3d0fa73aa4443828d7684b0ec332041b8ade2c2d,
pending docs/ACTIVE/ARDK.md and CAPABILITIES.md. Local HTML/JS now
edits named bits, pulses, windows and resolved pose tables. Headless Edge
exercised name assignment, bit 15, pose 255, duplication, undo and JSON
round trip on four in-progress demo documents. Eight scripted examples
matched compiled C99 for 483 ticks with window levels and entry events.
This covers temporary browser fixtures, not manual UI acceptance. The
history reports graph events, not game decisions or final pose selection.

2026-12-14. Private Python genesis_anim_document.export_document on
517fb73c2ba73df0c403c50a9bc46b03e0c5a6e3 compiles optional named bits,
held frame masks and resolved pose pulses for Astral MD d34308a.
Pending ARDK/animation.editor in docs/ACTIVE/ARDK.md and CAPABILITIES.md.
Active development, durable document contract. Existing exporter reused,
no new dependencies. Four Python tests and compiled C99 fixtures based
on the four demo documents passed. Native game proof pending.

2026-12-14 ARDK/animation.editor delta on b9d0247, pending docs/ACTIVE/ARDK.md
and CAPABILITIES.md. Optional moving origin in tools/animation_editor.js
and animation_editor.html. Checked canvas calls against Wilds game/wolf.json
during the jaw pass over a3682a3, including up-left and right projections,
and verified no doubled lift when inspecting the origin. One parent offset,
no orientation inheritance. Editor preview only. No export changes.

2026-12-14 ARDK/animation.editor on c53896c, pending docs/ACTIVE/ARDK.md
and CAPABILITIES.md. Local HTML transition map uses previewRules in
tools/animation_preview.js for both graph navigation and playback.
Headless Edge checked incoming and outgoing navigation and rule focus
in four game documents (23 states), synthetic equal and unequal parent
priorities, and the eight scripts against C. No new exported fields.
The map is a one-state neighborhood, not a full diagram. Human review open.

2026-12-14 ARDK/animation.editor delta on c8eed23 for docs/ACTIVE/ARDK.md
and CAPABILITIES.md. Browser controls in tools/animation_editor.html and
animation_editor.js preview a fixed cel with an attachment or a moving
cel. Uses the same signed pixel convention as Astral MD 312a6c1750225245e8217e7420fa107aff67e361
inc/md_anim_track.h, with no runtime dependency. Headless Edge checked
408 positions (51 explicitly authored lift samples across eight directions)
in both modes on the four preview revisions below. Also checked missing
track retention, unprojected placement and undo, and 483 scripted ticks
against C. Tests observed canvas calls on placeholder cels. Human review,
game-specific sprite transforms and hardware acceptance remain separate.

Offline editor prototype. Pending ARDK/animation.editor for docs/ACTIVE/ARDK.md
and CAPABILITIES.md. HTML and JavaScript tools/animation_editor.html and
animation_editor.js plus animation_preview.js. Added local live and scripted
input playback to the clip editor on f83b19530b156657637cc601c911f3331414bc66.
Dec 14, 2026 host check against Astral MD md_anim_step at
79e9d5bc743e0fe5d83054b6ab574bc38d1051b3 (header unchanged from a6de9b4).
Edge Step agreed with compiled C99 state, frame, remaining hold, pose and
events for all 483 ticks of eight sequences including two event pulses.
The sequences are test inputs, not recorded pad data. Sources at
Kite Coast 24939b792338c24d3b544fd762404717003fd4e3,
Epoch Wilds a3682a353516d24740923574a7b9253409a22ff3,
Heavy Freight af525393508d0374f9fe7ad6393d64590b100f05,
Clockwork Sanctuary 1621e7c63509affa01046afe5517b4c4cb8ca1f4.
Game sessions confirmed unchanged exported tables. No new console builds.
 Uses the existing AnimationFSM document and
browser controls. No external runtime or file service. Headless Edge opened
all four decoded game documents in a temporary harness, changed duration,
duplicated a frame, changed its offset, added and undid an edge, placed a
point, deleted and undid a frame. Python accepted the four edited objects.
Direct file picker, actual downloads, sprite sheet review and human UI
acceptance remain open. The compiler remains authoritative.

December 14. Four working game documents passed compiled C99 pose checks.
Playback checks below. Private Python tools/pipeline/genesis_anim_document.py
on clean base 381fe54. Pending ARDK/animation.offset-track in
docs/ACTIVE/ARDK.md and CAPABILITIES.md. Saved index unavailable,
central animation track search inconclusive. Reuses AnimationFSM and
md_anim_tree.h. No external dependencies.

Use export_document(data) on a decoded AnimationFSM JSON object. Add
metadata.flags mapping names to bit masks. Set each state's metadata.tracks
to a map from a track name to [x,y] signed pixel pairs per cel. Omitted
states get zero offsets. The emitted tree is unchanged. Up to 16 optional
tracks use two ROM bytes per cel each plus descriptors. No RAM clock.
Sample md_anim_offset(&player, &treeName_trackName) after md_anim_step.
Use the same tree for both. Apply facing locally and publish offsets with
the accepted pose. Do not trigger gameplay on repeated display reads.

December 14, active development. Directional layer selection passed a
compiled host check of 96 heading/action/phase combinations using the
Wilds bank shape. Consumer checks below. Private offline Python exporter tools/pipeline/genesis_anim_layers.py
on clean base cffcbca. Proposed ARDK/animation.layers in
docs/ACTIVE/ARDK.md and CAPABILITIES.md. Saved index unavailable,
Markdown sprite attachment search inconclusive. Reuses the existing
Wilds game/wilds.c 2fa8a86 pose layout. Multipart sockets in
md_multipart.h and ARDK multipart/model.py still serve separate pieces.
Whole sprites need only one pose and mirror result. No new dependencies.

ARDK export_layers(name, directions, rows, stride) returns a C header.
Use a unique C symbol, a list of (bank, boolean mirror) pairs and local
cel rows indexed by action then phase. Each axis and stride is 1..256.
Repeated rows share storage. Use md_anim_select(&out, &symbol, facing,
action, phase) with a caller-owned MdAnimSelection. Success writes
pose (bank times stride plus local cel) and mirror. Invalid indices
leave both unchanged. Validate actual art capacity in the game exporter.
The native lookup has no clock or upload side effects.

## Animation tree export, December 14

Call tools/pipeline/genesis_anim_tree.py export_tree(fsm, flags) with an
animation_fsm.AnimationFSM and a mapping of condition names to distinct
single bits in a 16-bit mask. Use a unique non-keyword C name for the graph.
Each state accepts metadata frames as (pose, ticks 1..255, event mask)
triples, defaulting to anim_index for one tick. Optional metadata parent
inherits rules. Higher priority wins, local rules win ties. Conditions are
flag names, !flag, true or anim_complete on a one-shot. Use event bits
instead of callbacks. Maximum 256 states, 255 cels and 255 rules per state.
Compile returned header with Astral MD db231f85442b917b6eda65fcfeff57456580a99b.
Three Python tests and a native C99 inherited damage interrupt passed.
Existing SGDK generation unchanged. No new dependencies.

Pending ARDK/animation.tree-export for docs/ACTIVE/ARDK.md and CAPABILITIES.md.
Offline private Python, 985e780587523cc912bc37d760352e1c015b7063 reuses our
existing AnimationFSM. Saved index unavailable, Markdown animation tree
search inconclusive. Sanctuary planned. Game and hardware acceptance pending.


## Virtual sprite banks, 2026-12-14

Active development. The offline Python packer now supports an optional layout
for the existing Astral MD two-page dictionary contract.

```python
route = [1, 2, 2, 0] * 3  # caller's sequence of requested frame indices
tiles, ids, size = pack_bank(frames, run_route=route, burst=6)
changed_tiles, runs = route_cost(ids, size, route, burst=6)
header = emit_bank(frames, "walk", run_route=route, burst=6)
```

Frame zero starts visible, the hidden page starts unknown, and each request
finishes before the next one. Repeating the visible frame holds both pages.
Every other request targets the hidden page, including a swap with zero writes.
Burst limits are in tiles (1 through 65535). The route supplies loop returns
explicitly. With `canonical=True`, pass logical indices to `emit_bank`. For
`route_cost` use the physical indices of the packed bank. The existing header
sequence comment still measures individual successor pairs on one known page.

The compiler counts adjacent changed destinations, joins the most frequent
source pairs into disjoint chains and breaks ties by first-use ID. It accepts a
permutation only if the measured run count drops on that route. Other routes
can regress. The heuristic preserves the byte size, tile count, frame order
and ABI. No game has adopted the option in this checkpoint.

### Evidence

`python -B tools/test_genesis_virtual_bank.py -v` passed 11 tests. The checks
caught three isolated in-memory mutations (comparing with the visible page,
accepting equal cost and ignoring edge frequency). Eight reference headers
matched the original ARDK `2c9eb799ad40d1af267fef553a196f088efbfffc` with
reordering omitted, covering raw, canonical and hold combinations.

The table uses a six-tile burst. The last two columns count nonempty planner
offers. Changed tiles and dictionary plus u16 index bytes are identical before
and after. Every bank reconstructed its source frames and repacked identically.

| Source | Frames | Bytes | Changed tiles | First use | Reordered |
| --- | ---: | ---: | ---: | ---: | ---: |
| Flannel | 264 | 33,344 | 3,527 | 2,630 | 2,527 |
| Courier | 18 | 5,920 | 19,040 | 10,284 | 9,530 |
| Wolf | 18 | 4,000 | 11,250 | 7,460 | 7,439 |

Read the following indexed sheets from Clockwork Sanctuary
`29e84eab0f2c50c12d6f2900de97a43135a7b91b` via Git objects to exclude active
edits. Use row-major 32px cells, column-major 8px tiles and high nibble first
(`game/bake.py` lines 212–218 and 423–431).

- `docs/media/20261214-77bc3a13-iso-flannel-sheet.png` traverses indices 0 through 263 three times in sheet order.
- `docs/media/20261214-cb6894ab-iso-cast-runner.png` and
  `docs/media/20261214-cb6894ab-iso-cast-wolf.png` use 4,438 patrol requests
  each before visibility culling. Follow `game/main.c` lines 373–374 and
  435–450 starting at tick 0 and take `9 * aim + frame` as at line 144.

A temporary GCC host check used Astral MD
`fc23223945871910a488eed0222a4555b36e1ec3` directly
(`inc/md_virtual_bank.h`, `tools/host_tests/stubs/genesis.h`). It streamed
the six ID tables and routes, accepted each complete offer through plan,
queued and retire, then published and checked every visible index. All six
counts agreed with Python. This excludes preload, DMA boundary splits,
refusals and partial writes. Sanctuary itself uses fixed pose slots. The
results measure the optional compiler layout on its art, with no ROM build,
console timing or gameplay acceptance.

### Pending portfolio handoff

Proposed `ARDK/genesis.virtual-bank` for `docs/ACTIVE/ARDK.md` and
`CAPABILITIES.md` in software-portfolio. The saved Soundings search was
unavailable for “virtual bank”, “tile” and “ARDK”. The December 14 Markdown
review found general tile processing in the ARDK page. This change extends
the existing MIT Python module in place to preserve the native dictionary
format and the exact hidden-page rules from Astral MD's roadmap priority 2
and `docs/COST_CENSUS.md` row 2. No new dependency, engine source or art
is distributed here. The offline API accepts equal native 4bpp frames and
returns a dictionary of 32-byte tiles, flat u16 indices and tiles per pose, or a
C header. Use `tools/pipeline/genesis_virtual_bank.py` lines 6, 66, 96, 111
and 145 (Git blob `a2d69b4b82612e04d1b816021816e94126d37738` on the above
ARDK base), plus `tools/test_genesis_virtual_bank.py`. Coordinator owns
review, final source pin and publication.

December 14 local consumer checkpoint. ARDK 7097397d8bfc5f6d2c5d74e21abd1bf15e76fede
and Astral MD c005e58e5c8c20fefac912255e35639c2fd095f5 are pinned in each engines.lock.json.
- Epoch Wilds e9d6a5f519663af902ae4f6c43b7971ff32b9ba9, game/fight.h, 120 choices, 5254 fields, docs/layers-sat.json.
- Kite Coast 5e53466e52652158151d94614fa5c50f17601b2d, tools/kite_coast/main.c, 768 choices, 1759 sampled fields across five intervals, docs/COURIER.md.
- Heavy Freight c190aea5bb26c9c6413d5db209ac67be6c3c5682, src/freight.c, 30 choices, 1526/1696 fields, docs/*3a6c25a1-freight.json. Isolated Mode 1 profile.
The emulator checks found no overflow in those intervals. Sanctuary f06c97d uses the earlier tree without this selector. No hardware claims.

## Offset tracks in the four game exporters

Animation pins in engines.lock.json point to Astral MD a6de9b47c331b8f5bc4033e3b66f88632e4c1c9a
and ARDK 90d01e3d519ba571d8c4434568d25bb9af52d0f6.
All four authoring documents passed C99 table checks. Headless Edge
exercised the ARDK 74dd6c1 editor with injected File objects. The captured
JSON download blobs matched the edited models and compiled successfully.
Native file dialogs, physical downloads and art alignment in the editor
are unverified. See each local revision's STATE.md for replay limits.

- clockwork-sanctuary b29f2b87974e95a214b532099c6795dedfe27688 game/wolf_tree.json, 707 carried fields, 6385 updates.
- epoch-wilds d9d82833c4dccf9dfcf41ef379ff971d9e149a08 game/wolf.json, 5254 updates including 604 paused.
- kite-coast a365b7315ac58473adfd1c1a08f3988ecab0fbfc tools/kite_coast/courier.json, sole checked over 1759 sampled fields.
- heavy-freight 67970221afc63218b925e78b062d61aeee5d92ee assets/showcases/freight/production/trooper.json, 1526 and 1696 fields in isolated Mode 1.

Emulator evidence only. No new sprite allocation is required by the track sampler.
