# Astral Sprint 1 · ARDK character compiler

Active development, durable character format. Baseline `0cc1df55dfc524a90077e2a4c3823c89f2707166` on 2026-12-15.
The descriptor inventories the existing offline compiler. It has no input role in the export.

From the ARDK root, use Python 3.12 with a fresh output path. The compiler overwrites that file.

```sh
python -B tools/character.py docs/collectible.character.json collectible.h
```

`tools/character.py` reads up to 1 MiB of JSON, validates the package and emits ASCII C tables.
With `tools` on the Python import path, the equivalent in memory is
`character.header(character.read(Path("docs/collectible.character.json")))`.
The compiler file matches the earlier game pin `aa160b28253b2964ebd2a067e5d2644ac4468a41`.

The sample emits one static frame and one clip, `collectible_idle`.
At tick zero the pose is 0, the event mask is zero and the hit box is disabled.
The hurt box uses forward and down offsets followed by half-width and half-height in pixels.
Its inclusive bounds run from −4 to +4 on each axis. Change the third value to 5 and
recompile to widen the contact to 11 × 9 pixels without changing `COLLECTIBLE_IDLE_TICKS` (1).

The consuming game supplies Astral MD's `inc/md_character.h`, stores the tables in ROM
and decides whether overlap awards the pickup. Include the generated tables in one translation
unit to avoid duplicate storage. The game owns sprite art, looping and one-time collection state.
No map, replay or ROM build belongs to this provider. For an existing consumer workflow,
open Clockwork Sanctuary's `game/orchard.tmj` in the shared Tiled project and choose
**Build and Run current room** (see [the game workflows](../README.md#author-a-gameplay-clip)).
That room uses its own hero package. The sample check covers header generation only.

## Compile an encounter

Save the following as `encounter.json` and run from the ARDK root with Python 3.12.

```json
{"schema":"astral-encounter/1","rows":[
  {"at":0,"duration":100,"kind":1,"x":96,"y":32,"halfWidth":4,"halfHeight":4}
]}
```

```sh
python -I -B tools/astral_encounter.py encounter.json encounter.h
python -I -B -m unittest discover -s tools/pipeline/tests -p test_astral_encounter.py -v
```

For this example choose the room's upper left as the origin and define kind 1 as a pickup
in the game adapter. The center is 96 pixels right and 32 down. Inclusive half-extents
cover x 92..100 and y 28..36. The active ticks are 0 through 99. Convert a source
interval to simulation ticks before export, subtracting the start from the exclusive end
to obtain duration. The compiler performs no frame-rate conversion or coordinate shift.

Use UTF-8 JSON up to 1 MiB with exactly the keys shown, no duplicates and 1..128 rows.
Every field in a row is an integer. Start ticks range from 0 to 65534 in nondecreasing
order. Ties retain input order. Duration is 1..65535 with exclusive end at most 65535.
Game-local kinds are 1..255, centers are signed 16-bit pixels and half-extents are 1..127.

Use a separate generated path. Successful output replaces the header. Stop the build on
any error. Include it once in one translation unit with the game's `md_encounter.h` on
the include path. The ROM table costs `ASTRAL_ROW_COUNT * sizeof(MdEncounterRow)` bytes
before linker alignment. Field order follows the example. No script or JSON runs on the MD.
The game owns simulation time, activation, overlap tests and collection state.

### Source scope

2026-12-15, base `2669523388c8367245cac21e649950dc11080e31`. The saved Soundings
index was unavailable. Partial portfolio search at `b9c56fd13e9d2ca15eb54055a0f0d8b86a5482e8`
for encounter and timeline plus the ARDK page did not identify a matching exporter.
The local `tools/character.py` and `tools/pipeline/palette_plan.py` supplied the duplicate-key
and validation patterns. Character exposures lack absolute start ticks and game kinds.
The isolated compiler uses the Python standard library alone so the caller needs only
the pinned script. The CLI tests check output bytes, limits and failure handling.
