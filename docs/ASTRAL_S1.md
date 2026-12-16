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
