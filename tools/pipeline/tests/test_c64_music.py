import json
from pathlib import Path
import struct

import pytest

from pipeline.c64_music import (
    SID_SCORE_MAGIC,
    arrange_for_sid,
    build_report,
    export_ca65,
    export_midi,
    export_sid_score,
    load_chip_song,
)


def _write_song(path: Path):
    path.write_text(json.dumps({
        "schema": "ardk.chip-music.v1",
        "name": "Synthetic title",
        "tick_rate": 60,
        "loop_start_tick": 0,
        "total_ticks": 120,
        "tracks": [
            {"name": "lead", "role": "pulse1", "events": [
                {"start_tick": 0, "duration_ticks": 60, "note": 69, "duty_cycle": 25}
            ]},
            {"name": "harmony", "role": "pulse2", "events": [
                {"start_tick": 0, "duration_ticks": 120, "note": 64}
            ]},
            {"name": "bass", "role": "triangle", "events": [
                {"start_tick": 0, "duration_ticks": 120, "note": 45}
            ]},
            {"name": "drums", "role": "noise", "events": [
                {"start_tick": 30, "duration_ticks": 6, "note": 36}
            ]},
        ],
    }), encoding="utf-8")


def test_pal_arrangement_resamples_and_noise_steals_voice_three(tmp_path):
    path = tmp_path / "song.json"
    _write_song(path)
    result = arrange_for_sid(load_chip_song(path), 50)
    assert result.total_frames == 100
    assert result.noise_burst_frames == 3
    assert result.shared_voice_stolen_frames == 3
    voice_three = [event for event in result.events if event.voice == 2]
    assert [(event.source_role, event.start_frame, event.duration_frames) for event in voice_three] == [
        ("triangle", 0, 25), ("noise", 25, 3), ("triangle", 28, 72),
    ]


def test_noise_burst_policy_is_configurable(tmp_path):
    path = tmp_path / "song.json"
    _write_song(path)
    result = arrange_for_sid(load_chip_song(path), 60, noise_burst_ms=100)
    assert result.noise_burst_frames == 6
    assert result.shared_voice_stolen_frames == 6


def test_exports_are_deterministic_and_well_formed(tmp_path):
    path = tmp_path / "song.json"
    _write_song(path)
    song = load_chip_song(path)
    result = arrange_for_sid(song, 60)
    midi = export_midi(result)
    score = export_sid_score(result)
    assert midi[:4] == b"MThd"
    assert struct.unpack(">H", midi[10:12])[0] == 4
    assert score[:4] == SID_SCORE_MAGIC
    assert score[4] == 1
    assert len(score) < 80
    assert export_midi(result) == midi
    report = build_report(song, result, midi, score)
    assert report["source_events"] == 4
    assert len(report["sha256"]["sid_score"]) == 64
    source = export_ca65(score, "synthetic_sid_score")
    assert ".export synthetic_sid_score" in source
    assert source.endswith("synthetic_sid_score_end:\n")


def test_rejects_overlap_and_bad_schema(tmp_path):
    path = tmp_path / "song.json"
    _write_song(path)
    document = json.loads(path.read_text())
    document["tracks"][0]["events"].append(
        {"start_tick": 20, "duration_ticks": 10, "note": 70}
    )
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="overlap"):
        load_chip_song(path)
    document["schema"] = "wrong"
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="schema"):
        load_chip_song(path)
