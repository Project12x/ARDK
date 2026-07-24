"""PC Engine background palette-bank assignment optimizer.

Solves a genuine palette-*design* problem, deliberately different in kind
from ``c64_screen.py``'s optimizer. The C64 multicolor solver exhaustively
searches VIC-II's global colors because they are chosen from an already
tiny, fixed, enumerable 16-entry hardware palette (see that module). The PC
Engine's CRAM is a 512-point 9-bit lattice with no equivalent small
candidate set — a bank's 15 usable colors must be *designed* (clustered)
from arbitrary source art, not selected from a short list. There is no
finite small candidate set to brute-force over here.

Algorithm (two-tier clustering + Lloyd refinement):

1. **Dedup** (:func:`extract_tile_signatures`): collapse the image's 8x8
   tiles by exact pixel content, and snap every pixel to the real 512-point
   GRB333 hardware lattice up front, before any clustering decision is
   made.
2. **Greedy union-size hierarchical clustering** (:func:`cluster_tile_signatures`):
   a fast, purely set-arithmetic proxy that groups tiles sharing an
   identical non-backdrop color set for free, then repeatedly merges the
   two clusters whose combined color-set union is smallest until at most
   ``max_banks`` remain. This never forces more banks than an image's true
   color-set count needs.
3. **Per-cluster k-means palette design** (:func:`design_bank_palettes`):
   for each cluster, k-means (``k = colors_per_bank - 1``) in CIELab space
   over every non-backdrop pixel belonging to its member tiles, reusing the
   same sklearn-in-Lab-space convention as
   ``quantization.perceptual._extract_kmeans``. K-means always yields
   exactly ``colors_per_bank - 1`` centroids regardless of how many true
   colors were fed in, which is the mechanism that absorbs the "more
   colors than banks can represent" case as graceful approximation rather
   than a special-cased overflow path.
4. **Lloyd-style reassignment** (:func:`reassign_tiles_to_banks`): once
   real per-bank palettes exist, alternate an exact per-tile "which of the
   *actual* banks minimizes this tile's error" scan (not restricted to the
   tile's original cluster) with a palette recompute from the new
   membership, until the assignment stabilizes or an iteration cap is hit.
   Each step can only decrease or hold total error, so the loop is
   monotone.

The shared backdrop color occupies index 0 of every bank (the registry's
``background`` access group: ``index_zero_behavior:
"shared_universal_background"`` — distinct from the *sprite* group's
``"transparent"`` policy, which this module does not implement). It is
resolved once, globally, before clustering, and excluded from every
per-bank k-means call.

This module produces pure *decision* data (bank contents, per-tile bank
assignment, per-tile 4-bit index grids) — it deliberately does not call
into :mod:`pipeline.pce_format` for final byte encoding. Callers feed
``PceBackgroundScreen.banks[i].colors`` through
``pce_format.rgb888_to_grb333``/``encode_palette_entry``/
``encode_cram_words`` and ``PceBackgroundScreen.tile_pixels[i]`` through
``pce_format.encode_bg_tile``.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Literal

from PIL import Image

from .pce_format import decode_palette_entry, rgb888_to_grb333
from .quantization.perceptual import calculate_color_distance, rgb_to_lab, lab_to_rgb

RGB = tuple[int, int, int]

PCE_BG_BANK_COUNT = 16          # hardware cap: background access group, bank_indices 0-15
PCE_BG_COLORS_PER_BANK = 16     # including the shared index-0 backdrop entry
PCE_BG_USABLE_COLORS_PER_BANK = 15

_DISTANCE_METHOD = {"lab": "CIELab", "rgb": "RGB"}


class PceScreenError(ValueError):
    """Raised for malformed screen inputs or illegal optimizer parameters.

    Naming mirrors ``pce_format.PceFormatError`` for consistency within the
    ``pce_*`` module family.
    """


def _snap_to_lattice(rgb: RGB) -> RGB:
    """Round an arbitrary 24-bit RGB color to its nearest real CRAM value."""
    g, r, b = decode_palette_entry(rgb888_to_grb333(*rgb))
    return (round(r * 255 / 7), round(g * 255 / 7), round(b * 255 / 7))


def _distance(a: RGB, b: RGB, distance_metric: Literal["lab", "rgb"]) -> float:
    return calculate_color_distance(a, b, method=_DISTANCE_METHOD[distance_metric])


def _nearest_index(pixel: RGB, palette: tuple[RGB, ...], distance_metric: Literal["lab", "rgb"]) -> int:
    best_index = 0
    best_distance = float("inf")
    for index, color in enumerate(palette):
        d = _distance(pixel, color, distance_metric)
        if d < best_distance:
            best_distance = d
            best_index = index
    return best_index


@dataclass(frozen=True)
class TileSignature:
    """A distinct tile's de-duplicated, hardware-lattice-snapped content.

    ``positions`` lists every (tile_x, tile_y) sharing this exact 8x8
    pixel content (post lattice-snap). ``colors`` is the tile's distinct
    non-backdrop color set, used by the clustering tiers; ``pixels`` is the
    full 8x8 grid (with backdrop pixels retained), used for palette design
    and error scoring so per-pixel frequency is respected.
    """

    positions: tuple[tuple[int, int], ...]
    pixels: tuple[tuple[RGB, ...], ...]
    colors: frozenset[RGB]


@dataclass(frozen=True)
class PceBank:
    """One background palette bank. ``colors[0]`` is always the backdrop."""

    index: int
    colors: tuple[RGB, ...]
    error: float = 0.0

    def __post_init__(self) -> None:
        if len(self.colors) != PCE_BG_COLORS_PER_BANK and len(self.colors) not in range(2, 17):
            raise PceScreenError(
                f"PceBank.colors must contain at least 2 and at most 16 colors; "
                f"got {len(self.colors)}"
            )


@dataclass(frozen=True)
class PceBackgroundScreen:
    """Palette-bank assignment result for one PC Engine background screen."""

    width_tiles: int
    height_tiles: int
    backdrop_color: RGB
    banks: tuple[PceBank, ...]
    tile_bank: tuple[int, ...]
    tile_pixels: tuple[tuple[tuple[int, ...], ...], ...]
    error: float

    @property
    def bank_count(self) -> int:
        return len(self.banks)

    def bank_for_tile(self, tile_x: int, tile_y: int) -> PceBank:
        return self.banks[self.tile_bank[tile_y * self.width_tiles + tile_x]]

    def render_preview(self) -> Image.Image:
        """Debug/QA reconstruction. NOT the shipped byte path."""
        image = Image.new("RGB", (self.width_tiles * 8, self.height_tiles * 8))
        pixels = image.load()
        for tile_y in range(self.height_tiles):
            for tile_x in range(self.width_tiles):
                position = tile_y * self.width_tiles + tile_x
                bank = self.banks[self.tile_bank[position]]
                grid = self.tile_pixels[position]
                for y in range(8):
                    for x in range(8):
                        pixels[tile_x * 8 + x, tile_y * 8 + y] = bank.colors[grid[y][x]]
        return image


def extract_tile_signatures(
    image: Image.Image,
    *,
    backdrop_color: RGB,
) -> list[TileSignature]:
    """Tier 0: de-duplicate 8x8 tiles by exact (lattice-snapped) content.

    ``image`` must already be RGB mode and exact multiples of 8x8; this
    function performs no dimension validation of its own (the orchestrator
    validates before calling it) so it stays independently testable on
    small, deliberately-shaped fixtures.
    """
    width, height = image.size
    pixels = image.load()
    snapped_backdrop = _snap_to_lattice(backdrop_color)

    seen: dict[tuple[tuple[RGB, ...], ...], int] = {}
    signatures: list[TileSignature] = []

    for tile_y in range(height // 8):
        for tile_x in range(width // 8):
            grid = tuple(
                tuple(
                    _snap_to_lattice(pixels[tile_x * 8 + x, tile_y * 8 + y])
                    for x in range(8)
                )
                for y in range(8)
            )
            index = seen.get(grid)
            if index is None:
                colors = frozenset(
                    px for row in grid for px in row if px != snapped_backdrop
                )
                index = len(signatures)
                seen[grid] = index
                signatures.append(TileSignature(positions=((tile_x, tile_y),), pixels=grid, colors=colors))
            else:
                existing = signatures[index]
                signatures[index] = TileSignature(
                    positions=existing.positions + ((tile_x, tile_y),),
                    pixels=existing.pixels,
                    colors=existing.colors,
                )

    return signatures


def cluster_tile_signatures(
    signatures: list[TileSignature],
    *,
    max_banks: int = PCE_BG_BANK_COUNT,
) -> list[list[int]]:
    """Tier 1: greedy union-size hierarchical clustering.

    Initial clusters group signature indices sharing an identical color
    set (tiles that differ in pixel *arrangement* but not in color
    *content* start pre-merged, at zero cost). While more than
    ``max_banks`` clusters remain, repeatedly merge the two whose combined
    color-set union is smallest.

    This is a correctness-first O(n^2) per merge round implementation
    (n = number of distinct color-set clusters); a lazy-priority-queue
    speedup for very large screens is deferred until profiling shows it is
    needed (see module docstring's algorithm note).
    """
    if not signatures:
        return []

    groups: dict[frozenset[RGB], list[int]] = {}
    order: list[frozenset[RGB]] = []
    for i, sig in enumerate(signatures):
        if sig.colors not in groups:
            groups[sig.colors] = []
            order.append(sig.colors)
        groups[sig.colors].append(i)

    clusters: list[tuple[frozenset[RGB], list[int]]] = [(key, groups[key]) for key in order]

    while len(clusters) > max_banks:
        best_pair: tuple[int, int] | None = None
        best_size = None
        for a in range(len(clusters)):
            for b in range(a + 1, len(clusters)):
                union_size = len(clusters[a][0] | clusters[b][0])
                if best_size is None or union_size < best_size:
                    best_size = union_size
                    best_pair = (a, b)
        assert best_pair is not None
        a, b = best_pair
        merged_colors = clusters[a][0] | clusters[b][0]
        merged_members = clusters[a][1] + clusters[b][1]
        clusters[a] = (merged_colors, merged_members)
        del clusters[b]

    return [members for _, members in clusters]


def _kmeans_lab(pixels: list[RGB], k: int, *, kmeans_iterations: int, random_state: int) -> list[RGB]:
    """K-means in CIELab space, mirroring quantization.perceptual's pattern."""
    from sklearn.cluster import KMeans
    from sklearn.exceptions import ConvergenceWarning
    import numpy as np

    lab_pixels = np.array([rgb_to_lab(p) for p in pixels])
    n_clusters = min(k, len(pixels))
    kmeans = KMeans(n_clusters=n_clusters, random_state=random_state, n_init=10, max_iter=kmeans_iterations)
    with warnings.catch_warnings():
        # A cluster having fewer distinct colors than n_clusters is the
        # expected, already-handled common case (e.g. flat-colored tiles);
        # the caller-facing pad-to-k logic below covers it, so this warning
        # would just be noise for every real screen with any solid regions.
        warnings.filterwarnings("ignore", category=ConvergenceWarning)
        kmeans.fit(lab_pixels)
    centroids = [lab_to_rgb(tuple(center)) for center in kmeans.cluster_centers_]
    # Pad up to k entries (deterministically repeating the last centroid) if
    # there were fewer distinct pixels than requested clusters.
    while len(centroids) < k:
        centroids.append(centroids[-1] if centroids else (0, 0, 0))
    return centroids[:k]


def design_bank_palettes(
    signatures: list[TileSignature],
    clusters: list[list[int]],
    *,
    colors_per_bank: int = PCE_BG_COLORS_PER_BANK,
    backdrop_color: RGB,
    distance_metric: Literal["lab", "rgb"] = "lab",
    kmeans_iterations: int = 20,
    random_state: int = 42,
) -> list[PceBank]:
    """Tier 2: per-cluster k-means (k = colors_per_bank - 1) in Lab space."""
    snapped_backdrop = _snap_to_lattice(backdrop_color)
    banks: list[PceBank] = []
    k = colors_per_bank - 1

    for cluster_index, members in enumerate(clusters):
        pixels = [
            px
            for sig_index in members
            for row in signatures[sig_index].pixels
            for px in row
            if px != snapped_backdrop
        ]
        if not pixels:
            centroids = [snapped_backdrop] * k
        else:
            raw_centroids = _kmeans_lab(
                pixels, k, kmeans_iterations=kmeans_iterations, random_state=random_state
            )
            centroids = [_snap_to_lattice(c) for c in raw_centroids]
        banks.append(PceBank(index=cluster_index, colors=(snapped_backdrop, *centroids), error=0.0))

    return banks


def _tile_error(tile: TileSignature, bank: PceBank, distance_metric: Literal["lab", "rgb"]) -> float:
    """Sum of *squared* nearest-color distance over all 64 pixels.

    Squared, not plain, distance: sklearn's KMeans minimizes sum-of-squares
    (inertia) when it recomputes each bank's palette from its members, so
    the assignment step must rank banks by the same squared objective for
    the classical Lloyd/EM monotonicity guarantee (each alternating step
    is non-increasing) to actually hold for the metric this function
    reports. Using plain distance here made the two steps optimize
    different objectives and could observably increase total error across
    chained reassign_tiles_to_banks calls -- caught by
    test_reassign_tiles_to_banks_never_increases_total_error.
    """
    total = 0.0
    for row in tile.pixels:
        for px in row:
            best = min(_distance(px, color, distance_metric) for color in bank.colors)
            total += best * best
    return total


def reassign_tiles_to_banks(
    signatures: list[TileSignature],
    banks: list[PceBank],
    *,
    distance_metric: Literal["lab", "rgb"] = "lab",
    max_iterations: int = 8,
) -> tuple[list[int], list[PceBank]]:
    """Tier 3: Lloyd-style alternating minimization.

    Returns ``(signature_index -> bank_index assignment, refined banks)``.
    Monotone non-increasing total error; stops early on a stable
    assignment or at ``max_iterations``.
    """
    if not signatures:
        return [], list(banks)
    if not banks:
        raise PceScreenError("reassign_tiles_to_banks requires at least one bank")

    def assign(current_banks: list[PceBank]) -> list[int]:
        return [
            min(
                range(len(current_banks)),
                key=lambda bank_index: _tile_error(sig, current_banks[bank_index], distance_metric),
            )
            for sig in signatures
        ]

    def refresh(current_banks: list[PceBank], assignment: list[int]) -> list[PceBank]:
        members_by_bank: dict[int, list[int]] = {i: [] for i in range(len(current_banks))}
        for sig_index, bank_index in enumerate(assignment):
            members_by_bank[bank_index].append(sig_index)

        backdrop = current_banks[0].colors[0]
        k = len(current_banks[0].colors) - 1
        refreshed: list[PceBank] = []
        for bank_index, bank in enumerate(current_banks):
            member_sigs = members_by_bank[bank_index]
            if not member_sigs:
                refreshed.append(bank)
                continue
            pixels = [
                px
                for sig_index in member_sigs
                for row in signatures[sig_index].pixels
                for px in row
                if px != backdrop
            ]
            if not pixels:
                centroids = [backdrop] * k
            else:
                raw_centroids = _kmeans_lab(pixels, k, kmeans_iterations=20, random_state=42)
                centroids = [_snap_to_lattice(c) for c in raw_centroids]
            refreshed.append(PceBank(index=bank_index, colors=(backdrop, *centroids), error=0.0))
        return refreshed

    current_banks = list(banks)
    assignment: list[int] | None = None

    for _ in range(max(1, max_iterations)):
        new_assignment = assign(current_banks)
        if new_assignment == assignment:
            break
        assignment = new_assignment
        current_banks = refresh(current_banks, assignment)

    # Boundary consistency: the loop's last refresh (if any) produced banks
    # that were never re-verified against a fresh assignment, so a caller
    # feeding this call's *output* back in as the next call's *input* could
    # observe an apparent error increase purely from a stale (assignment,
    # palette) pairing -- not from the algorithm actually regressing. One
    # final assignment pass against the truly-final banks guarantees the
    # returned (assignment, banks) pair is self-consistent and therefore
    # genuinely monotone across chained calls.
    assignment = assign(current_banks)

    final_banks: list[PceBank] = []
    for bank_index, bank in enumerate(current_banks):
        member_sigs = [i for i, b in enumerate(assignment) if b == bank_index]
        error = sum(_tile_error(signatures[i], bank, distance_metric) for i in member_sigs)
        final_banks.append(PceBank(index=bank.index, colors=bank.colors, error=error))

    return assignment, final_banks


def optimize_pce_background_screen(
    image: Image.Image,
    *,
    max_banks: int = PCE_BG_BANK_COUNT,
    colors_per_bank: int = PCE_BG_COLORS_PER_BANK,
    backdrop_color: RGB | None = None,
    distance_metric: Literal["lab", "rgb"] = "lab",
    kmeans_iterations: int = 20,
    reassignment_iterations: int = 8,
    random_state: int = 42,
) -> PceBackgroundScreen:
    """Assign every 8x8 tile of ``image`` to a PC Engine background bank.

    ``image`` dimensions must be exact multiples of 8x8 (raises
    :class:`PceScreenError` otherwise, mirroring
    ``optimize_c64_multicolor_screen``'s input validation). Deterministic
    given ``random_state``: identical input always produces an identical
    :class:`PceBackgroundScreen`.
    """
    if image.width == 0 or image.height == 0:
        raise PceScreenError("PCE screen input cannot be empty")
    if image.width % 8 or image.height % 8:
        raise PceScreenError(
            f"PCE screen dimensions must be multiples of 8x8; got {image.width}x{image.height}"
        )
    if not 1 <= max_banks <= PCE_BG_BANK_COUNT:
        raise PceScreenError(f"max_banks must be in the range 1-{PCE_BG_BANK_COUNT}")
    if not 2 <= colors_per_bank <= PCE_BG_COLORS_PER_BANK:
        raise PceScreenError(f"colors_per_bank must be in the range 2-{PCE_BG_COLORS_PER_BANK}")

    if image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        alphas = rgba.getchannel("A").getdata()
        if any(a != 255 for a in alphas):
            raise PceScreenError(
                "PCE screen input carries genuine alpha transparency; "
                "composite before quantizing (compositing is a caller responsibility)"
            )

    rgb_image = image.convert("RGB")
    width_tiles = rgb_image.width // 8
    height_tiles = rgb_image.height // 8

    if backdrop_color is None:
        colors = rgb_image.getcolors(maxcolors=rgb_image.width * rgb_image.height)
        backdrop_color = max(colors, key=lambda item: item[0])[1]
    backdrop_snapped = _snap_to_lattice(backdrop_color)

    signatures = extract_tile_signatures(rgb_image, backdrop_color=backdrop_snapped)
    clusters = cluster_tile_signatures(signatures, max_banks=max_banks)
    banks = design_bank_palettes(
        signatures,
        clusters,
        colors_per_bank=colors_per_bank,
        backdrop_color=backdrop_snapped,
        distance_metric=distance_metric,
        kmeans_iterations=kmeans_iterations,
        random_state=random_state,
    )
    assignment, banks = reassign_tiles_to_banks(
        signatures, banks, distance_metric=distance_metric, max_iterations=reassignment_iterations
    )

    used_bank_indices = sorted(set(assignment))
    remap = {old: new for new, old in enumerate(used_bank_indices)}
    pruned_banks = tuple(
        PceBank(index=remap[bank.index], colors=bank.colors, error=bank.error)
        for bank in banks
        if bank.index in remap
    )

    tile_bank = [0] * (width_tiles * height_tiles)
    tile_pixels: list[tuple[tuple[int, ...], ...] | None] = [None] * (width_tiles * height_tiles)
    for sig_index, sig in enumerate(signatures):
        bank_index = remap[assignment[sig_index]]
        bank = pruned_banks[bank_index]
        grid = tuple(
            tuple(_nearest_index(px, bank.colors, distance_metric) for px in row)
            for row in sig.pixels
        )
        for tile_x, tile_y in sig.positions:
            position = tile_y * width_tiles + tile_x
            tile_bank[position] = bank_index
            tile_pixels[position] = grid

    assert all(entry is not None for entry in tile_pixels)
    total_error = sum(bank.error for bank in pruned_banks)

    return PceBackgroundScreen(
        width_tiles=width_tiles,
        height_tiles=height_tiles,
        backdrop_color=backdrop_snapped,
        banks=pruned_banks,
        tile_bank=tuple(tile_bank),
        tile_pixels=tuple(tile_pixels),  # type: ignore[arg-type]
        error=total_error,
    )


__all__ = [
    "PCE_BG_BANK_COUNT",
    "PCE_BG_COLORS_PER_BANK",
    "PCE_BG_USABLE_COLORS_PER_BANK",
    "PceBank",
    "PceBackgroundScreen",
    "PceScreenError",
    "TileSignature",
    "cluster_tile_signatures",
    "design_bank_palettes",
    "extract_tile_signatures",
    "optimize_pce_background_screen",
    "reassign_tiles_to_banks",
]
