"""Coverage for the shared, platform-agnostic N-bit colour grid primitive.

This grid formula (``round(index * 255 / (2 ** bits - 1))``) was extracted
from the PC Engine's ``PCE_CHANNEL_LEVELS`` after the same floor-division
bug independently recurred on the Genesis/Mega Drive side. These tests
pin the bug at the shared primitive's bit depths (3: PCE and Genesis) and
prove genericity at bit depths neither platform uses (2 and 5), so the
abstraction is provably general rather than Genesis-shaped-with-extra-steps.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.color_grid import (  # noqa: E402
    ColorGridError,
    channel_levels,
    quantize_channel,
)


def test_channel_levels_at_3_bits_is_the_rounded_not_floored_grid():
    # The exact grid this bug family is about: floor division on
    # reconstruction legalises {0,36,72,109,145,182,218,255}; rounding
    # gives the true hardware grid below. This is the PC Engine's and the
    # Genesis's shared 3-bit-per-channel grid.
    assert channel_levels(3) == (0, 36, 73, 109, 146, 182, 219, 255)
    assert channel_levels(3) != (0, 36, 72, 109, 145, 182, 218, 255)


def test_quantize_channel_at_3_bits_snaps_to_the_nearest_legal_level():
    for level in channel_levels(3):
        assert quantize_channel(level, 3) == level
    # 145 sits nearer to legal 146 than to 109, and must not resolve to
    # the old floor-divided 145.
    assert quantize_channel(145, 3) == 146
    assert quantize_channel(0, 3) == 0
    assert quantize_channel(255, 3) == 255


def test_quantize_channel_rejects_out_of_range_values():
    with pytest.raises(ColorGridError, match="0-255"):
        quantize_channel(256, 3)
    with pytest.raises(ColorGridError, match="0-255"):
        quantize_channel(-1, 3)


def test_channel_levels_rejects_invalid_bit_depths():
    with pytest.raises(ColorGridError, match="1-8"):
        channel_levels(0)
    with pytest.raises(ColorGridError, match="1-8"):
        channel_levels(-1)


def test_channel_levels_rejects_bit_depths_above_8():
    # Above 8 bits, 2**bits indices must round into only 256 possible 8-bit
    # outputs -- by the pigeonhole principle the result can never be
    # distinct and strictly increasing (e.g. channel_levels(9) collapses
    # indices 0 and 1 to the same output, 0). An easy off-by-one (passing a
    # byte count instead of a bit count) must raise, not silently return a
    # degenerate grid.
    with pytest.raises(ColorGridError, match="1-8"):
        channel_levels(9)
    with pytest.raises(ColorGridError, match="1-8"):
        channel_levels(16)


def test_channel_levels_rejects_bool_as_bits():
    # bool is an int subclass in Python (isinstance(True, int) is True), so
    # a plain `isinstance(bits, int)` check silently accepts True as 1 and
    # False as 0 instead of rejecting the type error it actually is.
    with pytest.raises(ColorGridError, match="1-8"):
        channel_levels(True)
    with pytest.raises(ColorGridError, match="1-8"):
        channel_levels(False)


@pytest.mark.parametrize("bits", [1, 2, 3, 4, 5, 6, 7, 8])
def test_channel_levels_is_generic_across_bit_depths(bits):
    # Genericity smoke test: bits=5 (32 levels, a plausible SNES depth)
    # and bits=2 (4 levels, a plausible Game Boy greyscale depth) are
    # neither platform this module was extracted from (PCE/Genesis both
    # use bits=3). No PCE- or Genesis-specific special-casing exists in
    # channel_levels/quantize_channel, so every bit depth must produce a
    # correctly rounded, monotonically increasing, 0-to-255-spanning
    # tuple of exactly the right length.
    levels = channel_levels(bits)

    assert len(levels) == 2 ** bits
    assert levels[0] == 0
    assert levels[-1] == 255
    assert all(a < b for a, b in zip(levels, levels[1:]))  # strictly increasing
    assert all(0 <= level <= 255 for level in levels)

    max_index = len(levels) - 1
    expected = tuple(round(index * 255 / max_index) for index in range(len(levels)))
    assert levels == expected


def test_channel_levels_bits_5_and_2_are_the_named_smoke_test_cases():
    # bits=5: 32 levels, a plausible SNES depth.
    levels5 = channel_levels(5)
    assert len(levels5) == 32
    assert levels5[0] == 0
    assert levels5[-1] == 255
    assert levels5 == tuple(round(i * 255 / 31) for i in range(32))

    # bits=2: 4 levels, a plausible Game Boy greyscale depth. 255/3 = 85
    # exactly, so this is also a useful "no rounding drama" sanity case.
    levels2 = channel_levels(2)
    assert levels2 == (0, 85, 170, 255)


@pytest.mark.parametrize("bits", [2, 3, 5, 8])
def test_quantize_channel_always_returns_a_member_of_channel_levels(bits):
    levels = channel_levels(bits)
    for value in range(0, 256, 7):
        assert quantize_channel(value, bits) in levels
