# Compile pad actions

Save this as `actions.json` and run `python -I -B tools/astral_actions.py actions.json generated_actions.h` from the ARDK root.

```json
{"schema":"astral-actions/1","bindings":[{"id":"cast","mask":16,"mode":"pressed"}]}
```

Include the generated header with Astral MD's `md_actions.h` on the include path.
Call `ASTRAL_CAST(pad,prev)` with the game's current and previous unsigned 16-bit pad samples.
The game owns sampling and history. Each binding expands to one helper call with a constant mask.

Use 1..16 bindings and exactly the keys shown. IDs must be unique and match
`[a-z][a-z0-9_]{0,31}`. Masks are integers from 1 through 65535. A mask of 48
accepts either 16 or 32. Switching directly from 16 to 32 maintains the hold.

| Mode | When the helper returns true |
| --- | --- |
| held | Any selected bit is down now |
| pressed | No selected bit was down and at least one is down now |
| released | At least one selected bit was down and none is down now |

Use UTF-8 JSON up to 1 MiB and a separate output path. Stop the build on failure.
Run `python -I -B -m unittest discover -s tools/pipeline/tests -p test_astral_actions.py -v` for the Python contract checks.

On 2026-12-16 the saved Soundings index was unavailable. The partial portfolio search
at `b9c56fd13e9d2ca15eb54055a0f0d8b86a5482e8` for pad bindings and input mapping
did not identify this exporter. The compiler follows ARDK's `tools/astral_encounter.py`
at `8ccb5fd299350953683cc10d53f06fd721a62e36` for bounded input and duplicate-key
checks. A standalone standard-library script allows isolated single-file Git exports.
Runtime semantics come from Astral MD `inc/md_actions.h` at
`74ff1b3fc4ffb554afc90126e66b5be457dd2c60`.
