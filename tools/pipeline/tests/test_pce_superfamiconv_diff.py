"""Byte-diff regression test: ARDK's PCE encoder vs. SuperFamiconv.

ARDK's ``pce_format.encode_bg_tile``/``rgb888_to_grb333`` are a from-scratch
implementation of the PC Engine's 32-byte 4bpp background tile format and
9-bit GRB333 palette word format. SuperFamiconv (Optiroc/SuperFamiconv,
MIT) has an independent implementation of the same hardware format via its
``-M pce`` mode. This test builds a synthetic tile+palette, runs it through
the built ``superfamiconv.exe``, and asserts ARDK's encoder produces
byte-identical output -- both for tile pixel data and for the raw palette
words.

Two gotchas this test works around, both load-bearing for correctness:

1. SuperFamiconv is free to reorder colors within a subpalette; nothing
   guarantees its palette order matches the order colors were fed in. This
   test never assumes matching order -- it reads back SuperFamiconv's own
   chosen order via the ``-j`` JSON palette output and remaps the source
   pixel indices onto it before comparing tile bytes.
2. SuperFamiconv's native PCE palette *read-back* (asking the tool itself
   to decode its own binary palette output back into colors) is a
   documented bug. This test never does that. It only ever *writes* the
   native palette binary and then reads those bytes directly with Python
   (comparing raw bytes, not asking SuperFamiconv to decode them), and
   separately reads colors via the JSON writer, which is unaffected.

Test colors are pinned to ``PCE_CHANNEL_LEVELS`` -- the confirmed-correct
hardware channel grid {0, 36, 73, 109, 146, 182, 219, 255} restored by the
``PCE_CHANNEL_LEVELS``/``quantize_channel_to_pce`` fix (see
``test_pce_format.py``) -- so the comparison isn't muddied by an unrelated
quantization step landing on a different grid value than expected.
"""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
from PIL import Image

TOOLS_ROOT = Path(__file__).resolve().parents[2]  # .../ardk/tools
ARDK_ROOT = TOOLS_ROOT.parent  # .../ardk
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.pce_format import (  # noqa: E402
    PCE_BG_TILE_BYTES,
    PCE_CHANNEL_LEVELS,
    encode_bg_tile,
    encode_cram_words,
    rgb888_to_grb333,
)

# ---------------------------------------------------------------------------
# Locating the built SuperFamiconv executable.
#
# The binary is a locally built third-party tool, not committed to the
# ardk repo, so this must degrade to a skip (not a failure) wherever it is
# absent -- e.g. CI checkouts that only clone the ardk repo itself.
# ---------------------------------------------------------------------------

_CANDIDATE_EXE_PATHS: tuple[str, ...] = (
    os.environ.get("ARDK_SUPERFAMICONV_EXE", ""),
    # Inside the ardk repo's own tools/ dir, per the checked-in location.
    str(TOOLS_ROOT / "superfamiconv" / "superfamiconv.exe"),
    # Sibling RetroDev/tools/ location the locally built binary and its
    # required MinGW DLLs currently live in on dev machines.
    str(ARDK_ROOT.parent / "tools" / "superfamiconv" / "superfamiconv.exe"),
)


def _find_superfamiconv_exe() -> Path | None:
    for candidate in _CANDIDATE_EXE_PATHS:
        if not candidate:
            continue
        path = Path(candidate)
        if path.is_file():
            return path
    return None


SFC_EXE = _find_superfamiconv_exe()

# ---------------------------------------------------------------------------
# Synthetic source tile: 16 colors so all four bitplanes are exercised
# (indices 0-15 need all 4 bits), every channel value pinned to the
# confirmed-correct hardware grid, and a pixel layout that is asymmetric
# under every dihedral transform so a transposed/mirrored encoding bug
# would be caught.
# ---------------------------------------------------------------------------

_L = PCE_CHANNEL_LEVELS  # (0, 36, 73, 109, 146, 182, 219, 255)

SOURCE_PALETTE_RGB: tuple[tuple[int, int, int], ...] = (
    (_L[0], _L[0], _L[0]),
    (_L[7], _L[0], _L[0]),
    (_L[0], _L[7], _L[0]),
    (_L[0], _L[0], _L[7]),
    (_L[7], _L[7], _L[0]),
    (_L[7], _L[0], _L[7]),
    (_L[0], _L[7], _L[7]),
    (_L[7], _L[7], _L[7]),
    (_L[3], _L[1], _L[5]),
    (_L[5], _L[3], _L[1]),
    (_L[1], _L[5], _L[3]),
    (_L[2], _L[6], _L[4]),
    (_L[6], _L[4], _L[2]),
    (_L[4], _L[2], _L[6]),
    (_L[2], _L[2], _L[2]),
    (_L[6], _L[6], _L[6]),
)
assert len(SOURCE_PALETTE_RGB) == 16
assert len(set(SOURCE_PALETTE_RGB)) == 16, "palette must have 16 distinct colors"

# Deterministic 8x8 fill: every one of the 16 palette indices appears
# exactly 4 times (64 pixels / 16 colors).
SOURCE_PATTERN: tuple[tuple[int, ...], ...] = tuple(
    tuple((x * 3 + y * 5 + x * y * 7) % 16 for x in range(8)) for y in range(8)
)


def _hflip(pattern):
    return tuple(tuple(reversed(row)) for row in pattern)


def _vflip(pattern):
    return tuple(reversed(pattern))


def _transpose(pattern):
    return tuple(tuple(pattern[y][x] for y in range(8)) for x in range(8))


def _rot180(pattern):
    return _vflip(_hflip(pattern))


def test_source_palette_values_are_already_on_the_hardware_channel_grid():
    # Guards against the comparison silently passing/failing because of an
    # unrelated quantization rounding decision rather than the encoder
    # logic under test.
    for color in SOURCE_PALETTE_RGB:
        for channel in color:
            assert channel in PCE_CHANNEL_LEVELS


def test_source_pattern_covers_every_bitplane_and_resists_transposition():
    """Sanity-check the fixture data itself; runs even without superfamiconv.exe."""
    flat = [value for row in SOURCE_PATTERN for value in row]
    assert sorted(set(flat)) == list(range(16))
    for bit in range(4):
        bits_seen = {(value >> bit) & 1 for value in flat}
        assert bits_seen == {0, 1}, f"bitplane {bit} never toggles"
    for name, transform in (
        ("horizontal flip", _hflip),
        ("vertical flip", _vflip),
        ("transpose", _transpose),
        ("180 rotation", _rot180),
    ):
        assert transform(SOURCE_PATTERN) != SOURCE_PATTERN, (
            f"pattern is symmetric under {name}; would not catch a "
            "transposition/mirroring bug"
        )


@dataclass
class SfcArtifacts:
    remap: dict[int, int]
    remapped_pattern: tuple[tuple[int, ...], ...]
    sfc_colors: list[tuple[int, int, int]]
    sfc_tile_bytes: bytes
    sfc_palette_bytes: bytes


@pytest.fixture(scope="module")
def sfc_artifacts(tmp_path_factory: pytest.TempPathFactory) -> SfcArtifacts:
    if SFC_EXE is None:
        checked = ", ".join(p for p in _CANDIDATE_EXE_PATHS if p)
        pytest.skip(
            "superfamiconv.exe not found (checked: " + checked + "); "
            "skipping ARDK-vs-SuperFamiconv cross-implementation diff"
        )

    work_dir = tmp_path_factory.mktemp("pce_sfc_diff")
    png_path = work_dir / "source.png"

    img = Image.new("P", (8, 8))
    flat_palette: list[int] = []
    for color in SOURCE_PALETTE_RGB:
        flat_palette.extend(color)
    flat_palette.extend([0, 0, 0] * (256 - len(SOURCE_PALETTE_RGB)))
    img.putpalette(flat_palette)
    for y in range(8):
        for x in range(8):
            img.putpixel((x, y), SOURCE_PATTERN[y][x])
    img.save(png_path)

    pal_native_path = work_dir / "palette.dat"
    pal_json_path = work_dir / "palette.json"
    tiles_native_path = work_dir / "tiles.dat"

    palette_cmd = [
        str(SFC_EXE),
        "palette",
        "-i", str(png_path),
        "-M", "pce",
        "-P", "1",
        "-C", "16",
        "-d", str(pal_native_path),
        "-j", str(pal_json_path),
    ]
    result = subprocess.run(palette_cmd, capture_output=True, text=True)
    assert result.returncode == 0, (
        f"superfamiconv palette failed (exit {result.returncode}):\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )

    tiles_cmd = [
        str(SFC_EXE),
        "tiles",
        "-i", str(png_path),
        "-M", "pce",
        "-p", str(pal_json_path),
        "-B", "4",
        "-W", "8",
        "-H", "8",
        "--no-discard",
        "--no-flip",
        "-d", str(tiles_native_path),
    ]
    result = subprocess.run(tiles_cmd, capture_output=True, text=True)
    assert result.returncode == 0, (
        f"superfamiconv tiles failed (exit {result.returncode}):\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )

    # Read colors back via the JSON writer only -- never via SuperFamiconv's
    # own native-palette decode path (documented bug).
    pal_json = json.loads(pal_json_path.read_text())
    hex_colors = pal_json["palettes"][0]
    assert len(hex_colors) == 16

    def _hex_to_rgb(value: str) -> tuple[int, int, int]:
        value = value.lstrip("#")
        return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))

    sfc_colors = [_hex_to_rgb(h) for h in hex_colors]

    # SuperFamiconv may reorder colors within the subpalette -- remap our
    # source pixel indices onto its chosen ordering by RGB value rather
    # than assuming the orders line up.
    remap: dict[int, int] = {}
    for src_idx, rgb in enumerate(SOURCE_PALETTE_RGB):
        assert rgb in sfc_colors, (
            f"source color {rgb} not found in superfamiconv's palette {sfc_colors}"
        )
        remap[src_idx] = sfc_colors.index(rgb)
    assert len(set(remap.values())) == 16, "remap must be a bijection"

    remapped_pattern = tuple(tuple(remap[v] for v in row) for row in SOURCE_PATTERN)

    return SfcArtifacts(
        remap=remap,
        remapped_pattern=remapped_pattern,
        sfc_colors=sfc_colors,
        sfc_tile_bytes=tiles_native_path.read_bytes(),
        sfc_palette_bytes=pal_native_path.read_bytes(),
    )


def _describe_first_diff(label_a: str, a: bytes, label_b: str, b: bytes) -> str:
    first_diff = next(i for i in range(len(a)) if a[i] != b[i])
    return (
        f"byte diff at offset {first_diff}: "
        f"{label_a}=0x{a[first_diff]:02x} {label_b}=0x{b[first_diff]:02x}\n"
        f"{label_a}={a.hex()}\n{label_b}={b.hex()}"
    )


def test_bg_tile_matches_superfamiconv_pce_tiles_output(sfc_artifacts: SfcArtifacts):
    ardk_bytes = encode_bg_tile([list(row) for row in sfc_artifacts.remapped_pattern])

    assert len(ardk_bytes) == PCE_BG_TILE_BYTES == 32
    assert len(sfc_artifacts.sfc_tile_bytes) == PCE_BG_TILE_BYTES

    assert ardk_bytes == sfc_artifacts.sfc_tile_bytes, _describe_first_diff(
        "ardk", ardk_bytes, "sfc", sfc_artifacts.sfc_tile_bytes
    )


def test_palette_words_match_superfamiconv_native_palette_bytes(sfc_artifacts: SfcArtifacts):
    # SuperFamiconv's native PCE palette output: 16 colors x 2 bytes,
    # 16-bit little-endian 9-bit GRB words -- the exact wire format
    # pce_format.encode_cram_words produces. Read directly as raw bytes
    # (never through SuperFamiconv's own buggy read-back path).
    assert len(sfc_artifacts.sfc_palette_bytes) == 32

    ardk_words = [rgb888_to_grb333(*rgb) for rgb in sfc_artifacts.sfc_colors]
    ardk_bytes = encode_cram_words(ardk_words)

    assert ardk_bytes == sfc_artifacts.sfc_palette_bytes, _describe_first_diff(
        "ardk", ardk_bytes, "sfc", sfc_artifacts.sfc_palette_bytes
    )

    # Cross-check via the unpacked 16-bit LE words too, for a clearer
    # failure message on the actual (g, r, b) values if this regresses.
    sfc_words = list(struct.unpack("<16H", sfc_artifacts.sfc_palette_bytes))
    assert sfc_words == ardk_words
