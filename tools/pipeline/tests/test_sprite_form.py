"""Coverage for form-based shading.

Replaces shading that radiates inward from every edge -- structurally the
defect pixel artists call pillow shading, with uniform tier widths that
are equally structurally banding -- with a light-direction model over
per-region forms.

Two ideas do the work:

- **Segmentation is free and exact.** The source is indexed art, so
  connected components of one palette colour *are* the parts. No
  luminance guessing, no threshold.
- **Thickness normalisation.** Each region's falloff is scaled by its own
  local thickness, so a 2px arm and a 10px torso both read as rounded
  rather than the arm getting a single flat tone.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from PIL import Image  # noqa: E402

from pipeline.sprite_form import (  # noqa: E402
    FormShadingError,
    form_tiers,
    shade_form,
)

GREEN = (145, 218, 0)
SKIN = (218, 145, 36)


def _bar(width: int, height: int = 2, color=GREEN) -> Image.Image:
    image = Image.new("RGBA", (width + 2, height + 2), (0, 0, 0, 0))
    for y in range(1, height + 1):
        for x in range(1, width + 1):
            image.putpixel((x, y), (*color, 255))
    return image


def _row_tiers(tiers, y):
    return [t for t in tiers[y] if t is not None]


def test_lit_edge_is_brightest_and_far_side_darkest():
    tiers = form_tiers(_bar(8), light=(-1, 0), tiers=4)
    row = _row_tiers(tiers, 1)
    assert row[0] == 3
    assert row[-1] == 0


def test_reversing_the_light_reverses_the_gradient():
    left = _row_tiers(form_tiers(_bar(8), light=(-1, 0), tiers=4), 1)
    right = _row_tiers(form_tiers(_bar(8), light=(1, 0), tiers=4), 1)
    assert left == list(reversed(right))


def test_the_gradient_is_monotonic_across_the_form():
    row = _row_tiers(form_tiers(_bar(10), light=(-1, 0), tiers=5), 1)
    assert row == sorted(row, reverse=True)
    assert row[0] == 4 and row[-1] == 0


def test_thin_and_thick_forms_both_span_the_full_ramp():
    # The point of thickness normalisation: a narrow limb must round off
    # like a wide torso does, not collapse to one flat tone.
    thin = _row_tiers(form_tiers(_bar(3), light=(-1, 0), tiers=4), 1)
    thick = _row_tiers(form_tiers(_bar(12), light=(-1, 0), tiers=4), 1)
    assert min(thin) == min(thick) == 0
    assert max(thin) == max(thick) == 3


def test_separate_regions_of_one_colour_shade_independently():
    # Two disconnected bars of the same colour are two forms, not one.
    image = Image.new("RGBA", (12, 3), (0, 0, 0, 0))
    for x in range(0, 4):
        image.putpixel((x, 1), (*GREEN, 255))
    for x in range(8, 12):
        image.putpixel((x, 1), (*GREEN, 255))
    tiers = form_tiers(image, light=(-1, 0), tiers=4)
    assert tiers[1][0] == 3 and tiers[1][3] == 0
    assert tiers[1][8] == 3 and tiers[1][11] == 0


def test_different_materials_shade_independently():
    image = Image.new("RGBA", (10, 3), (0, 0, 0, 0))
    for x in range(0, 4):
        image.putpixel((x, 1), (*GREEN, 255))
    for x in range(4, 8):
        image.putpixel((x, 1), (*SKIN, 255))
    tiers = form_tiers(image, light=(-1, 0), tiers=4)
    assert tiers[1][0] == 3 and tiers[1][3] == 0
    assert tiers[1][4] == 3 and tiers[1][7] == 0


def test_transparent_pixels_have_no_tier():
    tiers = form_tiers(_bar(6), light=(-1, 0), tiers=4)
    assert tiers[0][0] is None


def test_falloff_is_eased_not_linear():
    # Half-Lambert style easing keeps the far side from flattening out
    # when only a few bands are available.
    row = _row_tiers(form_tiers(_bar(16), light=(-1, 0), tiers=5), 1)
    midpoint = row[len(row) // 2]
    assert midpoint < 2, "a linear ramp would sit at the middle tier here"


def test_a_region_with_no_lit_edge_keeps_a_uniform_tone():
    # A fully enclosed region has no boundary facing the light; it must
    # not produce an arbitrary gradient.
    image = Image.new("RGBA", (5, 5), (0, 0, 0, 0))
    for y in range(5):
        for x in range(5):
            image.putpixel((x, y), (*GREEN, 255))
    tiers = form_tiers(image, light=(-1, 0), tiers=4, outside="extend")
    assert len({t for row in tiers for t in row if t is not None}) == 1


def test_shade_form_preserves_the_silhouette_exactly():
    original = _bar(8)
    shaded = shade_form(original, light=(-1, 0), tiers=4)
    assert [p[3] for p in shaded.getdata()] == [p[3] for p in original.getdata()]


def test_shade_form_increases_colour_count():
    shaded = shade_form(_bar(8), light=(-1, 0), tiers=4)
    used = {p[:3] for p in shaded.getdata() if p[3]}
    assert len(used) >= 3


def test_shade_form_respects_a_colour_budget():
    image = Image.new("RGBA", (10, 3), (0, 0, 0, 0))
    for x in range(0, 4):
        image.putpixel((x, 1), (*GREEN, 255))
    for x in range(4, 8):
        image.putpixel((x, 1), (*SKIN, 255))
    with pytest.raises(FormShadingError, match="budget"):
        shade_form(image, light=(-1, 0), tiers=5, max_colors=6)


def test_shade_form_rejects_an_empty_image():
    with pytest.raises(FormShadingError, match="empty"):
        shade_form(Image.new("RGBA", (4, 4)), light=(-1, 0))


def test_shade_form_is_reproducible():
    first = shade_form(_bar(8), light=(-1, 0), tiers=4)
    second = shade_form(_bar(8), light=(-1, 0), tiers=4)
    assert list(first.getdata()) == list(second.getdata())
