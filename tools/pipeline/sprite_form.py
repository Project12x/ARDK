"""Form-based shading: light direction over thickness-normalised regions.

:mod:`pipeline.sprite_shading` shades inward from every edge by a fixed
number of steps. That is structurally what pixel artists call *pillow
shading* -- tone radiating from the outline inward, which almost never
happens to real surfaces -- and its uniform step width is equally
structurally *banding*. Both are named beginner defects, and together
they explain why that output stays flat in the interior, reads as having
no volume, and comes out subtle rather than sculpted: distance-from-edge
is constant across an interior, and carries no light term at all.

This module replaces the geometry with two ideas.

**Segmentation is exact and free.** The source is indexed art, so the
connected components of a single palette colour *are* the parts of the
figure. No luminance thresholding, no guessing -- and this is precisely
the segmentation the normal-map literature reports automated methods
cannot recover from a finished image.

**Thickness normalisation.** Each region's falloff is scaled by that
region's own depth, following the same principle as Teddy's inflation
("wide areas fat, narrow areas thin") and the Shape Diameter Function. A
2px arm and a 10px torso therefore both read as rounded, where a fixed
step count would give the arm a single flat tone.

Lighting uses Valve's half-Lambert wrap, ``((N·L + 1) / 2)²``, chosen
because it keeps the far side of a form from flattening out when only
three or four bands are available. Intensity resolves through a quantised
ramp index rather than per-pixel arithmetic, which is what the hardware
palette forces anyway.
"""

from __future__ import annotations

from typing import Callable, Mapping, Sequence

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt, label

from pipeline.sprite_shading import build_ramp

__all__ = [
    "FormShadingError",
    "form_tiers",
    "shade_form",
]

RGB = tuple[int, int, int]
Quantizer = Callable[[RGB], RGB]

#: 4-connectivity: diagonal touches are not the same part.
_CONNECTIVITY = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=bool)


class FormShadingError(ValueError):
    """Raised for degenerate inputs or an exceeded colour budget."""


def _regions(rgba: np.ndarray) -> list[np.ndarray]:
    """Connected components of each distinct opaque colour."""
    alpha = rgba[:, :, 3] > 0
    found = []
    colors = {tuple(int(c) for c in rgba[y, x, :3])
              for y, x in zip(*np.nonzero(alpha))}
    for color in sorted(colors):
        mask = alpha & np.all(rgba[:, :, :3] == np.array(color), axis=2)
        labelled, count = label(mask, structure=_CONNECTIVITY)
        for index in range(1, count + 1):
            found.append(labelled == index)
    return found


def form_tiers(
    image: Image.Image,
    *,
    light: tuple[int, int] = (-1, -1),
    tiers: int = 4,
    outside: str = "empty",
) -> list[list[int | None]]:
    """Assign each opaque pixel a tier from its region's lit form.

    ``light`` is the offset toward the light source. Within each region,
    distance is measured from the boundary *facing the light* and
    normalised by that region's own maximum depth, so the full tier range
    is spent across every form regardless of its size.

    ``outside="extend"`` treats the image border as interior, for tiles
    that abut their neighbours; ``"empty"`` treats it as open space.
    """
    if tiers < 2:
        raise FormShadingError(f"shading needs at least 2 tiers; got {tiers}")
    if outside not in ("empty", "extend"):
        raise FormShadingError(f"outside must be 'empty' or 'extend'; got {outside!r}")

    rgba = np.array(image.convert("RGBA"))
    height, width = rgba.shape[:2]
    light_x, light_y = light

    result: list[list[int | None]] = [[None] * width for _ in range(height)]

    for mask in _regions(rgba):
        # The lit boundary: pixels whose neighbour toward the light lies
        # outside this region. Those face the light source.
        shifted = np.zeros_like(mask)
        src_y0, src_y1 = max(0, light_y), min(height, height + light_y)
        src_x0, src_x1 = max(0, light_x), min(width, width + light_x)
        dst_y0, dst_y1 = max(0, -light_y), min(height, height - light_y)
        dst_x0, dst_x1 = max(0, -light_x), min(width, width - light_x)
        if src_y1 > src_y0 and src_x1 > src_x0:
            shifted[dst_y0:dst_y1, dst_x0:dst_x1] = mask[src_y0:src_y1, src_x0:src_x1]
        if outside == "extend":
            # Off-image counts as inside, so a tile edge is not a lit edge.
            outer = np.ones_like(mask)
            outer[dst_y0:dst_y1, dst_x0:dst_x1] = False
            shifted |= outer & mask

        lit_edge = mask & ~shifted
        if not lit_edge.any():
            # Nothing in this region faces the light; keep it uniform
            # rather than inventing a direction.
            base = (tiers - 1) // 2
            for y, x in zip(*np.nonzero(mask)):
                result[int(y)][int(x)] = base
            continue

        # Depth away from the lit boundary, normalised by this region's
        # own reach so every form spends the whole ramp.
        depth = distance_transform_edt(~lit_edge)
        inside = depth[mask]
        reach = float(inside.max()) or 1.0

        for y, x in zip(*np.nonzero(mask)):
            normalised = float(depth[y, x]) / reach          # 0 lit .. 1 far
            n_dot_l = 1.0 - 2.0 * normalised                 # +1 .. -1
            intensity = ((n_dot_l + 1.0) / 2.0) ** 2         # half-Lambert
            tier = int(round(intensity * (tiers - 1)))
            result[int(y)][int(x)] = min(max(tier, 0), tiers - 1)

    return result


def shade_form(
    image: Image.Image,
    *,
    light: tuple[int, int] = (-1, -1),
    tiers: int = 4,
    ramps: Mapping[RGB, Sequence[RGB]] | None = None,
    hue_shift: float = 0.04,
    value_spread: float = 0.45,
    quantizer: Quantizer | None = None,
    max_colors: int | None = None,
    outside: str = "empty",
) -> Image.Image:
    """Recolour a sprite through per-material ramps using form tiers.

    Alpha is never written, so the silhouette cannot move.
    """
    rgba = np.array(image.convert("RGBA"))
    height, width = rgba.shape[:2]
    alpha = rgba[:, :, 3] > 0
    if not alpha.any():
        raise FormShadingError("cannot shade an empty (fully transparent) image")

    materials = sorted({tuple(int(c) for c in rgba[y, x, :3])
                        for y, x in zip(*np.nonzero(alpha))})
    if max_colors is not None and len(materials) * tiers > max_colors:
        raise FormShadingError(
            f"colour budget exceeded: {len(materials)} materials x {tiers} "
            f"tiers = {len(materials) * tiers} colours, limit is {max_colors}"
        )

    table: dict[RGB, Sequence[RGB]] = {}
    for material in materials:
        if ramps and material in ramps:
            table[material] = list(ramps[material])
        else:
            table[material] = build_ramp(
                material, tiers=tiers, hue_shift=hue_shift,
                value_spread=value_spread, quantizer=quantizer,
            )

    assigned = form_tiers(image, light=light, tiers=tiers, outside=outside)
    output = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    for y in range(height):
        for x in range(width):
            if not alpha[y, x]:
                continue
            ramp = table[tuple(int(c) for c in rgba[y, x, :3])]
            tier = assigned[y][x]
            index = min(max(int(tier), 0), len(ramp) - 1)
            output.putpixel((x, y), (*ramp[index], int(rgba[y, x, 3])))
    return output
