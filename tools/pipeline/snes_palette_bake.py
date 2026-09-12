"""Collapse a SNES palette set onto the Genesis's four CRAM lines, at build time.

Why this exists
---------------
A SNES scene in mode 1 can reference up to sixteen 16-colour palette lines in
one frame; the Genesis has four. A port that keeps SNES palette semantics must
therefore choose four lines per frame at runtime and drop the rest, which is
visible as correct artwork in wrong colours. The choice is not the problem --
the arithmetic is. Ten lines do not fit in four, on any schedule.

A Genesis game does not have this problem because its art was authored against
four palettes. This module performs that authoring mechanically: it merges the
scene's referenced lines into at most ``slots`` Genesis palettes and returns the
pixel-index remapping each source line needs so that already-converted tiles can
be re-indexed to the merged palette. The runtime then has nothing to decide.

Colour conversion is delegated to :func:`pipeline.snes_genesis_scene.
snes_bgr555_to_genesis_word` so this module cannot drift from the converter that
produced the tiles it re-indexes.

Algorithm (deterministic; no randomness, no iteration limits)
------------------------------------------------------------
1. Quantize every referenced line to Genesis CRAM words. Quantization alone
   merges many distinct SNES colours, because 5 bits per channel become 3.
2. Treat index 0 as transparent and pin it to destination index 0 for every
   line. SNES index 0 is transparent for sprites and for every BG layer except
   the backdrop, and the Genesis has the same rule, so this costs nothing and
   guarantees a shared entry.
3. Repeatedly merge the two groups whose colour sets overlap most, as long as
   the merged set still fits in ``colors_per_slot``. This runs to exhaustion
   rather than stopping at ``slots``: lines that cost nothing to share should
   share, so the remaining slots stay free for content that cannot.
   Ties break on the lowest line index, and the working order is sorted, so
   the result depends on the *set* of referenced lines and not on the order
   the caller happened to discover them in.
4. If more groups remain than slots, merge the closest remaining pair anyway
   and resolve the overflow by keeping the most-weighted colours and remapping
   the rest to their nearest kept colour in the Genesis RGB cube.
5. Report the error that step 4 introduced, per line and in total, so a caller
   can refuse a bake instead of shipping colours nobody checked.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from .snes_genesis_scene import (
    SnesGenesisSceneError,
    decode_genesis_cram_word,
    snes_bgr555_to_genesis_word,
)

SNES_PALETTE_LINES = 16
COLORS_PER_LINE = 16
GENESIS_SLOTS = 4

__all__ = [
    "SnesPaletteBakeError",
    "BakedPaletteLine",
    "BakedPaletteSet",
    "bake_snes_palette_set",
]


class SnesPaletteBakeError(SnesGenesisSceneError):
    """A palette set could not be baked as requested."""


@dataclass(frozen=True)
class BakedPaletteLine:
    """One source line's placement in the baked set."""

    snes_line: int
    slot: int
    #: source palette index -> index within the slot's 16 colours.
    index_remap: tuple[int, ...]
    #: Sum over indices of the RGB distance introduced by substitution, in
    #: Genesis 3-bit channel units. Zero when nothing was substituted.
    substitution_error: int
    #: Indices whose colour is not exactly present in the slot.
    substituted_indices: tuple[int, ...]


@dataclass(frozen=True)
class BakedPaletteSet:
    """The build-time answer the runtime no longer has to compute."""

    #: ``slots`` palettes of ``colors_per_slot`` Genesis CRAM words.
    palettes: tuple[tuple[int, ...], ...]
    lines: tuple[BakedPaletteLine, ...]
    total_substitution_error: int

    def slot_for_line(self, snes_line: int) -> int:
        for line in self.lines:
            if line.snes_line == snes_line:
                return line.slot
        raise SnesPaletteBakeError(f"line {snes_line} is not in this bake")

    @property
    def exact(self) -> bool:
        """True when every referenced colour survived the merge."""

        return self.total_substitution_error == 0


def _channels(word: int) -> tuple[int, int, int]:
    """Genesis CRAM word to 3-bit (r, g, b), for distance only."""

    return ((word >> 1) & 7, (word >> 5) & 7, (word >> 9) & 7)


def _distance(left: int, right: int) -> int:
    a, b = _channels(left), _channels(right)
    return sum((x - y) * (x - y) for x, y in zip(a, b))


def _validate_inputs(
    snes_palette: Sequence[int],
    used_lines: Sequence[int],
    slots: int,
    colors_per_slot: int,
) -> tuple[int, ...]:
    if len(snes_palette) != SNES_PALETTE_LINES * COLORS_PER_LINE:
        raise SnesPaletteBakeError(
            f"expected {SNES_PALETTE_LINES * COLORS_PER_LINE} SNES colours, "
            f"got {len(snes_palette)}"
        )
    if not 1 <= slots <= GENESIS_SLOTS:
        raise SnesPaletteBakeError(f"slots must be 1..{GENESIS_SLOTS}")
    if not 2 <= colors_per_slot <= COLORS_PER_LINE:
        raise SnesPaletteBakeError(f"colors_per_slot must be 2..{COLORS_PER_LINE}")
    ordered: list[int] = []
    for line in used_lines:
        if isinstance(line, bool) or not isinstance(line, int):
            raise SnesPaletteBakeError("used_lines must be integers")
        if not 0 <= line < SNES_PALETTE_LINES:
            raise SnesPaletteBakeError(f"SNES line {line} out of range")
        if line not in ordered:
            ordered.append(line)
    if not ordered:
        raise SnesPaletteBakeError("used_lines is empty")
    # Sorted, not caller order: a bake must depend on which lines a scene
    # references, never on the order a scan happened to find them, or two
    # builds of the same scene produce different palettes.
    return tuple(sorted(ordered))


def _quantized_line(
    snes_palette: Sequence[int], line: int, quantization: str
) -> tuple[int, ...]:
    base = line * COLORS_PER_LINE
    return tuple(
        snes_bgr555_to_genesis_word(snes_palette[base + i], quantization=quantization)
        for i in range(COLORS_PER_LINE)
    )


def _merge_cost(left: frozenset[int], right: frozenset[int]) -> tuple[int, int]:
    """Lower is better: (size of the union, negative overlap)."""

    return (len(left | right), -len(left & right))


def bake_snes_palette_set(
    snes_palette: Sequence[int],
    used_lines: Sequence[int],
    *,
    slots: int = GENESIS_SLOTS,
    colors_per_slot: int = COLORS_PER_LINE,
    quantization: str = "nearest-5to3",
    weights: Mapping[tuple[int, int], int] | None = None,
) -> BakedPaletteSet:
    """Bake ``used_lines`` of ``snes_palette`` into at most ``slots`` palettes.

    ``snes_palette`` is 256 BGR555 words, line-major, exactly as the SNES
    palette buffer holds them. ``used_lines`` is the referenced set; duplicates
    and order are ignored, so the bake is a function of the set alone.
    ``weights`` optionally gives a pixel count per ``(snes_line,
    palette_index)`` so that an overflow substitutes the colours that cover the
    fewest pixels.

    Every referenced line is placed. If the merge cannot be exact the result
    reports the substitution error rather than silently dropping a line --
    dropping is what the runtime allocator did, and it is what this replaces.
    """

    ordered = _validate_inputs(snes_palette, used_lines, slots, colors_per_slot)
    quantized = {line: _quantized_line(snes_palette, line, quantization) for line in ordered}

    # Index 0 is transparent everywhere, so it never competes for a colour.
    opaque = {
        line: frozenset(colors[1:]) for line, colors in quantized.items()
    }

    groups: list[list[int]] = [[line] for line in ordered]
    sets: list[frozenset[int]] = [opaque[line] for line in ordered]

    # Phase 1: every merge that costs no colour, to exhaustion.
    merged = True
    while merged and len(groups) > 1:
        merged = False
        best = None
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                union = sets[i] | sets[j]
                if len(union) > colors_per_slot - 1:
                    continue
                key = (_merge_cost(sets[i], sets[j]), groups[i][0], groups[j][0])
                if best is None or key < best[0]:
                    best = (key, i, j, union)
        if best is not None:
            _, i, j, union = best
            groups[i] = groups[i] + groups[j]
            sets[i] = union
            del groups[j], sets[j]
            merged = True

    # Phase 2: forced merges. Pick the pair whose union is smallest, which is
    # the pair that will need the fewest substitutions.
    while len(groups) > slots:
        best = None
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                key = (len(sets[i] | sets[j]), groups[i][0], groups[j][0])
                if best is None or key < best[0]:
                    best = (key, i, j)
        _, i, j = best
        groups[i] = groups[i] + groups[j]
        sets[i] = sets[i] | sets[j]
        del groups[j], sets[j]

    palettes: list[tuple[int, ...]] = []
    baked_lines: list[BakedPaletteLine] = []
    total_error = 0

    for slot, (group, colors) in enumerate(zip(groups, sets)):
        if len(colors) <= colors_per_slot - 1:
            kept = sorted(colors)
        else:
            # Keep the heaviest colours; weight defaults to 1 per (line, index)
            # so an unweighted bake still prefers colours used by more lines.
            weight: dict[int, int] = {}
            for line in group:
                for index, word in enumerate(quantized[line][1:], start=1):
                    amount = 1 if weights is None else int(
                        weights.get((line, index), 0)
                    )
                    weight[word] = weight.get(word, 0) + amount
            kept = sorted(
                sorted(colors, key=lambda w: (-weight.get(w, 0), w))[
                    : colors_per_slot - 1
                ]
            )
        palette = [0] + kept
        while len(palette) < colors_per_slot:
            palette.append(0)
        palettes.append(tuple(palette))

        position = {word: index for index, word in enumerate(palette) if index}
        for line in group:
            remap = [0] * COLORS_PER_LINE
            error = 0
            substituted: list[int] = []
            for index, word in enumerate(quantized[line]):
                if index == 0:
                    continue
                exact = position.get(word)
                if exact is not None:
                    remap[index] = exact
                    continue
                nearest = min(kept, key=lambda candidate: (_distance(candidate, word), candidate))
                remap[index] = position[nearest]
                error += _distance(nearest, word)
                substituted.append(index)
            total_error += error
            baked_lines.append(
                BakedPaletteLine(
                    snes_line=line,
                    slot=slot,
                    index_remap=tuple(remap),
                    substitution_error=error,
                    substituted_indices=tuple(substituted),
                )
            )

    while len(palettes) < slots:
        palettes.append(tuple([0] * colors_per_slot))

    baked_lines.sort(key=lambda line: line.snes_line)
    return BakedPaletteSet(
        palettes=tuple(palettes),
        lines=tuple(baked_lines),
        total_substitution_error=total_error,
    )


def preview_rgb(palette: Sequence[int]) -> tuple[tuple[int, int, int], ...]:
    """Deterministic 8-bit RGB for one baked palette, for preview images."""

    return tuple(decode_genesis_cram_word(word) for word in palette)
