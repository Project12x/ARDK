"""Role-aware C64 multicolor-screen bakeoff coverage."""

from pathlib import Path
import sys

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from pipeline.c64_screen_bakeoff import (
    C64RolePattern,
    count_split_role_pairs,
    measure_c64_screen_fidelity,
    optimize_c64_role_screen,
    render_c64_role_target,
)
from pipeline.palette_converter import C64_PALETTE_COLODORE


def test_role_pattern_rejects_invalid_geometry_and_colors():
    with pytest.raises(ValueError, match="dimensions must be positive"):
        C64RolePattern(0, 1, (0,))
    with pytest.raises(ValueError, match="count must match"):
        C64RolePattern(2, 2, (0, 1, 2))
    with pytest.raises(ValueError, match="range 0-15"):
        C64RolePattern.solid(16)


def test_role_target_dither_is_aligned_to_multicolor_pixel_pairs():
    role_map = Image.new("L", (8, 4), color=3)
    pattern = C64RolePattern.ordered_2x2(8, 1, 1, 1)

    target = render_c64_role_target(role_map, {3: pattern})
    pixels = target.load()
    orange = C64_PALETTE_COLODORE[8]
    white = C64_PALETTE_COLODORE[1]

    assert [pixels[x, 0] for x in range(8)] == [
        orange, orange, white, white, orange, orange, white, white
    ]
    assert [pixels[x, 1] for x in range(8)] == [white] * 8
    assert [pixels[x, 2] for x in range(8)] == [
        orange, orange, white, white, orange, orange, white, white
    ]


def test_role_target_requires_indexed_map_and_every_observed_role():
    with pytest.raises(ValueError, match="8-bit L or P"):
        render_c64_role_target(Image.new("RGB", (8, 8)), {0: C64RolePattern.solid(0)})

    role_map = Image.new("L", (8, 8), color=2)
    with pytest.raises(ValueError, match=r"undeclared roles: \[2\]"):
        render_c64_role_target(role_map, {0: C64RolePattern.solid(0)})


def test_role_optimizer_requires_explicit_split_pair_resolution():
    role_map = Image.new("L", (8, 8), color=0)
    role_map.putpixel((1, 0), 1)
    patterns = {0: C64RolePattern.solid(0), 1: C64RolePattern.solid(5)}
    source = render_c64_role_target(role_map, patterns)

    assert count_split_role_pairs(role_map) == 1
    with pytest.raises(ValueError, match="1 split multicolor pixel pair"):
        optimize_c64_role_screen(source, role_map, patterns)

    candidate = optimize_c64_role_screen(
        source,
        role_map,
        patterns,
        background_candidates=(0,),
        shared_candidates=(1, 5),
        local_candidates=(0,),
        allow_split_role_pairs=True,
    )
    assert candidate.split_role_pairs == 1
    assert candidate.mapped_fidelity.cie76_total > 0.0


def test_role_optimizer_preserves_an_exact_legal_four_role_target():
    role_map = Image.new("L", (8, 8), color=0)
    roles = role_map.load()
    for y in range(8):
        for x in range(8):
            if y >= 4:
                roles[x, y] = 2 if x < 4 else 3
            elif x >= 4:
                roles[x, y] = 1
    patterns = {
        0: C64RolePattern.solid(0),
        1: C64RolePattern.solid(5),
        2: C64RolePattern.solid(8),
        3: C64RolePattern.solid(6),
    }
    source = render_c64_role_target(role_map, patterns)

    first = optimize_c64_role_screen(
        source,
        role_map,
        patterns,
        background_candidates=(0,),
        shared_candidates=(5, 8),
        local_candidates=(6,),
    )
    second = optimize_c64_role_screen(
        source,
        role_map,
        patterns,
        background_candidates=(0,),
        shared_candidates=(5, 8),
        local_candidates=(6,),
    )

    assert first == second
    assert first.screen.global_colors == (0, 5, 8)
    assert first.screen.color_ram == bytes((0x0E,))
    assert first.screen.render_preview().tobytes() == source.tobytes()
    assert first.render_mapped_target().tobytes() == source.tobytes()
    assert first.fidelity.cie76_total == 0.0
    assert first.mapped_fidelity.cie76_total == 0.0
    assert first.split_role_pairs == 0
    assert [role.pixel_count for role in first.roles] == [16, 16, 16, 16]
    assert all(role.cie76_total == 0.0 for role in first.roles)


def test_role_optimizer_rejects_mismatched_source_and_role_map():
    with pytest.raises(ValueError, match="dimensions must match"):
        optimize_c64_role_screen(
            Image.new("RGB", (8, 8)),
            Image.new("L", (16, 8)),
            {0: C64RolePattern.solid(0)},
        )


def test_fidelity_is_zero_for_identical_images_and_rejects_mismatch():
    image = Image.new("RGB", (8, 8), color=(10, 20, 30))
    result = measure_c64_screen_fidelity(image, image.copy())
    assert result.pixel_count == 64
    assert result.cie76_total == 0.0
    assert result.cie76_mean == 0.0
    assert result.mean_chroma_delta == 0.0
    assert result.chroma_mae == 0.0

    with pytest.raises(ValueError, match="dimensions must match"):
        measure_c64_screen_fidelity(image, Image.new("RGB", (16, 8)))


def test_role_target_and_preview_honor_a_custom_c64_palette():
    palette = list(C64_PALETTE_COLODORE)
    palette[8] = (17, 34, 51)
    role_map = Image.new("L", (8, 8), color=1)
    pattern = {1: C64RolePattern.solid(8)}
    source = render_c64_role_target(role_map, pattern, palette=palette)

    candidate = optimize_c64_role_screen(
        source,
        role_map,
        pattern,
        palette=palette,
        background_candidates=(0,),
        shared_candidates=(5, 8),
        local_candidates=(0,),
    )

    assert candidate.render_mapped_target().getpixel((0, 0)) == (17, 34, 51)
    assert candidate.screen.render_preview(palette=palette).getpixel((0, 0)) == (17, 34, 51)
    assert candidate.mapped_fidelity.cie76_total == 0.0
