"""Deterministic symbolic chip-music arrangement for the three-voice SID.

The input is intentionally source-neutral.  MIDI is emitted for inspection and
tool interchange, while a JSON sidecar and compact command stream retain the
waveform, duty-cycle, noise, gate, and frame-timing information MIDI cannot.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import struct
from typing import Iterable


SCHEMA = "ardk.chip-music.v1"
SID_SCORE_MAGIC = b"ASID"
SID_SCORE_VERSION = 1
ROLES = {"pulse1", "pulse2", "triangle", "noise"}
WAVEFORMS = {"pulse": 0, "triangle": 1, "noise": 2, "saw": 3}
ROLE_VOICE = {"pulse1": 0, "pulse2": 1, "triangle": 2, "noise": 2}
ROLE_PROGRAM = {"pulse1": 0, "pulse2": 0, "triangle": 1, "noise": 2}


@dataclass(frozen=True)
class ChipEvent:
    start_tick: int
    duration_ticks: int
    note: int
    velocity: int = 127
    waveform: str = "pulse"
    duty_cycle: int = 50
    noise_mode: str = "long"

    @property
    def end_tick(self) -> int:
        return self.start_tick + self.duration_ticks


@dataclass(frozen=True)
class ChipTrack:
    name: str
    role: str
    priority: int
    events: tuple[ChipEvent, ...]


@dataclass(frozen=True)
class ChipSong:
    name: str
    tick_rate: int
    loop_start_tick: int
    total_ticks: int
    tracks: tuple[ChipTrack, ...]


@dataclass(frozen=True)
class SidEvent:
    voice: int
    start_frame: int
    duration_frames: int
    note: int
    velocity: int
    waveform: str
    duty_cycle: int
    noise_mode: str
    source_role: str
    source_track: str

    @property
    def end_frame(self) -> int:
        return self.start_frame + self.duration_frames


@dataclass(frozen=True)
class SidArrangement:
    name: str
    source_tick_rate: int
    frame_rate: int
    loop_start_frame: int
    total_frames: int
    events: tuple[SidEvent, ...]
    noise_burst_frames: int
    shared_voice_stolen_frames: int


def _bounded_int(value, name: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be in {minimum}..{maximum}")
    return value


def load_chip_song(path: str | Path) -> ChipSong:
    """Load and strictly validate an ``ardk.chip-music.v1`` JSON score."""
    input_path = Path(path)
    if input_path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("chip-music JSON exceeds the 8 MiB limit")
    document = json.loads(input_path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or document.get("schema") != SCHEMA:
        raise ValueError(f"schema must be {SCHEMA!r}")
    name = document.get("name", input_path.stem)
    if not isinstance(name, str) or not name or len(name) > 128:
        raise ValueError("name must contain 1..128 characters")
    tick_rate = _bounded_int(document.get("tick_rate"), "tick_rate", 1, 1000)
    total_ticks = _bounded_int(document.get("total_ticks"), "total_ticks", 1, 0xFFFFFF)
    loop_start = _bounded_int(document.get("loop_start_tick", 0), "loop_start_tick", 0, total_ticks - 1)
    raw_tracks = document.get("tracks")
    if not isinstance(raw_tracks, list) or not 1 <= len(raw_tracks) <= 16:
        raise ValueError("tracks must contain 1..16 entries")

    tracks: list[ChipTrack] = []
    for track_index, raw_track in enumerate(raw_tracks):
        if not isinstance(raw_track, dict):
            raise ValueError(f"track {track_index} must be an object")
        role = raw_track.get("role")
        if role not in ROLES:
            raise ValueError(f"track {track_index} has unsupported role {role!r}")
        track_name = raw_track.get("name", role)
        if not isinstance(track_name, str) or not track_name or len(track_name) > 128:
            raise ValueError(f"track {track_index} has an invalid name")
        priority = _bounded_int(raw_track.get("priority", 0), "priority", -128, 127)
        raw_events = raw_track.get("events")
        if not isinstance(raw_events, list) or len(raw_events) > 200000:
            raise ValueError(f"track {track_index} events must be a bounded list")
        events: list[ChipEvent] = []
        previous_end = 0
        for event_index, raw_event in enumerate(raw_events):
            if not isinstance(raw_event, dict):
                raise ValueError(f"track {track_index} event {event_index} must be an object")
            start = _bounded_int(raw_event.get("start_tick"), "start_tick", 0, total_ticks - 1)
            duration = _bounded_int(raw_event.get("duration_ticks"), "duration_ticks", 1, total_ticks)
            if start + duration > total_ticks:
                raise ValueError(f"track {track_index} event {event_index} exceeds total_ticks")
            if start < previous_end:
                raise ValueError(f"track {track_index} events overlap or are unsorted")
            note = _bounded_int(raw_event.get("note"), "note", 0, 127)
            velocity = _bounded_int(raw_event.get("velocity", 127), "velocity", 1, 127)
            default_waveform = "triangle" if role == "triangle" else "noise" if role == "noise" else "pulse"
            waveform = raw_event.get("waveform", default_waveform)
            if waveform not in WAVEFORMS:
                raise ValueError(f"track {track_index} event {event_index} has unsupported waveform")
            duty = _bounded_int(raw_event.get("duty_cycle", 50), "duty_cycle", 1, 99)
            noise_mode = raw_event.get("noise_mode", "long")
            if noise_mode not in {"long", "short"}:
                raise ValueError("noise_mode must be 'long' or 'short'")
            events.append(ChipEvent(start, duration, note, velocity, waveform, duty, noise_mode))
            previous_end = start + duration
        tracks.append(ChipTrack(track_name, role, priority, tuple(events)))
    return ChipSong(name, tick_rate, loop_start, total_ticks, tuple(tracks))


def _scale(value: int, numerator: int, denominator: int) -> int:
    fraction = Fraction(value * numerator, denominator)
    return (fraction.numerator * 2 + fraction.denominator) // (2 * fraction.denominator)


def arrange_for_sid(song: ChipSong, frame_rate: int, noise_burst_ms: int = 50) -> SidArrangement:
    """Map four common chip roles to SID, with brief noise attacks stealing voice 3.

    NES-style percussion events frequently retain their channel for a complete
    rhythmic step after the audible attack. Carrying that ownership literally
    to a three-voice SID can erase most of the triangle bass. ARDK therefore
    caps only the arranged SID noise occupancy; the source event and sidecar
    provenance remain unchanged.
    """
    if frame_rate not in (50, 60):
        raise ValueError("frame_rate must be 50 (PAL) or 60 (NTSC)")
    noise_burst_ms = _bounded_int(noise_burst_ms, "noise_burst_ms", 1, 1000)
    noise_burst_frames = max(1, math.ceil(noise_burst_ms * frame_rate / 1000))
    candidates: dict[int, list[tuple[int, int, int, int, ChipTrack, ChipEvent]]] = {0: [], 1: [], 2: []}
    for track_index, track in enumerate(song.tracks):
        voice = ROLE_VOICE[track.role]
        for event in track.events:
            start = _scale(event.start_tick, frame_rate, song.tick_rate)
            end = _scale(event.end_tick, frame_rate, song.tick_rate)
            if end <= start:
                end = start + 1
            if track.role == "noise":
                end = min(end, start + noise_burst_frames)
            role_bias = 1000 if track.role == "noise" else 0
            candidates[voice].append((start, end, role_bias + track.priority, -track_index, track, event))

    arranged: list[SidEvent] = []
    stolen_frames = 0
    for voice, voice_events in candidates.items():
        boundaries = sorted({point for item in voice_events for point in item[:2]})
        segments: list[tuple[int, int, tuple[int, int, int, int, ChipTrack, ChipEvent]]] = []
        for start, end in zip(boundaries, boundaries[1:]):
            active = [item for item in voice_events if item[0] <= start and item[1] >= end]
            if not active:
                continue
            winner = max(active, key=lambda item: (item[2], item[3]))
            if voice == 2 and winner[4].role == "noise":
                stolen_frames += sum(end - start for item in active if item[4].role == "triangle")
            if segments and segments[-1][1] == start and segments[-1][2] == winner:
                segments[-1] = (segments[-1][0], end, winner)
            else:
                segments.append((start, end, winner))
        for start, end, winner in segments:
            track, event = winner[4], winner[5]
            arranged.append(SidEvent(
                voice, start, end - start, event.note, event.velocity,
                event.waveform, event.duty_cycle, event.noise_mode, track.role, track.name,
            ))
    arranged.sort(key=lambda event: (event.start_frame, event.voice, event.end_frame))
    return SidArrangement(
        song.name, song.tick_rate, frame_rate,
        _scale(song.loop_start_tick, frame_rate, song.tick_rate),
        _scale(song.total_ticks, frame_rate, song.tick_rate),
        tuple(arranged), noise_burst_frames, stolen_frames,
    )


def arrangement_document(arrangement: SidArrangement) -> dict:
    return {
        "schema": "ardk.sid-arrangement.v1",
        "name": arrangement.name,
        "source_tick_rate": arrangement.source_tick_rate,
        "frame_rate": arrangement.frame_rate,
        "loop_start_frame": arrangement.loop_start_frame,
        "total_frames": arrangement.total_frames,
        "noise_burst_frames": arrangement.noise_burst_frames,
        "shared_voice_stolen_frames": arrangement.shared_voice_stolen_frames,
        "events": [asdict(event) for event in arrangement.events],
    }


def _vlq(value: int) -> bytes:
    if value < 0:
        raise ValueError("VLQ values cannot be negative")
    result = bytearray([value & 0x7F])
    value >>= 7
    while value:
        result.insert(0, 0x80 | (value & 0x7F))
        value >>= 7
    return bytes(result)


def _midi_track(events: Iterable[tuple[int, int, bytes]], name: str) -> bytes:
    ordered = sorted(events, key=lambda item: (item[0], item[1]))
    body = bytearray(_vlq(0) + b"\xFF\x03" + _vlq(len(name.encode())) + name.encode())
    previous = 0
    for tick, _, payload in ordered:
        body += _vlq(tick - previous) + payload
        previous = tick
    body += b"\x00\xFF\x2F\x00"
    return b"MTrk" + struct.pack(">I", len(body)) + body


def export_midi(arrangement: SidArrangement) -> bytes:
    """Export assigned SID voices as type-1 MIDI; one source frame equals 16 MIDI ticks."""
    ppq = arrangement.frame_rate * 8
    tracks: list[bytes] = []
    tempo_name = arrangement.name.encode("utf-8")[:120]
    tempo_body = bytearray(b"\x00\xFF\x03" + _vlq(len(tempo_name)) + tempo_name)
    tempo_body += b"\x00\xFF\x51\x03\x07\xA1\x20\x00\xFF\x2F\x00"
    tracks.append(b"MTrk" + struct.pack(">I", len(tempo_body)) + tempo_body)
    for voice in range(3):
        midi_events: list[tuple[int, int, bytes]] = []
        last_program = None
        for event in (e for e in arrangement.events if e.voice == voice):
            start = event.start_frame * 16
            end = event.end_frame * 16
            program = ROLE_PROGRAM[event.source_role]
            if program != last_program:
                midi_events.append((start, 0, bytes([0xC0 | voice, program])))
                last_program = program
            velocity = max(1, min(127, event.velocity))
            midi_events.append((start, 2, bytes([0x90 | voice, event.note, velocity])))
            midi_events.append((end, 1, bytes([0x80 | voice, event.note, 0])))
        tracks.append(_midi_track(midi_events, f"SID voice {voice + 1}"))
    return b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), ppq) + b"".join(tracks)


def _uleb128(value: int) -> bytes:
    output = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        output.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(output)


def export_sid_score(arrangement: SidArrangement) -> bytes:
    """Export delta-timed notes for a small target-side SID player.

    Duration travels with note-on rather than as a second gate-off command. A
    player needs one countdown byte/word per SID voice, saving nearly half the
    score data while preserving independent articulation.
    """
    events = sorted(arrangement.events, key=lambda event: (event.start_frame, event.voice))
    stream = bytearray()
    previous_frame = 0
    for event in events:
        stream += _uleb128(event.start_frame - previous_frame)
        stream += _uleb128(event.duration_frames)
        previous_frame = event.start_frame
        waveform = WAVEFORMS[event.waveform]
        status = event.voice | (waveform << 3)
        parameter = event.duty_cycle if event.waveform == "pulse" else (1 if event.noise_mode == "short" else 0)
        stream += bytes((status, event.note, min(15, max(1, math.ceil(event.velocity * 15 / 127))), parameter))
    header = struct.pack(
        "<4sBBBBIII",
        SID_SCORE_MAGIC, SID_SCORE_VERSION, arrangement.frame_rate, 3, 0,
        arrangement.loop_start_frame, arrangement.total_frames, len(events),
    )
    return header + stream


def export_ca65(data: bytes, label: str) -> str:
    if not label or not label.replace("_", "a").isalnum() or label[0].isdigit():
        raise ValueError("ca65 label must be an identifier")
    lines = ["; Generated by ARDK c64_music", f".export {label}", f"{label}:"]
    for offset in range(0, len(data), 16):
        chunk = data[offset:offset + 16]
        lines.append("    .byte " + ", ".join(f"${value:02X}" for value in chunk))
    lines.append(f"{label}_end:")
    return "\n".join(lines) + "\n"


def build_report(song: ChipSong, arrangement: SidArrangement, midi: bytes, score: bytes) -> dict:
    return {
        "schema": SCHEMA,
        "name": song.name,
        "source_tick_rate": song.tick_rate,
        "target_frame_rate": arrangement.frame_rate,
        "source_tracks": len(song.tracks),
        "source_events": sum(len(track.events) for track in song.tracks),
        "sid_events": len(arrangement.events),
        "total_frames": arrangement.total_frames,
        "loop_start_frame": arrangement.loop_start_frame,
        "noise_burst_frames": arrangement.noise_burst_frames,
        "shared_voice_stolen_frames": arrangement.shared_voice_stolen_frames,
        "midi_bytes": len(midi),
        "sid_score_bytes": len(score),
        "sha256": {
            "midi": hashlib.sha256(midi).hexdigest(),
            "sid_score": hashlib.sha256(score).hexdigest(),
        },
    }
