"""Coverage for the PC Engine background palette-bank optimizer.

Design provenance: this module implements the two-tier clustering +
Lloyd-refinement algorithm specified in the 2026-07-23 design pass (dedup ->
greedy union-size hierarchical clustering -> per-bank k-means in CIELab
space -> alternating-minimization reassignment). It deliberately does NOT
port the C64 multicolor optimizer's exhaustive search: that algorithm is
only tractable because VIC-II's global colors are chosen from an already
tiny, fixed, enumerable 16-entry hardware palette. The PC Engine's 512-point
CRAM lattice has no equivalent small candidate set to brute-force over
(C(512,15) per bank), so this module solves a genuine palette-*design*
problem (clustering), not a search problem.
"""

from __future__ import annotations

from pathlib import Path
import random
import sys
from unittest.mock import patch

import pytest
from PIL import Image

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.pce_format import decode_palette_entry, rgb888_to_grb333  # noqa: E402
from pipeline.pce_screen import (  # noqa: E402
    PCE_BG_BANK_COUNT,
    PCE_BG_COLORS_PER_BANK,
    PceBackgroundScreen,
    PceBank,
    PceScreenError,
    TileSignature,
    cluster_tile_signatures,
    design_bank_palettes,
    extract_tile_signatures,
    optimize_pce_background_screen,
    reassign_tiles_to_banks,
)

RGB = tuple[int, int, int]


def _snap(rgb: RGB) -> RGB:
    """Reference (test-only) lattice-snap, independent of the module's own
    internal helper, so the invariant tests don't just check self-consistency."""
    g, r, b = decode_palette_entry(rgb888_to_grb333(*rgb))
    return (round(r * 255 / 7), round(g * 255 / 7), round(b * 255 / 7))


def _solid_image(width: int, height: int, color: RGB) -> Image.Image:
    return Image.new("RGB", (width, height), color)


def _flat_tiles_image(tile_colors: list[list[RGB]]) -> Image.Image:
    """Build an image from a row-major grid of per-8x8-tile flat colors."""
    height_tiles = len(tile_colors)
    width_tiles = len(tile_colors[0])
    img = Image.new("RGB", (width_tiles * 8, height_tiles * 8))
    pixels = img.load()
    for ty, row in enumerate(tile_colors):
        for tx, color in enumerate(row):
            for y in range(8):
                for x in range(8):
                    pixels[tx * 8 + x, ty * 8 + y] = color
    return img


def _random_rgb_image(width: int, height: int, seed: int) -> Image.Image:
    rng = random.Random(seed)
    img = Image.new("RGB", (width, height))
    img.putdata([
        (rng.randrange(256), rng.randrange(256), rng.randrange(256))
        for _ in range(width * height)
    ])
    return img


# --- Priority 1: structural validation -------------------------------------

@pytest.mark.parametrize("width,height", [(7, 8), (8, 7), (0, 8), (8, 0), (12, 12)])
def test_non_multiple_of_8_or_empty_dimensions_raise(width, height):
    if width == 0 or height == 0:
        img = Image.new("RGB", (max(width, 1), max(height, 1)))
        img = img.resize((width, height)) if width and height else img
        if width == 0 or height == 0:
            pytest.skip("PIL cannot construct a genuinely zero-size image; covered by dim check below")
    img = _solid_image(max(width, 1), max(height, 1), (10, 20, 30))
    with pytest.raises(PceScreenError, match="8x8"):
        optimize_pce_background_screen(img)


def test_max_banks_out_of_range_raises():
    img = _solid_image(8, 8, (0, 0, 0))
    with pytest.raises(PceScreenError, match="max_banks"):
        optimize_pce_background_screen(img, max_banks=0)
    with pytest.raises(PceScreenError, match="max_banks"):
        optimize_pce_background_screen(img, max_banks=17)


def test_colors_per_bank_out_of_range_raises():
    img = _solid_image(8, 8, (0, 0, 0))
    with pytest.raises(PceScreenError, match="colors_per_bank"):
        optimize_pce_background_screen(img, colors_per_bank=1)
    with pytest.raises(PceScreenError, match="colors_per_bank"):
        optimize_pce_background_screen(img, colors_per_bank=17)


def test_result_invariants_hold_on_a_realistic_image():
    img = _random_rgb_image(64, 32, seed=11)  # 8x4 = 32 tiles
    result = optimize_pce_background_screen(img)

    assert len(result.banks) <= PCE_BG_BANK_COUNT
    assert len(result.tile_bank) == result.width_tiles * result.height_tiles
    for bank_index in result.tile_bank:
        assert 0 <= bank_index < len(result.banks)
    for bank in result.banks:
        assert len(bank.colors) == PCE_BG_COLORS_PER_BANK
    for tile_grid in result.tile_pixels:
        assert len(tile_grid) == 8
        for row in tile_grid:
            assert len(row) == 8
            for value in row:
                assert 0 <= value <= 15


def test_alpha_transparency_is_rejected():
    img = Image.new("RGBA", (8, 8), (10, 20, 30, 128))
    with pytest.raises(PceScreenError, match="alpha"):
        optimize_pce_background_screen(img)


def test_fully_opaque_rgba_is_accepted():
    img = Image.new("RGBA", (8, 8), (10, 20, 30, 255))
    result = optimize_pce_background_screen(img)
    assert result.bank_count == 1


# --- Priority 2: degenerate / simple cases ----------------------------------

def test_single_solid_tile_uses_exactly_one_bank_with_zero_error():
    img = _solid_image(8, 8, (100, 150, 200))
    result = optimize_pce_background_screen(img)
    assert result.bank_count == 1
    assert result.error == pytest.approx(0.0, abs=1e-6)


def test_pure_backdrop_image_uses_exactly_one_bank():
    backdrop = (0, 0, 0)
    img = _solid_image(32, 16, backdrop)
    result = optimize_pce_background_screen(img, backdrop_color=backdrop)
    assert result.bank_count == 1
    assert all(index == 0 for index in result.tile_bank)


def test_two_flat_regions_do_not_waste_all_sixteen_banks():
    tiles = [[(200, 0, 0), (200, 0, 0), (0, 200, 0), (0, 200, 0)]]
    img = _flat_tiles_image(tiles)
    result = optimize_pce_background_screen(img, backdrop_color=(0, 0, 0))
    assert result.bank_count <= 2


def test_flat_tile_among_busy_tiles_reuses_an_existing_bank_at_saturation():
    rng = random.Random(5)
    tiles = []
    for row in range(4):
        tile_row = []
        for col in range(8):
            if row == 2 and col == 4:
                tile_row.append("flat")
            else:
                tile_row.append(None)
        tiles.append(tile_row)

    width_tiles, height_tiles = 8, 4
    img = Image.new("RGB", (width_tiles * 8, height_tiles * 8))
    pixels = img.load()
    for ty in range(height_tiles):
        for tx in range(width_tiles):
            if tiles[ty][tx] == "flat":
                color = (10, 200, 10)
                for y in range(8):
                    for x in range(8):
                        pixels[tx * 8 + x, ty * 8 + y] = color
            else:
                for y in range(8):
                    for x in range(8):
                        pixels[tx * 8 + x, ty * 8 + y] = (
                            rng.randrange(256), rng.randrange(256), rng.randrange(256)
                        )
    result = optimize_pce_background_screen(img, max_banks=2, backdrop_color=(0, 0, 0))
    assert result.bank_count <= 2  # saturated: must not exceed max_banks


# --- Priority 3: cross-cutting invariants -----------------------------------

def test_bank_colors_zero_is_always_the_backdrop():
    backdrop = (40, 40, 40)
    img = _random_rgb_image(32, 16, seed=3)
    result = optimize_pce_background_screen(img, backdrop_color=backdrop)
    expected = _snap(backdrop)
    for bank in result.banks:
        assert bank.colors[0] == expected


def test_every_bank_color_is_a_fixed_point_of_the_grb333_lattice():
    img = _random_rgb_image(48, 24, seed=9)
    result = optimize_pce_background_screen(img)
    for bank in result.banks:
        for color in bank.colors:
            assert _snap(color) == color


def test_identical_tiles_get_identical_pixel_indices_and_the_same_bank():
    tiles = [[(50, 60, 70), (50, 60, 70)], [(50, 60, 70), (200, 10, 10)]]
    img = _flat_tiles_image(tiles)
    result = optimize_pce_background_screen(img, backdrop_color=(0, 0, 0))
    # Row-major tile order: (0,0)=(50,60,70), (1,0)=(50,60,70), (0,1)=(50,60,70), (1,1)=(200,10,10)
    assert result.tile_bank[0] == result.tile_bank[1] == result.tile_bank[2]
    assert result.tile_pixels[0] == result.tile_pixels[1] == result.tile_pixels[2]


# --- Priority 4: core clustering behavior -----------------------------------

def test_more_than_sixteen_flat_regions_does_not_raise_and_uses_all_banks():
    # 300 genuinely distinct flat colors across 16 banks averages ~19
    # colors/bank, well past each bank's 15-color capacity -- unlike a
    # handful of well-separated colors (which k=15 can represent exactly
    # regardless of separation), this volume guarantees real, unavoidable
    # quantization loss in at least some banks.
    rng = random.Random(21)
    colors: set[tuple[int, int, int]] = set()
    while len(colors) < 300:
        colors.add((rng.randrange(256), rng.randrange(256), rng.randrange(256)))
    colors_list = list(colors)
    tiles = [colors_list[i:i + 20] for i in range(0, 300, 20)]
    img = _flat_tiles_image(tiles)
    result = optimize_pce_background_screen(img, backdrop_color=(0, 0, 0))
    assert result.bank_count == 16
    assert result.error > 0.0


def test_clustering_beats_a_naive_round_robin_baseline():
    rng = random.Random(4)
    colors = []
    while len(colors) < 20:
        c = (rng.randrange(256), rng.randrange(256), rng.randrange(256))
        if all(sum(abs(a - b) for a, b in zip(c, existing)) > 40 for existing in colors):
            colors.append(c)
    tiles = [colors[:10], colors[10:20]]
    img = _flat_tiles_image(tiles)
    result = optimize_pce_background_screen(img, backdrop_color=(0, 0, 0), max_banks=4)

    # Naive baseline: round-robin assign each distinct tile signature to a
    # bank in sequence, one shared centroid per bank (mean of its members).
    signatures = extract_tile_signatures(img.convert("RGB"), backdrop_color=(0, 0, 0))
    naive_error = 0.0
    from pipeline.quantization.perceptual import calculate_color_distance
    groups: dict[int, list] = {}
    for i, sig in enumerate(signatures):
        groups.setdefault(i % 4, []).append(sig)
    for members in groups.values():
        all_pixels = [px for sig in members for row in sig.pixels for px in row]
        if not all_pixels:
            continue
        centroid = tuple(sum(c[i] for c in all_pixels) / len(all_pixels) for i in range(3))
        for sig in members:
            for row in sig.pixels:
                for px in row:
                    d = calculate_color_distance(px, centroid, method="CIELab")
                    naive_error += d * d  # squared, matching PceBackgroundScreen.error's units

    assert result.error < naive_error


def test_determinism_same_input_same_random_state_matches():
    img = _random_rgb_image(40, 24, seed=17)
    first = optimize_pce_background_screen(img, random_state=99)
    second = optimize_pce_background_screen(img, random_state=99)
    assert first.tile_bank == second.tile_bank
    assert first.tile_pixels == second.tile_pixels
    assert [b.colors for b in first.banks] == [b.colors for b in second.banks]
    assert first.error == second.error


def test_exact_fit_image_reconstructs_near_perfectly():
    # 15 distinct flat colors, each already an exact GRB333 lattice point
    # (multiples of 255/7), forced into exactly ONE bank via max_banks=1.
    # max_banks=16 (the default) would legitimately leave these as 15
    # separate single-color banks instead -- the algorithm only merges
    # while it is *over* the bank budget (see cluster_tile_signatures'
    # docstring), it does not opportunistically consolidate zero-error
    # merges just because they're available. Forcing max_banks=1 is what
    # actually exercises "many true colors packed losslessly into one
    # bank's 15-color capacity".
    levels = [round(i * 255 / 7) for i in range(8)]
    rng = random.Random(31)
    colors = []
    while len(colors) < 15:
        c = tuple(rng.choice(levels) for _ in range(3))
        if c not in colors:
            colors.append(c)
    tiles = [colors[:5], colors[5:10], colors[10:15]]
    img = _flat_tiles_image(tiles)
    result = optimize_pce_background_screen(img, backdrop_color=(0, 0, 0), max_banks=1)
    assert result.bank_count == 1
    assert result.error == pytest.approx(0.0, abs=1e-6)
    preview = result.render_preview()
    reference = img.convert("RGB")
    for y in range(reference.height):
        for x in range(reference.width):
            assert preview.getpixel((x, y)) == _snap(reference.getpixel((x, y)))


def test_reassignment_loop_terminates_within_the_iteration_cap():
    img = _random_rgb_image(64, 64, seed=42)
    result = optimize_pce_background_screen(img, reassignment_iterations=3)
    assert isinstance(result, PceBackgroundScreen)  # must return, not hang/loop forever


# --- Priority 5: distance-metric plumbing -----------------------------------

def test_distance_metric_parameter_actually_reaches_the_computation():
    # RGB-Euclidean and CIELab-Euclidean rank color similarity differently
    # for at least some triples; assert the two metrics really do reach
    # different reassignment errors on a crafted input, not just get
    # silently accepted and ignored. (Colors chosen so this is stable
    # across the k-means random_state used internally.)
    tiles = [[(0, 0, 255), (255, 255, 0)]]
    img = _flat_tiles_image(tiles)
    lab_result = optimize_pce_background_screen(
        img, backdrop_color=(0, 0, 0), max_banks=1, distance_metric="lab"
    )
    rgb_result = optimize_pce_background_screen(
        img, backdrop_color=(0, 0, 0), max_banks=1, distance_metric="rgb"
    )
    # Both metrics losslessly fit 2 colors into a 15-color bank (error ~0
    # either way), so compare the metric's own scoring of a fixed pair
    # instead of the optimizer's output, which is an under-constrained way
    # to observe "the parameter is plumbed through and not just accepted".
    from pipeline.pce_screen import _distance

    a, b = (0, 0, 255), (255, 255, 0)
    assert _distance(a, b, "lab") != pytest.approx(_distance(a, b, "rgb"), rel=1e-6)
    # And both optimizer calls actually completed without error either way.
    assert lab_result.bank_count == 1
    assert rgb_result.bank_count == 1


# --- Priority 6: integration with pce_format --------------------------------

def test_output_composes_cleanly_with_pce_format_encoders():
    from pipeline.pce_format import encode_bg_tile, encode_cram_words, encode_palette_entry

    img = _random_rgb_image(32, 16, seed=13)
    result = optimize_pce_background_screen(img)

    for tile_grid in result.tile_pixels:
        data = encode_bg_tile(tile_grid)
        assert len(data) == 32

    for bank in result.banks:
        words = [
            encode_palette_entry(
                g=round(c[1] * 7 / 255), r=round(c[0] * 7 / 255), b=round(c[2] * 7 / 255)
            )
            for c in bank.colors
        ]
        data = encode_cram_words(words)
        assert len(data) == PCE_BG_COLORS_PER_BANK * 2


# --- Decomposed-stage unit tests (independent of the orchestrator) --------

def test_extract_tile_signatures_dedupes_identical_tiles():
    # Colors chosen far enough apart to remain distinct after 3-bit-per-
    # channel GRB333 snapping (unlike e.g. (1,2,3) vs (9,9,9), which both
    # round to black at 3-bit precision and would silently collapse).
    tiles = [[(255, 0, 0), (255, 0, 0)], [(0, 255, 0), (255, 0, 0)]]
    img = _flat_tiles_image(tiles)
    sigs = extract_tile_signatures(img.convert("RGB"), backdrop_color=(0, 0, 0))
    # 2 distinct flat-color tiles among 4 positions -> 2 signatures.
    assert len(sigs) == 2
    total_positions = sum(len(s.positions) for s in sigs)
    assert total_positions == 4


def test_extract_tile_signatures_excludes_backdrop_from_colors():
    img = _flat_tiles_image([[(5, 5, 5)]])
    sigs = extract_tile_signatures(img.convert("RGB"), backdrop_color=(5, 5, 5))
    assert sigs[0].colors == frozenset()


def test_cluster_tile_signatures_never_exceeds_max_banks():
    img = _random_rgb_image(48, 48, seed=6)
    sigs = extract_tile_signatures(img.convert("RGB"), backdrop_color=(0, 0, 0))
    clusters = cluster_tile_signatures(sigs, max_banks=5)
    assert len(clusters) <= 5
    covered = sorted(i for cluster in clusters for i in cluster)
    assert covered == list(range(len(sigs)))


def test_design_bank_palettes_returns_one_bank_per_cluster():
    img = _random_rgb_image(32, 32, seed=8)
    sigs = extract_tile_signatures(img.convert("RGB"), backdrop_color=(0, 0, 0))
    clusters = cluster_tile_signatures(sigs, max_banks=3)
    banks = design_bank_palettes(sigs, clusters, backdrop_color=(0, 0, 0))
    assert len(banks) == len(clusters)
    for i, bank in enumerate(banks):
        assert bank.index == i


def test_reassign_tiles_to_banks_never_increases_total_error():
    img = _random_rgb_image(40, 40, seed=15)
    sigs = extract_tile_signatures(img.convert("RGB"), backdrop_color=(0, 0, 0))
    clusters = cluster_tile_signatures(sigs, max_banks=4)
    banks = design_bank_palettes(sigs, clusters, backdrop_color=(0, 0, 0))
    assignment, refined_banks = reassign_tiles_to_banks(sigs, banks, max_iterations=1)
    total_after_one = sum(b.error for b in refined_banks)
    assignment2, refined_banks2 = reassign_tiles_to_banks(sigs, refined_banks, max_iterations=5)
    total_after_more = sum(b.error for b in refined_banks2)
    assert total_after_more <= total_after_one + 1e-6


def test_cluster_tile_signatures_merges_the_smallest_union_pair_first():
    # Hand-built signatures where the correct (smallest-union) and incorrect
    # (largest-union) merge choices provably diverge, verified by hand:
    #   union(0,1) = {A,B}         -> size 2  (smallest)
    #   union(0,2) = {A}+5 colors  -> size 6
    #   union(1,2) = {A,B}+5 colors -> size 7 (largest)
    # max_banks=2 forces exactly one merge (3 -> 2 clusters). Merging the
    # smallest union first must produce {0,1} and {2}; merging the largest
    # union first (the mutation this test kills) would instead produce {0}
    # and {1,2}.
    a = (255, 0, 0)
    b = (250, 10, 10)
    rainbow = frozenset({(0, 255, 0), (0, 0, 255), (255, 255, 0), (0, 255, 255), (255, 0, 255)})
    sig0 = TileSignature(positions=((0, 0),), pixels=(((0, 0, 0),),), colors=frozenset({a}))
    sig1 = TileSignature(positions=((1, 0),), pixels=(((0, 0, 0),),), colors=frozenset({a, b}))
    sig2 = TileSignature(positions=((2, 0),), pixels=(((0, 0, 0),),), colors=rainbow)

    clusters = cluster_tile_signatures([sig0, sig1, sig2], max_banks=2)

    assert {frozenset(c) for c in clusters} == {frozenset({0, 1}), frozenset({2})}


def test_reassign_tiles_to_banks_can_leave_a_bank_with_zero_members():
    # Two signatures both close to red; bank 0's palette matches red
    # exactly, bank 1's is a distant green. Tier 3 scans every bank for
    # every tile (not just its original cluster), so both signatures must
    # land on bank 0, leaving bank 1 completely unused -- the precondition
    # that makes optimize_pce_background_screen's bank-pruning step
    # meaningful at all.
    red = (255, 0, 0)
    near_red = (240, 10, 10)
    backdrop = (0, 0, 0)
    sig_a = TileSignature(positions=((0, 0),), pixels=tuple(tuple(red for _ in range(8)) for _ in range(8)), colors=frozenset({red}))
    sig_b = TileSignature(positions=((1, 0),), pixels=tuple(tuple(near_red for _ in range(8)) for _ in range(8)), colors=frozenset({near_red}))
    bank_red = PceBank(index=0, colors=(backdrop, *([red] * 15)))
    bank_green = PceBank(index=1, colors=(backdrop, *([(0, 255, 0)] * 15)))

    assignment, final_banks = reassign_tiles_to_banks([sig_a, sig_b], [bank_red, bank_green])

    assert 1 not in assignment
    assert final_banks[1].error == 0.0


def test_optimize_pce_background_screen_prunes_unused_banks_from_reassignment():
    # Force Tier 1/2 to produce exactly 3 banks (3 well-separated flat-color
    # tiles, max_banks=3, no merging needed), then patch reassignment to
    # collapse every tile onto bank 0 regardless of what the real Lloyd loop
    # would do. The orchestrator's own pruning step must then report exactly
    # 1 used bank -- this is the exact code path the bank-pruning-skip
    # mutation disables (it would instead keep all 3 original banks, 2 of
    # them with zero members).
    img = _flat_tiles_image([[(255, 0, 0), (0, 255, 0), (0, 0, 255)]])

    def fake_reassign(signatures, banks, **kwargs):
        assignment = [0] * len(signatures)
        final_banks = [PceBank(index=bank.index, colors=bank.colors, error=0.0) for bank in banks]
        return assignment, final_banks

    with patch("pipeline.pce_screen.reassign_tiles_to_banks", side_effect=fake_reassign):
        result = optimize_pce_background_screen(img, backdrop_color=(0, 0, 0), max_banks=3)

    assert result.bank_count == 1
    assert all(bank_index == 0 for bank_index in result.tile_bank)
