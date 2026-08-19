"""Coverage for CrossPlatformExporter's colour-conversion formulas.

``_quantize_color`` (RGB -> platform-quantized RGB) and ``_encode_palette``
(RGB -> packed platform palette bytes) each hand-rolled a per-format
mask-truncation formula (``(v >> N) << N`` / ``(v >> N) & mask``) for all
four of Genesis (bgr333, 3-bit), Master System (rgb222, 2-bit), Game Gear
(rgb444, 4-bit) and GBC (rgb555, 5-bit). Mask truncation zeroes a channel's
low bits instead of snapping to the nearest of the ``2**bits`` legal,
evenly-spaced 8-bit values -- a different bug shape from (but the same bug
family as) the floor-vs-round bug ``pipeline.color_grid`` was extracted to
fix elsewhere. These tests pin, per format, an input where the old
mask-truncated result and the corrected ``color_grid``-backed result
provably disagree.
"""

from __future__ import annotations

from pathlib import Path
import sys

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.color_grid import channel_levels  # noqa: E402
from pipeline.cross_platform import CrossPlatformExporter, Platform  # noqa: E402


def _exporter() -> CrossPlatformExporter:
    return CrossPlatformExporter()


# Per format: (platform, bit depth, input channel value, old mask-truncated
# byte, new round-based byte). Each input value is the smallest 0-255 value
# at which floor(value >> shift) and round(value * max_index / 255) select
# a different legal index -- found by scanning all 256 inputs against both
# formulas, so this is not a hand-picked/lucky case.
_QUANTIZE_CASES = [
    ("bgr333", Platform.GENESIS, 3, 19, 0, 36),
    ("rgb222", Platform.MASTER_SYSTEM, 2, 43, 0, 85),
    ("rgb444", Platform.GAME_GEAR, 4, 9, 0, 17),
    ("rgb555", Platform.GAMEBOY_COLOR, 5, 5, 0, 8),
]


def test_quantize_color_formats_are_named_and_bit_depths_match_investigation():
    # Sanity-check the fixture table itself against the shared primitive
    # before trusting the derived old/new bytes below.
    for color_format, _platform, bits, value, _old, new in _QUANTIZE_CASES:
        levels = channel_levels(bits)
        assert new in levels, (color_format, value, new)


def test_quantize_color_uses_rounded_grid_not_shift_truncation():
    exporter = _exporter()
    for color_format, platform, bits, value, old_byte, new_byte in _QUANTIZE_CASES:
        result = exporter._quantize_color((value, 0, 0), platform)
        assert result[0] == new_byte, (
            f"{color_format}: quantizing R={value} must round to the "
            f"nearest {bits}-bit legal level ({new_byte}), got {result[0]}"
        )
        assert result[0] != old_byte, (
            f"{color_format}: quantizing R={value} regressed to the old "
            f"mask-truncated byte ({old_byte})"
        )
        # G and B stay at legal index 0 for both formulas at input 0, so
        # they isolate the R-channel divergence above from any G/B bug.
        assert result[1] == 0
        assert result[2] == 0


def test_quantize_color_endpoints_stay_exact_at_every_bit_depth():
    # 0 and 255 are always legal levels regardless of bit depth -- a
    # regression here would mean the grid lookup itself is broken, not
    # just the rounding direction.
    exporter = _exporter()
    for _color_format, platform, _bits, _value, _old, _new in _QUANTIZE_CASES:
        assert exporter._quantize_color((0, 0, 0), platform) == (0, 0, 0)
        assert exporter._quantize_color((255, 255, 255), platform) == (255, 255, 255)


def _decode_bgr333_word(data: bytes) -> tuple[int, int, int]:
    word = (data[0] << 8) | data[1]
    return ((word >> 1) & 0x07, (word >> 5) & 0x07, (word >> 9) & 0x07)


def _decode_rgb222_byte(data: bytes) -> tuple[int, int, int]:
    byte = data[0]
    return (byte & 0x03, (byte >> 2) & 0x03, (byte >> 4) & 0x03)


def _decode_rgb444_word(data: bytes) -> tuple[int, int, int]:
    word = data[0] | (data[1] << 8)
    return (word & 0x0F, (word >> 4) & 0x0F, (word >> 8) & 0x0F)


def _decode_rgb555_word(data: bytes) -> tuple[int, int, int]:
    word = data[0] | (data[1] << 8)
    return (word & 0x1F, (word >> 5) & 0x1F, (word >> 10) & 0x1F)


# Per format: (platform, decoder, input channel value, old floor-divided
# index, new rounded index). Same scan-derived divergent inputs as above --
# _encode_palette returns packed *indices*, not RGB bytes, so the old/new
# pair is expressed as an index (0 vs 1), not a byte value.
_ENCODE_CASES = [
    ("bgr333", Platform.GENESIS, _decode_bgr333_word, 19, 0, 1),
    ("rgb222", Platform.MASTER_SYSTEM, _decode_rgb222_byte, 43, 0, 1),
    ("rgb444", Platform.GAME_GEAR, _decode_rgb444_word, 9, 0, 1),
    ("rgb555", Platform.GAMEBOY_COLOR, _decode_rgb555_word, 5, 0, 1),
]


def test_encode_palette_uses_rounded_index_not_floor_divided_index():
    exporter = _exporter()
    for color_format, platform, decode, value, old_index, new_index in _ENCODE_CASES:
        data = exporter._encode_palette([(value, 0, 0)], platform)
        r_index, g_index, b_index = decode(data)
        assert r_index == new_index, (
            f"{color_format}: encoding R={value} must select the rounded "
            f"index {new_index}, got {r_index}"
        )
        assert r_index != old_index, (
            f"{color_format}: encoding R={value} regressed to the old "
            f"floor-divided index {old_index}"
        )
        # G and B are 0 in the input, which is legal index 0 under both the
        # old and new formulas -- confirms the divergence above is really
        # about the R channel's formula, not a shared decoding mistake.
        assert g_index == 0
        assert b_index == 0


def test_encode_palette_byte_length_matches_format_width():
    # bgr333/rgb444/rgb555 are 2 bytes/color; rgb222 is 1 byte/color. A
    # formula change must not have altered the packed layout's width.
    exporter = _exporter()
    two_byte_formats = [
        Platform.GENESIS,
        Platform.GAME_GEAR,
        Platform.GAMEBOY_COLOR,
    ]
    for platform in two_byte_formats:
        data = exporter._encode_palette([(128, 64, 32), (0, 0, 0)], platform)
        assert len(data) == 4

    data = exporter._encode_palette([(128, 64, 32), (0, 0, 0)], Platform.MASTER_SYSTEM)
    assert len(data) == 2
