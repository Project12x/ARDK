# C64 SID music pipeline

ARDK accepts a source-neutral, monophonic-per-track `ardk.chip-music.v1` score
and deterministically arranges the conventional pulse 1, pulse 2, triangle,
and noise roles onto the SID's three voices. Pulse channels occupy voices 1 and
2. Triangle uses voice 3 except for the short attack of each noise event; noise
then steals voice 3 and the sustained triangle event resumes afterward. The
default 50 ms burst preserves percussion articulation without allowing a long
source rhythm step to erase most of the bass. Set `--noise-burst-ms` to tune it.

```bash
python tools/convert_c64_music.py --input title.json --frame-rate 50
python tools/convert_c64_music.py --input title.json --frame-rate 50 \
  --output-dir generated/title-pal --no-dry-run
```

Dry-run is the default. A written bundle contains:

- assigned type-1 MIDI for inspection and conversion through existing tools;
- `sid-arrangement.json`, retaining waveform, pulse duty, noise mode, gate,
  source role, and exact frame timing that ordinary MIDI cannot represent;
- a compact `ASID` delta-timed command stream as binary and ca65 source; and
- deterministic metadata and SHA-256 hashes.

Generate separate 50 Hz PAL and 60 Hz NTSC bundles. The rational resampling
keeps real-time tempo stable while allowing a target player to advance exactly
one score frame from each video-frame callback.

## MIDI and GoatTracker

MIDI is an interchange and inspection layer, not the fidelity authority.
Program 0 represents pulse, program 1 triangle, and program 2 noise. A tracker
conversion may replace these with project instruments. Keep the arrangement
sidecar beside the MIDI so duty-cycle and noise semantics are not silently lost.

The GoatTracker SNG research path was checked against ChiptuneSAK commit
`8759135b5c9c26dc9da155b006c575243ba5304a` (MIT), principally
`chiptunesak/midi.py`, `chiptunesak/rchirp.py`, and
`chiptunesak/goat_tracker.py`. ARDK uses its row-model and MIDI-to-SNG workflow
as a pattern/reference; it does not copy or vendor ChiptuneSAK. ChiptuneSAK or
GoatTracker can remain an optional external conversion/editing dependency.

## Input schema

Top-level fields are `schema`, `name`, `tick_rate`, `loop_start_tick`,
`total_ticks`, and `tracks`. Each track declares a `role`, optional `priority`,
and sorted non-overlapping `events`. Each event declares `start_tick`,
`duration_ticks`, and MIDI `note`; optional fields are `velocity`, `waveform`,
`duty_cycle`, and `noise_mode` (`long` or `short`). Inputs and collection sizes
are bounded and validated before output.

The binary stream begins with little-endian `<4sBBBBIII`: magic `ASID`, version,
frame rate, three voices, reserved byte, loop frame, total frames, and event
count. Each event has ULEB128 start-frame delta and duration followed by status,
note, SID volume, and waveform parameter. Status contains voice in bits 0-1 and
waveform ID in bits 3-5. The parameter is pulse duty percent for pulse or the
short-noise flag for noise. The target player owns one duration countdown per
voice and clears its gate at zero; this avoids storing a second command for
every note-off.
