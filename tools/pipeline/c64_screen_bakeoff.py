"""Role-aware bakeoff helpers for VIC-II multicolor character screens.

The base screen optimizer deliberately treats source RGB pixels as anonymous.
That is the right default for photographs and unlabelled artwork, but indexed
retro art often carries stronger information: palette indices name semantic
roles such as background, terrain, water, and accent.  This module keeps that
role map explicit, applies deterministic solid or ordered-dither target
patterns, and then delegates all hardware packing to the proven optimizer.

Nothing here changes :func:`optimize_c64_multicolor_screen`; callers opt into
role-aware candidates and can compare their neutral CIE76 fidelity with the
ordinary RGB optimum before choosing an aesthetic tradeoff.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math
from typing import Iterable, Mapping, Sequence

from PIL import Image

from .c64_export import C64_MAX_CHARACTERS, encode_multicolor_character
from .c64_screen import C64MulticolorScreen, optimize_c64_multicolor_screen
from .palette_converter import C64_PALETTE, color_distance_lab, rgb_to_lab


RGB = tuple[int, int, int]


@dataclass(frozen=True)
class C64RolePattern:
    """A pair-aligned repeating target-color pattern for one source role.

    ``width_pairs`` is measured in VIC-II multicolor logical pixels.  Each
    pattern entry therefore covers two adjacent physical source pixels.  This
    makes ordered dithers survive the target's horizontal pair collapse.
    """

    width_pairs: int
    height_pixels: int
    colors: tuple[int, ...]

    def __post_init__(self) -> None:
        if self.width_pairs < 1 or self.height_pixels < 1:
            raise ValueError("role-pattern dimensions must be positive")
        if len(self.colors) != self.width_pairs * self.height_pixels:
            raise ValueError("role-pattern color count must match its dimensions")
        if any(color < 0 or color > 15 for color in self.colors):
            raise ValueError("role-pattern C64 colors must be in the range 0-15")

    @classmethod
    def solid(cls, color: int) -> "C64RolePattern":
        """Return a solid target-color role."""
        return cls(width_pairs=1, height_pixels=1, colors=(color,))

    @classmethod
    def ordered_2x2(
        cls,
        top_left: int,
        top_right: int,
        bottom_left: int,
        bottom_right: int,
    ) -> "C64RolePattern":
        """Return a two-logical-pixel by two-scanline ordered pattern."""
        return cls(
            width_pairs=2,
            height_pixels=2,
            colors=(top_left, top_right, bottom_left, bottom_right),
        )

    def color_at(self, x: int, y: int) -> int:
        """Return the target color for one physical pixel coordinate."""
        logical_x = (x // 2) % self.width_pairs
        pattern_y = y % self.height_pixels
        return self.colors[pattern_y * self.width_pairs + logical_x]


@dataclass(frozen=True)
class C64ScreenFidelity:
    """Neutral source-to-preview measurements for one candidate."""

    pixel_count: int
    cie76_total: float
    cie76_mean: float
    source_chroma_mean: float
    preview_chroma_mean: float
    mean_chroma_delta: float
    chroma_mae: float


@dataclass(frozen=True)
class C64RoleFidelity:
    """Neutral CIE76 error restricted to one declared source role."""

    role: int
    pixel_count: int
    cie76_total: float
    cie76_mean: float


@dataclass(frozen=True)
class C64RoleScreenCandidate:
    """A packed role-aware screen plus its mapped target and measurements."""

    screen: C64MulticolorScreen
    mapped_rgb: bytes
    fidelity: C64ScreenFidelity
    mapped_fidelity: C64ScreenFidelity
    roles: tuple[C64RoleFidelity, ...]
    split_role_pairs: int
    forced_local_cells: tuple[tuple[int, int], ...]

    def render_mapped_target(self) -> Image.Image:
        """Reconstruct the deterministic target image used for optimization."""
        return Image.frombytes(
            "RGB",
            (self.screen.width_cells * 8, self.screen.height_cells * 8),
            self.mapped_rgb,
        )


def _validate_palette(palette: Sequence[RGB]) -> tuple[RGB, ...]:
    result = tuple(tuple(int(channel) for channel in color) for color in palette)
    if len(result) != 16:
        raise ValueError("C64 palette must contain exactly 16 colors")
    if any(
        len(color) != 3 or any(channel < 0 or channel > 255 for channel in color)
        for color in result
    ):
        raise ValueError("C64 palette colors must be RGB triples in the range 0-255")
    return result


def _role_pixels(role_map: Image.Image) -> tuple[int, ...]:
    if role_map.mode not in ("L", "P"):
        raise ValueError("role map must be an 8-bit L or P image")
    return tuple(int(value) for value in role_map.getdata())


def count_split_role_pairs(role_map: Image.Image) -> int:
    """Count horizontal VIC-II logical pixels containing two source roles."""
    roles = _role_pixels(role_map)
    if role_map.width % 2:
        raise ValueError("role-map width must be even for multicolor pair analysis")
    return sum(
        roles[row + x] != roles[row + x + 1]
        for y in range(role_map.height)
        for row in (y * role_map.width,)
        for x in range(0, role_map.width, 2)
    )


def render_c64_role_target(
    role_map: Image.Image,
    role_patterns: Mapping[int, C64RolePattern],
    *,
    palette: Sequence[RGB] = C64_PALETTE,
) -> Image.Image:
    """Render declared roles as pair-aligned C64 colors.

    Every role observed in the full-resolution map must have an explicit
    pattern.  Extra declarations are accepted so one stable configuration may
    cover several screens whose observed role subsets differ.  This renders a
    desired target; use :func:`optimize_c64_role_screen` to require or
    explicitly admit source-role boundaries inside a doubled pixel.
    """
    if role_map.width == 0 or role_map.height == 0:
        raise ValueError("role map cannot be empty")
    target_palette = _validate_palette(palette)
    roles = _role_pixels(role_map)
    observed = set(roles)
    missing = sorted(observed - set(role_patterns))
    if missing:
        raise ValueError(f"role map contains undeclared roles: {missing}")

    target = Image.new("RGB", role_map.size)
    output = target.load()
    for y in range(role_map.height):
        row = y * role_map.width
        for x in range(role_map.width):
            pattern = role_patterns[roles[row + x]]
            output[x, y] = target_palette[pattern.color_at(x, y)]
    return target


def measure_c64_screen_fidelity(
    source: Image.Image,
    preview: Image.Image,
) -> C64ScreenFidelity:
    """Measure neutral CIE76 and chroma similarity at physical-pixel scope."""
    if source.size != preview.size:
        raise ValueError("source and preview dimensions must match")
    if source.width == 0 or source.height == 0:
        raise ValueError("fidelity images cannot be empty")

    source_rgb = source.convert("RGB")
    preview_rgb = preview.convert("RGB")
    pairs = Counter(zip(source_rgb.getdata(), preview_rgb.getdata()))
    lab_cache: dict[RGB, tuple[float, float, float]] = {}

    def lab(color: RGB) -> tuple[float, float, float]:
        converted = lab_cache.get(color)
        if converted is None:
            converted = rgb_to_lab(*color)
            lab_cache[color] = converted
        return converted

    total = 0.0
    source_chroma_total = 0.0
    preview_chroma_total = 0.0
    chroma_absolute_error = 0.0
    for (source_color, preview_color), count in pairs.items():
        total += count * color_distance_lab(source_color, preview_color)
        source_lab = lab(source_color)
        preview_lab = lab(preview_color)
        source_pixel_chroma = math.hypot(source_lab[1], source_lab[2])
        preview_pixel_chroma = math.hypot(preview_lab[1], preview_lab[2])
        source_chroma_total += count * source_pixel_chroma
        preview_chroma_total += count * preview_pixel_chroma
        chroma_absolute_error += count * abs(source_pixel_chroma - preview_pixel_chroma)

    pixel_count = source.width * source.height
    source_chroma = source_chroma_total / pixel_count
    preview_chroma = preview_chroma_total / pixel_count
    return C64ScreenFidelity(
        pixel_count=pixel_count,
        cie76_total=total,
        cie76_mean=total / pixel_count,
        source_chroma_mean=source_chroma,
        preview_chroma_mean=preview_chroma,
        mean_chroma_delta=preview_chroma - source_chroma,
        chroma_mae=chroma_absolute_error / pixel_count,
    )


def _measure_roles(
    source: Image.Image,
    preview: Image.Image,
    role_map: Image.Image,
) -> tuple[C64RoleFidelity, ...]:
    source_pixels = tuple(source.convert("RGB").getdata())
    preview_pixels = tuple(preview.convert("RGB").getdata())
    role_pixels = _role_pixels(role_map)
    totals: Counter[int] = Counter()
    errors: Counter[int] = Counter()
    pair_errors: dict[tuple[RGB, RGB], float] = {}
    for role, source_color, preview_color in zip(
        role_pixels, source_pixels, preview_pixels
    ):
        pair = (source_color, preview_color)
        error = pair_errors.get(pair)
        if error is None:
            error = color_distance_lab(*pair)
            pair_errors[pair] = error
        totals[role] += 1
        errors[role] += error
    return tuple(
        C64RoleFidelity(
            role=role,
            pixel_count=totals[role],
            cie76_total=float(errors[role]),
            cie76_mean=float(errors[role]) / totals[role],
        )
        for role in sorted(totals)
    )


def _force_role_local_colors(
    mapped: Image.Image,
    role_map: Image.Image,
    result: C64MulticolorScreen,
    priorities: Sequence[tuple[int, int]],
    *,
    palette: Sequence[RGB],
    max_characters: int,
) -> tuple[C64MulticolorScreen, tuple[tuple[int, int], ...]]:
    """Repack cells so a present high-priority role owns the local color."""
    if not priorities:
        return result, ()
    seen_roles: set[int] = set()
    for role, color in priorities:
        if role < 0 or role > 255:
            raise ValueError("local-priority role identifiers must be in the range 0-255")
        if role in seen_roles:
            raise ValueError(f"duplicate local-priority role: {role}")
        if color < 0 or color > 7:
            raise ValueError("forced local C64 colors must be in the range 0-7")
        seen_roles.add(role)

    target_palette = _validate_palette(palette)
    mapped_pixels = mapped.load()
    roles = _role_pixels(role_map)
    width_cells = result.width_cells
    height_cells = result.height_cells
    charset = bytearray()
    screen = bytearray()
    color_ram = bytearray()
    character_indices: dict[bytes, int] = {}
    forced_counts: Counter[int] = Counter()
    distance_cache: dict[tuple[RGB, int], float] = {}
    final_error = 0.0

    def distance(source_color: RGB, target_index: int) -> float:
        key = (source_color, target_index)
        value = distance_cache.get(key)
        if value is None:
            value = color_distance_lab(source_color, target_palette[target_index])
            distance_cache[key] = value
        return value

    for cell_y in range(height_cells):
        for cell_x in range(width_cells):
            offset = cell_y * width_cells + cell_x
            observed = {
                roles[(cell_y * 8 + y) * role_map.width + cell_x * 8 + x]
                for y in range(8)
                for x in range(8)
            }
            local = result.color_ram[offset] & 0x07
            for role, forced_color in priorities:
                if role in observed:
                    local = forced_color
                    forced_counts[role] += 1
                    break

            choices = (*result.global_colors, local)
            codes: list[int] = []
            for y in range(8):
                source_y = cell_y * 8 + y
                for logical_x in range(4):
                    source_x = cell_x * 8 + logical_x * 2
                    left = tuple(mapped_pixels[source_x, source_y])
                    right = tuple(mapped_pixels[source_x + 1, source_y])
                    code, pair_error = min(
                        (
                            (
                                code,
                                distance(left, target_index) + distance(right, target_index),
                            )
                            for code, target_index in enumerate(choices)
                        ),
                        key=lambda item: (item[1], item[0]),
                    )
                    codes.append(code)
                    final_error += pair_error
            packed = encode_multicolor_character(codes)
            character = character_indices.get(packed)
            if character is None:
                character = len(character_indices)
                if character >= max_characters:
                    raise ValueError(
                        f"role-forced screen requires more than {max_characters} unique characters"
                    )
                character_indices[packed] = character
                charset.extend(packed)
            screen.append(character)
            color_ram.append(0x08 | local)

    return (
        C64MulticolorScreen(
            width_cells=width_cells,
            height_cells=height_cells,
            background=result.background,
            shared_colors=result.shared_colors,
            charset=bytes(charset),
            screen=bytes(screen),
            color_ram=bytes(color_ram),
            error=final_error,
        ),
        tuple((role, forced_counts[role]) for role, _ in priorities),
    )


def optimize_c64_role_screen(
    image: Image.Image,
    role_map: Image.Image,
    role_patterns: Mapping[int, C64RolePattern],
    *,
    palette: Sequence[RGB] = C64_PALETTE,
    background_candidates: Iterable[int] = range(16),
    shared_candidates: Iterable[int] = range(16),
    local_candidates: Iterable[int] = range(8),
    max_characters: int = C64_MAX_CHARACTERS,
    allow_split_role_pairs: bool = False,
    local_role_priorities: Sequence[tuple[int, int]] = (),
) -> C64RoleScreenCandidate:
    """Optimize an explicit role-mapped candidate through the base backend.

    By default a desired target is rejected when the two physical pixels that
    become one VIC-II multicolor pixel have different source roles.  Callers
    may opt into deterministic base-optimizer resolution, but the returned
    split count must then remain visible in bakeoff reports.
    """
    if image.size != role_map.size:
        raise ValueError("source image and role map dimensions must match")
    split_role_pairs = count_split_role_pairs(role_map)
    if split_role_pairs and not allow_split_role_pairs:
        raise ValueError(
            f"role map contains {split_role_pairs} split multicolor pixel pair(s); "
            "set allow_split_role_pairs=True to resolve them through the base optimizer"
        )
    mapped = render_c64_role_target(
        role_map,
        role_patterns,
        palette=palette,
    )
    result = optimize_c64_multicolor_screen(
        mapped,
        palette=palette,
        background_candidates=background_candidates,
        shared_candidates=shared_candidates,
        local_candidates=local_candidates,
        max_characters=max_characters,
    )
    result, forced_local_cells = _force_role_local_colors(
        mapped,
        role_map,
        result,
        local_role_priorities,
        palette=palette,
        max_characters=max_characters,
    )
    preview = result.render_preview(palette=palette)
    return C64RoleScreenCandidate(
        screen=result,
        mapped_rgb=mapped.tobytes(),
        fidelity=measure_c64_screen_fidelity(image, preview),
        mapped_fidelity=measure_c64_screen_fidelity(mapped, preview),
        roles=_measure_roles(image, preview, role_map),
        split_role_pairs=split_role_pairs,
        forced_local_cells=forced_local_cells,
    )


__all__ = [
    "C64RoleFidelity",
    "C64RolePattern",
    "C64RoleScreenCandidate",
    "C64ScreenFidelity",
    "count_split_role_pairs",
    "measure_c64_screen_fidelity",
    "optimize_c64_role_screen",
    "render_c64_role_target",
]
