# Export a world

Save this as `world.json` and run `python -I -B tools/astral_world.py world.json world_levels.h`.

```json
{"schema":"astral-world/1","levels":[
  {"id":"bay","slot":0,"width":512,"height":224,"viewWidth":320,"viewHeight":224}
]}
```

Use UTF-8 JSON up to 1 MiB with exactly the keys shown. Supply 1..16 levels with unique
IDs matching `[a-z][a-z0-9_]{0,31}` and unique integer slots 0..15. All dimensions
are whole pixels from 1 through 32767. The viewport must fit on both axes.

The standalone compiler emits one static constant per level in slot order. Reordering the
list leaves the header unchanged. Keep the slot fixed when renaming a level to retain its
flag assignment. Update references to the generated C symbol when its ID changes.
Use a separate generated path and stop the build on failure.

Include the output once with Astral MD's `md_world.h` on the include path.
For bay, `md_world_x(&astral_level_bay, desired)` clamps a signed camera origin
to 0..192 pixels. Y stays at zero. The game owns tracking and any `MdWorldState`
it keeps across scene changes. Zero that state for a fresh game.

Run `python -I -B -m unittest discover -s tools/pipeline/tests -p test_astral_world.py -v`.
The checks cover the compiler only. Field order follows Astral MD `inc/md_world.h`
at `6ed6a3485e0ddb5db4c96602ce65848c32be5339`.

On 2026-12-16 the saved Soundings index was unavailable. Partial portfolio search at
`b9c56fd13e9d2ca15eb54055a0f0d8b86a5482e8` for level descriptors, world compilers
and viewport clamps did not identify this export. The compiler adapts the bounded input,
identifier validation and CLI from ARDK `tools/astral_actions.py` at
`b6bbeff527a5b909362082f3ba0240ab1bbbf293` to preserve single-file Git exports
using only the Python standard library.
