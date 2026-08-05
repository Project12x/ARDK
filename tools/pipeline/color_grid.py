"""Generic evenly-spaced per-channel colour grid, shared across platforms.

Console video hardware quantizes each RGB channel to a small, fixed number
of bits (Genesis/PC Engine: 3, SNES/GBC/GBA/Neo Geo: 5, Game Boy greyscale:
2, Amiga/Lynx: 4, ...). Whatever the bit depth, the legal 8-bit values a
channel can represent are always evenly spaced across 0-255, and must be
derived by rounding, not floor division:

    channel_levels(bits)[index] == round(index * 255 / (2 ** bits - 1))

Floor division (``index * 255 // (2 ** bits - 1)``) looks equivalent but
silently legalises a value one unit low on the bottom half of every step
(e.g. for a 3-bit channel, floor division reconstructs index 2 as 72
instead of the true 73). This module exists so every platform's channel
conversion computes the grid from this one formula instead of hand-rolling
it -- which is exactly how the bug happened twice already: the PC Engine's
``PCE_CHANNEL_LEVELS`` and, independently, the Genesis/Mega Drive's
``GENESIS_LEVELS`` were each derived by hand and each got the rounding
direction wrong in the same place.

This module covers only the linear/evenly-spaced case. It does not cover
non-linear hardware curves (e.g. the Genesis VDP's shadow/highlight DAC
modes, which select between three distinct, measured, non-formulaic
8-entry lookup tables per channel and are unrelated to bit-depth
quantization) -- those stay in their own platform-specific modules.

See :mod:`pipeline.pce_format` (``PCE_CHANNEL_LEVELS``,
``quantize_channel_to_pce``) for the original 3-bit-channel instance this
was extracted from.
"""

from __future__ import annotations

__all__ = [
    "ColorGridError",
    "channel_levels",
    "quantize_channel",
]


class ColorGridError(ValueError):
    """Raised for an invalid bit depth or an out-of-range channel value."""


def channel_levels(bits: int) -> tuple[int, ...]:
    """Return the ``2 ** bits`` legal 8-bit values an N-bit channel can hold.

    Evenly spaced and rounded (not floored) on the way out to 0-255:
    ``round(index * 255 / (2 ** bits - 1))`` for ``index`` in
    ``range(2 ** bits)``. Any code that needs to validate, snap, or list a
    hardware channel's representable colours should call this (or
    :func:`quantize_channel`) instead of hand-rolling the formula -- a
    floor-divided reconstruction silently legalises the wrong value on the
    low side of every step.

    ``bits`` must be in 1-8: above 8, ``2 ** bits`` indices would have to
    round into only 256 possible 8-bit outputs, which is impossible without
    collisions (by the pigeonhole principle) -- the result would silently
    stop being distinct and strictly increasing rather than raising.
    """
    if isinstance(bits, bool) or not isinstance(bits, int) or not 1 <= bits <= 8:
        raise ColorGridError(f"bits must be an int in 1-8; got {bits!r}")
    max_index = (1 << bits) - 1
    return tuple(round(index * 255 / max_index) for index in range(1 << bits))


def quantize_channel(value: int, bits: int) -> int:
    """Snap an 8-bit channel to the nearest value an N-bit channel can hold.

    Returns one of :func:`channel_levels`'s outputs for that bit depth,
    chosen by rounding ``value`` to the nearest legal index rather than
    truncating or floor-dividing.
    """
    if not isinstance(value, int) or not 0 <= value <= 255:
        raise ColorGridError(f"channel must be an int in 0-255; got {value!r}")
    levels = channel_levels(bits)
    max_index = len(levels) - 1
    return levels[round(value * max_index / 255)]
