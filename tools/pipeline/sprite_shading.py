"""Deterministic ramp shading for low-colour sprite art.

The non-generative route to colour depth. Shading tiers are derived from
the sprite's own geometry and colours from hue-shifted ramps, which gives
three properties a generative pass cannot:

- **The silhouette cannot move.** Only existing opaque pixels are
  recoloured; alpha is never touched. For a port whose collision and
  animation code is written against the original shape, that is a
  guarantee rather than a measurement.
- **It is reproducible.** Same input, same output, no seed, no API, no cost.
- **The palette is bounded up front.** Colour count is exactly
  ``materials x tiers``, known before running.

On ramps: naively scaling RGB brightness desaturates toward grey and
drives highlights to white, which reads as a blown-out yellow-and-white
sprite rather than a shaded one. Real pixel-art ramps *hue-shift* --
shadows toward the cool side of the wheel with rising saturation,
highlights toward the warm side -- and stop short of pure white. That
shift is what makes a ramp look authored.
"""

from __future__ import annotations

import colorsys
from typing import Callable, Mapping, Sequence

from PIL import Image

__all__ = [
    "ShadingError",
    "build_ramp",
    "shade_sprite",
    "shading_tiers",
]

RGB = tuple[int, int, int]
Quantizer = Callable[[RGB], RGB]

#: Highlights stop short of white so they read as lit surface, not blowout.
MAX_HIGHLIGHT_VALUE = 0.95
#: Keep some chroma in highlights for the same reason.
MIN_HIGHLIGHT_SATURATION = 0.15
#: Floor on the brightness a tier step is computed against. Scaling value
#: multiplicatively collapses dark materials -- zero times anything is zero
#: -- so pure black would gain no tones at all. Real palettes do use black
#: as a material, so steps are taken against at least this much brightness.
MIN_STEP_REFERENCE = 0.25


class ShadingError(ValueError):
    """Raised for degenerate inputs or an exceeded colour budget."""


def build_ramp(
    base: RGB,
    *,
    tiers: int = 3,
    hue_shift: float = 0.04,
    value_spread: float = 0.45,
    saturation_spread: float = 0.25,
    quantizer: Quantizer | None = None,
) -> list[RGB]:
    """Build a dark-to-light ramp around ``base``, hue-shifted per tier.

    The base colour sits in the middle of the returned ramp, so existing
    art keeps its authored colour and gains tones either side of it.
    """
    if tiers < 2:
        raise ShadingError(f"a ramp needs at least 2 tiers; got {tiers}")

    hue, saturation, value = colorsys.rgb_to_hsv(*(channel / 255 for channel in base))
    middle = (tiers - 1) // 2

    ramp: list[RGB] = []
    for index in range(tiers):
        if index == middle:
            ramp.append(quantizer(base) if quantizer else base)
            continue

        # -1 at the darkest tier, +1 at the lightest.
        offset = (index - middle) / max(middle, tiers - 1 - middle)

        tier_value = value + offset * value_spread * max(value, MIN_STEP_REFERENCE)
        # Shadows gain chroma, highlights shed a little.
        tier_saturation = saturation * (1 - offset * saturation_spread)
        tier_hue = (hue + offset * hue_shift) % 1.0

        if offset > 0:
            tier_value = min(tier_value, MAX_HIGHLIGHT_VALUE)
            if saturation > 0:
                tier_saturation = max(tier_saturation, MIN_HIGHLIGHT_SATURATION)
        tier_value = min(max(tier_value, 0.0), 1.0)
        tier_saturation = min(max(tier_saturation, 0.0), 1.0)

        rgb = colorsys.hsv_to_rgb(tier_hue, tier_saturation, tier_value)
        color = tuple(int(round(channel * 255)) for channel in rgb)
        ramp.append(quantizer(color) if quantizer else color)

    return ramp


def shading_tiers(
    image: Image.Image,
    *,
    light: tuple[int, int] = (-1, -1),
    tiers: int = 3,
    edges: str = "alpha",
    outside: str = "empty",
) -> list[list[int | None]]:
    """Assign each opaque pixel a shading tier from the image's geometry.

    ``light`` is the offset toward the light source, so ``(-1, -1)`` lights
    from the upper left. A pixel whose neighbour toward the light lies
    across an edge faces the light and takes the top tier; one whose
    neighbour away from the light does takes the bottom tier. Everything
    else keeps the base tier.

    ``edges`` selects what counts as an edge:

    - ``"alpha"`` — only the silhouette. Right for sprites, and the
      default so existing behaviour is unchanged.
    - ``"material"`` — any change of colour, transparency included. Needed
      for background tiles, which are fully opaque and would otherwise
      present no edges at all. Transparency is just another material here,
      so this still finds every edge ``"alpha"`` would.

    ``outside`` selects what lies beyond the image bounds:

    - ``"empty"`` — the border is an edge. Right for a sprite, which ends
      at its own bounds.
    - ``"extend"`` — the border continues the adjacent material. Required
      for background tiles: they butt against their neighbours on screen,
      so treating the border as an edge would ring every tile with a
      highlight seam.
    """
    if edges not in ("alpha", "material"):
        raise ShadingError(f"edges must be 'alpha' or 'material'; got {edges!r}")
    if outside not in ("empty", "extend"):
        raise ShadingError(f"outside must be 'empty' or 'extend'; got {outside!r}")

    rgba = image.convert("RGBA")
    width, height = rgba.size
    alpha = rgba.load()
    light_x, light_y = light
    base = (tiers - 1) // 2
    # Gradation steps available either side of the base tier. At 3 tiers
    # this is 1, so only the outermost ring shades and the interior keeps
    # the authored colour -- what classic pixel art does. Higher tier
    # counts step further inward instead of leaving ramp entries unpainted.
    steps = max(base, tiers - 1 - base)

    def opaque(x: int, y: int) -> bool:
        return 0 <= x < width and 0 <= y < height and alpha[x, y][3] > 0

    def inside(x: int, y: int) -> bool:
        return 0 <= x < width and 0 <= y < height

    def same_region(x: int, y: int, nx: int, ny: int) -> bool:
        """Whether the neighbour belongs to the same shadable region."""
        if not inside(nx, ny):
            # "extend" carries the current material past the border, so a
            # tile edge is not mistaken for a silhouette edge.
            return outside == "extend"
        if edges == "alpha":
            return alpha[nx, ny][3] > 0
        here, there = alpha[x, y], alpha[nx, ny]
        if here[3] == 0 or there[3] == 0:
            return (here[3] == 0) == (there[3] == 0)
        return here[:3] == there[:3]

    def depth(x: int, y: int, dx: int, dy: int) -> int:
        """Pixels between here and crossing an edge in a given direction."""
        distance = 0
        while distance <= steps:
            step = distance + 1
            if not same_region(x, y, x + dx * step, y + dy * step):
                return distance
            distance += 1
        return steps + 1

    result: list[list[int | None]] = []
    for y in range(height):
        row: list[int | None] = []
        for x in range(width):
            if not opaque(x, y):
                row.append(None)
                continue
            toward = depth(x, y, light_x, light_y)
            away = depth(x, y, -light_x, -light_y)
            if toward < steps and toward <= away:
                row.append(min(tiers - 1, base + (steps - toward)))
            elif away < steps:
                row.append(max(0, base - (steps - away)))
            else:
                row.append(base)
        result.append(row)
    return result


def shade_sprite(
    image: Image.Image,
    *,
    light: tuple[int, int] = (-1, -1),
    tiers: int = 3,
    ramps: Mapping[RGB, Sequence[RGB]] | None = None,
    hue_shift: float = 0.04,
    value_spread: float = 0.45,
    saturation_spread: float = 0.25,
    quantizer: Quantizer | None = None,
    max_colors: int | None = None,
    edges: str = "alpha",
    outside: str = "empty",
) -> Image.Image:
    """Recolour a sprite through per-material ramps, preserving its shape.

    Every distinct opaque colour is treated as one material and gets its
    own ramp, so a tunic and skin shade independently rather than sharing
    tones. Supply ``ramps`` to override the derived ones for any material.
    """
    rgba = image.convert("RGBA")
    width, height = rgba.size
    pixels = rgba.load()

    materials = sorted({
        pixels[x, y][:3]
        for y in range(height) for x in range(width)
        if pixels[x, y][3] > 0
    })
    if not materials:
        raise ShadingError("cannot shade an empty (fully transparent) sprite")

    if max_colors is not None and len(materials) * tiers > max_colors:
        raise ShadingError(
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
                value_spread=value_spread, saturation_spread=saturation_spread,
                quantizer=quantizer,
            )

    assigned = shading_tiers(image, light=light, tiers=tiers,
                             edges=edges, outside=outside)
    output = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    for y in range(height):
        for x in range(width):
            pixel = pixels[x, y]
            if pixel[3] == 0:
                continue
            ramp = table[pixel[:3]]
            tier = assigned[y][x]
            index = min(max(int(tier), 0), len(ramp) - 1)
            output.putpixel((x, y), (*ramp[index], pixel[3]))
    return output
