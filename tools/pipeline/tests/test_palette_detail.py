"""Tests for detail-preserving palette tools (pipeline/palette_detail.py)."""

from __future__ import annotations

import math

import pytest

from pipeline.palette_detail import (
    choose_spare_words,
    hue_drift,
    port_distance,
    ramp_collisions,
    remap_tile_pixels,
    shades_merged,
    split_ramp_collisions,
)

# A one-channel toy model: "levels" are 0-7 lightness steps of grey; a source
# word is a lightness 0-100. Lab = (L, 0, 0).
GRID = [(v,) for v in range(8)]


def level_lab(levels):
    return (levels[0] * 100 / 7, 0.0, 0.0)


def source_lab(word):
    return (float(word), 0.0, 0.0)


def nearest(word):
    return min(GRID, key=lambda g: abs(level_lab(g)[0] - word))


def test_ramp_neighbours_that_collide_are_split_in_order() -> None:
    # 45 and 40 both round to level 3 (42.9): one shading step lost.
    assert nearest(45) == nearest(40)
    table = split_ramp_collisions([[45, 40]], nearest, source_lab, level_lab, GRID)
    a, b = table.get(45, nearest(45)), table.get(40, nearest(40))
    assert a != b
    assert level_lab(a)[0] > level_lab(b)[0]       # the lighter stays lighter
    assert ramp_collisions([[45, 40]], lambda w: table.get(w, nearest(w)), source_lab) == 0


def test_words_far_apart_in_the_palette_or_identical_are_left_alone() -> None:
    assert split_ramp_collisions([[40, 40]], nearest, source_lab, level_lab, GRID) == {}
    far = [40] + [0] * 8 + [34]
    assert split_ramp_collisions([far], nearest, source_lab, level_lab, GRID) == {}


def test_port_distance_penalises_hue_more_than_lightness() -> None:
    green = (50.0, -40.0, 30.0)
    darker_green = (40.0, -40.0, 30.0)
    pink = (50.0, 30.0, 5.0)
    assert port_distance(green, darker_green) < port_distance(green, pink)
    assert hue_drift(pink, green)
    assert not hue_drift(green, darker_green)


def test_shades_merged_counts_distinct_sources_shown_alike() -> None:
    dist = lambda a, b: abs(a - b)
    assert shades_merged([[(10, 5), (30, 5)], [(10, 5), (11, 5)]], dist) == 1


def test_choose_spare_words_keeps_locked_entries() -> None:
    dist = lambda a, b: abs(a - b)
    words = choose_spare_words([0, 0], {0}, {50: 10, 52: 5}, range(0, 101), dist)
    assert words[0] == 0
    assert words[1] in (50, 52)


def test_remap_tile_pixels_moves_listed_slots_and_defaults() -> None:
    sheet = bytes([0x12] * 32 + [0x12] * 32)
    out = remap_tile_pixels(sheet, {0: {1: 3}}, default={2: 4}, default_slots=[0, 1])
    assert out[0] == 0x32 and out[32] == 0x14
    with pytest.raises(ValueError):
        remap_tile_pixels(sheet, {0: {5: 6}})
