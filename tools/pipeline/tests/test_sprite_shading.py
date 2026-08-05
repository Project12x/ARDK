"""Coverage for deterministic ramp shading.

This is the non-generative route to colour depth: tiers come from the
sprite's own geometry and colours from hue-shifted ramps, so the result is
reproducible and the silhouette cannot move -- only existing opaque pixels
are recoloured.
"""

from __future__ import annotations

import colorsys
from pathlib import Path
import sys

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from PIL import Image  # noqa: E402

from pipeline.sprite_shading import (  # noqa: E402
    ShadingError,
    build_ramp,
    shade_sprite,
    shading_tiers,
)

# On the true PCE 3-3-3 grid {0,36,73,109,146,182,219,255} -- these were
# (145,218,0)/(218,145,36) before the grid_checker floor-division fix,
# which happened to be off-grid values these tests never actually checked
# for legality, but kept as stale examples of "the PCE grid" regardless.
GREEN = (146, 219, 0)
SKIN = (219, 146, 36)


def _blob(size: int = 8) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    for y in range(1, size - 1):
        for x in range(1, size - 1):
            image.putpixel((x, y), (*GREEN, 255))
    return image


# --- ramps ---------------------------------------------------------------

def test_ramp_has_the_requested_number_of_tiers():
    assert len(build_ramp(GREEN, tiers=3)) == 3
    assert len(build_ramp(GREEN, tiers=5)) == 5


def test_ramp_is_ordered_dark_to_light():
    ramp = build_ramp(GREEN, tiers=3)
    values = [colorsys.rgb_to_hsv(*(c / 255 for c in rgb))[2] for rgb in ramp]
    assert values[0] < values[1] < values[2]


def test_ramp_keeps_the_base_colour_in_the_middle():
    ramp = build_ramp(GREEN, tiers=3, quantizer=None)
    assert ramp[1] == GREEN


def test_ramp_hue_shifts_shadows_cool_and_highlights_warm():
    # The whole point: uniform brightness scaling desaturates toward grey
    # and drives highlights to white. Hue shifting is what makes a ramp
    # read as authored rather than washed out.
    shadow, base, highlight = build_ramp(SKIN, tiers=3, hue_shift=0.06)
    hues = [colorsys.rgb_to_hsv(*(c / 255 for c in rgb))[0] for rgb in
            (shadow, base, highlight)]
    # Require a meaningful shift, not merely a different number: the
    # HSV->RGB->8-bit round trip perturbs hue slightly on its own, so
    # "not equal" is satisfied even when no shift is applied at all.
    assert abs(hues[0] - hues[1]) > 0.01
    assert abs(hues[2] - hues[1]) > 0.01
    # Shadow shifts one way around the wheel, highlight the other.
    assert (hues[0] - hues[1]) * (hues[2] - hues[1]) < 0


def test_ramp_shadows_gain_saturation():
    shadow, base, _highlight = build_ramp(SKIN, tiers=3)
    sat = [colorsys.rgb_to_hsv(*(c / 255 for c in rgb))[1] for rgb in (shadow, base)]
    assert sat[0] >= sat[1]


def test_ramp_never_reaches_pure_white():
    # Pure white in a forced palette acts as a magnet for generators and
    # reads as a blown highlight in a 15-colour sprite. A saturated base
    # cannot reach white however far its value is pushed, so this must be
    # checked with a bright near-grey, where the value cap is what stops it.
    for tiers in (3, 4, 5):
        assert (255, 255, 255) not in build_ramp(GREEN, tiers=tiers)
        assert (255, 255, 255) not in build_ramp((218, 218, 218), tiers=tiers)


def test_ramp_can_snap_to_a_target_grid():
    def snap8(rgb):
        step = 255 / 7
        return tuple(round(round(c / step) * step) for c in rgb)

    ramp = build_ramp(GREEN, tiers=4, quantizer=snap8)
    assert all(snap8(color) == color for color in ramp)


def test_black_still_produces_distinct_tiers():
    # Scaling brightness multiplicatively collapses black to one tone --
    # zero times anything is zero -- so a black material would silently
    # gain no depth at all. Real palettes do use pure black as a material
    # (Zelda's UW4 sprite row is 0F 0F 18 28).
    ramp = build_ramp((0, 0, 0), tiers=3)
    assert len(set(ramp)) > 1, "a black material must still gain tones"


def test_very_dark_colours_separate():
    ramp = build_ramp((36, 36, 36), tiers=4)
    assert len(set(ramp)) >= 3


def test_shading_black_art_adds_colours():
    image = Image.new("RGBA", (6, 6), (0, 0, 0, 0))
    for y in range(1, 5):
        for x in range(1, 5):
            image.putpixel((x, y), (0, 0, 0, 255))
    shaded = shade_sprite(image, light=(-1, -1))
    used = {p[:3] for p in shaded.getdata() if p[3]}
    assert len(used) > 1


def test_bright_colours_keep_their_existing_spread():
    # The dark-colour fix must not change how normal colours ramp.
    ramp = build_ramp(GREEN, tiers=3)
    values = [colorsys.rgb_to_hsv(*(c / 255 for c in rgb))[2] for rgb in ramp]
    assert values[2] > values[1] > values[0]
    assert values[2] - values[0] > 0.2


def test_ramp_rejects_a_degenerate_tier_count():
    with pytest.raises(ShadingError):
        build_ramp(GREEN, tiers=1)


# --- tier assignment -----------------------------------------------------

def test_tiers_light_the_edge_facing_the_light():
    tiers = shading_tiers(_blob(), light=(-1, -1))
    # Top-left interior corner faces the light; bottom-right faces away.
    assert tiers[1][1] == 2
    assert tiers[6][6] == 0
    assert tiers[3][3] == 1      # interior stays base


def test_reversing_the_light_reverses_the_tiers():
    lit = shading_tiers(_blob(), light=(-1, -1))
    flipped = shading_tiers(_blob(), light=(1, 1))
    assert lit[1][1] == 2 and flipped[1][1] == 0
    assert lit[6][6] == 0 and flipped[6][6] == 2


def test_more_tiers_gradate_inward_from_both_edges():
    # With 5 tiers there are two gradation steps either side of the base,
    # so a ramp entry must not go unused: without inward gradation the
    # extra colours are allocated and never painted.
    tiers = shading_tiers(_blob(), light=(-1, -1), tiers=5)
    assert tiers[1][1] == 4      # lit edge, brightest
    assert tiers[2][2] == 3      # one step in from the lit edge
    assert tiers[6][6] == 0      # back edge, darkest
    assert tiers[5][5] == 1      # one step in from the back edge
    used = {t for row in tiers for t in row if t is not None}
    assert used == {0, 1, 2, 3, 4}


def test_three_tiers_keep_a_broad_base_region():
    # At 3 tiers only the outermost ring shades, which is what classic
    # pixel art does; the interior must stay the authored colour.
    tiers = shading_tiers(_blob(), light=(-1, -1), tiers=3)
    assert tiers[3][3] == 1
    assert tiers[4][4] == 1


def _two_tone_tile() -> Image.Image:
    """A fully opaque 8x8 tile: left half one colour, right half another."""
    image = Image.new("RGBA", (8, 8))
    for y in range(8):
        for x in range(8):
            image.putpixel((x, y), (*(GREEN if x < 4 else SKIN), 255))
    return image


def test_alpha_edges_find_nothing_in_a_fully_opaque_tile():
    # Background tiles have no transparency, so alpha-boundary detection
    # has no edges to work with and would shade nothing at all.
    tiers = shading_tiers(_two_tone_tile(), light=(-1, -1), edges="alpha",
                          outside="extend")
    assert {t for row in tiers for t in row} == {1}


def test_material_edges_shade_colour_boundaries():
    # Backgrounds need edges from where one material meets another.
    tiers = shading_tiers(_two_tone_tile(), light=(-1, -1), edges="material",
                          outside="extend")
    assert tiers[4][4] == 2      # first column of the right material: lit
    assert tiers[4][3] == 0      # last column of the left material: shadowed
    assert tiers[4][1] == 1      # interior of the left material: base


def test_extending_outside_prevents_a_seam_at_the_tile_border():
    # Treating the tile border as a boundary would ring every tile on
    # screen with a highlight where it meets its neighbour.
    tiers = shading_tiers(_two_tone_tile(), light=(-1, -1), edges="material",
                          outside="extend")
    assert tiers[0][0] == 1
    assert tiers[7][7] == 1


def test_empty_outside_treats_the_border_as_an_edge():
    tiers = shading_tiers(_two_tone_tile(), light=(-1, -1), edges="material",
                          outside="empty")
    assert tiers[0][0] == 2
    assert tiers[7][7] == 0


def test_material_edges_also_respect_transparency():
    # A sprite's transparent surround is just another material boundary,
    # so material mode must not lose the alpha edges alpha mode found.
    alpha_mode = shading_tiers(_blob(), light=(-1, -1), edges="alpha")
    material_mode = shading_tiers(_blob(), light=(-1, -1), edges="material")
    assert material_mode[1][1] == alpha_mode[1][1] == 2
    assert material_mode[6][6] == alpha_mode[6][6] == 0


def test_shading_a_background_tile_adds_colours_without_a_border_seam():
    tile = _two_tone_tile()
    shaded = shade_sprite(tile, light=(-1, -1), edges="material",
                          outside="extend")
    used = {p[:3] for p in shaded.getdata()}
    assert len(used) > 2
    # Corners sit on no material boundary, so they keep the base tone.
    assert shaded.getpixel((0, 0))[:3] == shaded.getpixel((0, 7))[:3]


def test_transparent_pixels_have_no_tier():
    tiers = shading_tiers(_blob(), light=(-1, -1))
    assert tiers[0][0] is None


# --- shading -------------------------------------------------------------

def test_shading_never_moves_the_silhouette():
    # The guarantee that makes this safe for a port: alpha is untouched, so
    # collision and animation geometry cannot change.
    original = _blob()
    shaded = shade_sprite(original, light=(-1, -1))
    before = [p[3] for p in original.convert("RGBA").getdata()]
    after = [p[3] for p in shaded.convert("RGBA").getdata()]
    assert before == after


def test_shading_preserves_partial_alpha():
    # A blob with only 0/255 alpha cannot detect an implementation that
    # rewrites every opaque pixel to fully opaque, so use a soft edge.
    image = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
    for y in range(1, 3):
        for x in range(1, 3):
            image.putpixel((x, y), (*GREEN, 128))
    shaded = shade_sprite(image, light=(-1, -1))
    assert [p[3] for p in shaded.getdata()] == [p[3] for p in image.getdata()]


def test_shading_increases_the_colour_count():
    original = _blob()
    shaded = shade_sprite(original, light=(-1, -1))
    before = {p[:3] for p in original.convert("RGBA").getdata() if p[3]}
    after = {p[:3] for p in shaded.convert("RGBA").getdata() if p[3]}
    assert len(before) == 1
    assert len(after) >= 3


def test_each_source_colour_gets_its_own_ramp():
    image = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
    for y in range(4):
        for x in range(4):
            image.putpixel((x, y), (*(GREEN if x < 2 else SKIN), 255))
    shaded = shade_sprite(image, light=(-1, -1))
    left = {shaded.getpixel((x, y))[:3] for y in range(4) for x in range(2)}
    right = {shaded.getpixel((x, y))[:3] for y in range(4) for x in range(2, 4)}
    assert not (left & right), "materials must not share ramp colours"


def test_explicit_ramps_override_derived_ones():
    custom = [(1, 1, 1), (2, 2, 2), (3, 3, 3)]
    shaded = shade_sprite(_blob(), light=(-1, -1), ramps={GREEN: custom})
    used = {p[:3] for p in shaded.convert("RGBA").getdata() if p[3]}
    assert used <= set(custom)


def test_shading_respects_a_colour_budget():
    image = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
    for y in range(4):
        for x in range(4):
            image.putpixel((x, y), (*(GREEN if x < 2 else SKIN), 255))
    with pytest.raises(ShadingError, match="budget"):
        shade_sprite(image, light=(-1, -1), tiers=4, max_colors=4)


def test_ramp_shaping_reaches_shade_sprite():
    # Without pass-through these tune nothing, silently ignoring the caller.
    subtle = shade_sprite(_blob(), light=(-1, -1), value_spread=0.1)
    strong = shade_sprite(_blob(), light=(-1, -1), value_spread=0.9)
    assert list(subtle.getdata()) != list(strong.getdata())

    narrow = shade_sprite(_blob(), light=(-1, -1), hue_shift=0.0)
    wide = shade_sprite(_blob(), light=(-1, -1), hue_shift=0.12)
    assert list(narrow.getdata()) != list(wide.getdata())


def test_shading_rejects_an_empty_sprite():
    with pytest.raises(ShadingError, match="empty"):
        shade_sprite(Image.new("RGBA", (4, 4)), light=(-1, -1))


def test_shading_is_reproducible():
    first = shade_sprite(_blob(), light=(-1, -1))
    second = shade_sprite(_blob(), light=(-1, -1))
    assert list(first.getdata()) == list(second.getdata())
