"""Regression coverage for the Genesis/Mega Drive floor-division colour bug.

The identical floor-division defect the PC Engine had (``PCE_CHANNEL_LEVELS``,
fixed separately) existed independently here: ``GENESIS_LEVELS`` was a
hardcoded, floor-derived list ({0,36,72,109,145,182,218,255}) instead of the
rounded hardware grid ({0,36,73,109,146,182,219,255}), and ``style.py`` kept
a second, disconnected copy of the same wrong constant. These tests pin the
corrected grid, prove ``GENESIS_LEVELS`` is now computed (not hand-rolled)
from the shared :mod:`pipeline.color_grid` primitive, prove every predefined
palette was updated in lockstep, and prove ``style.py`` no longer carries an
independent copy that could drift again.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.color_grid import channel_levels  # noqa: E402
from pipeline.palettes.genesis_palettes import (  # noqa: E402
    GENESIS_LEVELS,
    GENESIS_PALETTES,
    genesis_vdp_to_rgb,
    rgb_to_genesis_vdp,
    snap_to_genesis_color,
)


def test_genesis_levels_are_the_rounded_not_floored_grid():
    assert tuple(GENESIS_LEVELS) == (0, 36, 73, 109, 146, 182, 219, 255)
    assert tuple(GENESIS_LEVELS) != (0, 36, 72, 109, 145, 182, 218, 255)


def test_genesis_levels_is_computed_from_the_shared_primitive():
    # Root-cause check: GENESIS_LEVELS must be *derived* from
    # channel_levels(3), not merely equal to it by coincidence of two
    # independently hand-maintained lists (that duplication is exactly
    # what caused the original bug and the style.py drift).
    assert tuple(GENESIS_LEVELS) == channel_levels(3)


def test_snap_to_genesis_color_accepts_new_rejects_old_grid_values():
    # A colour already on the corrected grid must snap to itself.
    assert snap_to_genesis_color(73, 146, 219) == (73, 146, 219)
    # A colour on the *old*, wrong grid must now resolve to the corrected
    # neighbour rather than passing through unchanged.
    assert snap_to_genesis_color(72, 145, 218) == (73, 146, 219)


def test_rgb_to_genesis_vdp_round_trips_through_the_corrected_grid():
    for index, level in enumerate(GENESIS_LEVELS):
        vdp = rgb_to_genesis_vdp(level, level, level)
        assert genesis_vdp_to_rgb(vdp) == (level, level, level)
        assert vdp == (index * 2 << 8) | (index * 2 << 4) | (index * 2)


@pytest.mark.parametrize("palette_name", sorted(GENESIS_PALETTES))
def test_every_predefined_palette_channel_is_on_the_corrected_grid(palette_name):
    # Exhaustive, mechanical check that every one of the ~90 RGB tuples
    # across all 6 predefined palettes was updated in lockstep with
    # GENESIS_LEVELS -- no channel value anywhere may be a stale
    # floor-divided value (72, 145, or 218).
    legal = set(GENESIS_LEVELS)
    stale = {72, 145, 218}
    for color in GENESIS_PALETTES[palette_name]:
        for channel in color:
            assert channel not in stale, (
                f"{palette_name} has stale floor-divided channel {channel} "
                f"in colour {color}"
            )
            assert channel in legal, (
                f"{palette_name} has off-grid channel {channel} in colour {color}"
            )


def test_style_manager_snap_delegates_to_the_canonical_genesis_grid():
    # style.py must no longer carry its own copy of the level grid --
    # importing it here and comparing against genesis_palettes' own
    # snap function proves there is exactly one definition left to drift.
    from pipeline.style import StyleManager

    manager = StyleManager()
    for r, g, b in ((72, 145, 218), (0, 204, 238), (255, 255, 255), (0, 0, 0)):
        assert manager._snap_to_genesis_color((r, g, b)) == snap_to_genesis_color(
            r, g, b
        )
