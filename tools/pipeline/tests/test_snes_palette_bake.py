"""Tests for the build-time SNES -> Genesis palette bake."""

from __future__ import annotations

import unittest

from pipeline.snes_palette_bake import (
    COLORS_PER_LINE,
    SNES_PALETTE_LINES,
    SnesPaletteBakeError,
    bake_snes_palette_set,
)
from pipeline.snes_genesis_scene import snes_bgr555_to_genesis_word


def snes_word(red5: int, green5: int, blue5: int) -> int:
    return (blue5 << 10) | (green5 << 5) | red5


# SNES 5-bit values that quantize to Genesis 3-bit levels 0..7 exactly, under
# nearest-5to3 ((c * 7 + 15) // 31). Needed because naive "distinct" SNES
# colours mostly collapse: 32 levels per channel become 8, so a test that wants
# genuinely distinct Genesis colours has to pick from these.
LEVELS = (0, 5, 9, 14, 18, 22, 27, 31)


def distinct_genesis_colors(count: int, *, skip: int = 0):
    """`count` SNES words that quantize to distinct non-black Genesis colours."""

    out = []
    index = 0
    for red in range(8):
        for green in range(8):
            for blue in range(8):
                if not (red or green or blue):
                    continue
                index += 1
                if index <= skip:
                    continue
                out.append(snes_word(LEVELS[red], LEVELS[green], LEVELS[blue]))
                if len(out) == count:
                    return out
    raise AssertionError("not enough distinct colours")


def blank_palette() -> list[int]:
    return [0] * (SNES_PALETTE_LINES * COLORS_PER_LINE)


def set_line(palette: list[int], line: int, colors) -> None:
    base = line * COLORS_PER_LINE
    for index, color in enumerate(colors):
        palette[base + index] = color


class BakeTests(unittest.TestCase):
    def test_identical_lines_share_one_slot_exactly(self) -> None:
        palette = blank_palette()
        shades = [snes_word(i, i, i) for i in range(COLORS_PER_LINE)]
        for line in (0, 3, 7, 9, 12):
            set_line(palette, line, shades)

        baked = bake_snes_palette_set(palette, [0, 3, 7, 9, 12])

        self.assertTrue(baked.exact)
        self.assertEqual(len({line.slot for line in baked.lines}), 1)
        self.assertEqual(baked.total_substitution_error, 0)

    def test_every_referenced_line_is_placed_not_dropped(self) -> None:
        # Ten mutually distinct lines, which is the measured title-screen
        # demand. The runtime allocator dropped six of these every frame; the
        # bake must place all ten.
        palette = blank_palette()
        used = [0, 2, 3, 4, 5, 6, 7, 8, 10, 13]
        for slot, line in enumerate(used):
            set_line(
                palette,
                line,
                [snes_word(0, 0, 0)]
                + [snes_word((slot * 3 + i) % 32, (i * 2) % 32, slot % 32)
                   for i in range(1, COLORS_PER_LINE)],
            )

        baked = bake_snes_palette_set(palette, used)

        self.assertEqual(len(baked.lines), len(used))
        self.assertEqual({line.snes_line for line in baked.lines}, set(used))
        self.assertLessEqual(len({line.slot for line in baked.lines}), 4)
        for line in baked.lines:
            self.assertIn(line.slot, range(4))

    def test_index_zero_is_always_transparent(self) -> None:
        palette = blank_palette()
        set_line(palette, 1, [snes_word(31, 0, 0)] * COLORS_PER_LINE)

        baked = bake_snes_palette_set(palette, [1])

        self.assertEqual(baked.palettes[0][0], 0)
        for line in baked.lines:
            self.assertEqual(line.index_remap[0], 0)

    def test_remap_points_at_the_matching_colour(self) -> None:
        palette = blank_palette()
        colors = [snes_word(0, 0, 0)] + [
            snes_word(i * 2, 31 - i, i) for i in range(1, COLORS_PER_LINE)
        ]
        set_line(palette, 5, colors)

        baked = bake_snes_palette_set(palette, [5])
        line = baked.lines[0]

        for index in range(1, COLORS_PER_LINE):
            expected = snes_bgr555_to_genesis_word(colors[index])
            self.assertEqual(baked.palettes[line.slot][line.index_remap[index]], expected)
        self.assertTrue(baked.exact)

    def test_overflow_substitutes_instead_of_dropping(self) -> None:
        # Two lines with 15 distinct colours each cannot share 15 slots; the
        # bake must still place both and report the error it introduced.
        palette = blank_palette()
        set_line(palette, 0, [0] + distinct_genesis_colors(15))
        set_line(palette, 1, [0] + distinct_genesis_colors(15, skip=15))

        baked = bake_snes_palette_set(palette, [0, 1], slots=1)

        self.assertEqual(len(baked.lines), 2)
        self.assertFalse(baked.exact)
        self.assertGreater(baked.total_substitution_error, 0)
        self.assertTrue(any(line.substituted_indices for line in baked.lines))

    def test_weights_decide_which_colour_survives_overflow(self) -> None:
        palette = blank_palette()
        set_line(palette, 0, [0] + distinct_genesis_colors(15))
        set_line(palette, 1, [0] + distinct_genesis_colors(15, skip=15))

        heavy = {(1, index): 1000 for index in range(1, 16)}
        baked = bake_snes_palette_set(palette, [0, 1], slots=1, weights=heavy)

        line1 = next(line for line in baked.lines if line.snes_line == 1)
        line0 = next(line for line in baked.lines if line.snes_line == 0)
        self.assertEqual(line1.substitution_error, 0)
        self.assertGreater(line0.substitution_error, 0)

    def test_bake_is_deterministic(self) -> None:
        palette = blank_palette()
        used = [0, 1, 2, 3, 4, 5]
        for line in used:
            set_line(
                palette,
                line,
                [0] + [snes_word((line + i) % 32, i, (line * i) % 32)
                       for i in range(1, COLORS_PER_LINE)],
            )

        first = bake_snes_palette_set(palette, used)
        second = bake_snes_palette_set(palette, list(reversed(used)))

        self.assertEqual(first.palettes, second.palettes)
        self.assertEqual(
            [(l.snes_line, l.slot, l.index_remap) for l in first.lines],
            [(l.snes_line, l.slot, l.index_remap) for l in second.lines],
        )

    def test_rejects_malformed_input(self) -> None:
        with self.assertRaises(SnesPaletteBakeError):
            bake_snes_palette_set([0] * 10, [0])
        with self.assertRaises(SnesPaletteBakeError):
            bake_snes_palette_set(blank_palette(), [])
        with self.assertRaises(SnesPaletteBakeError):
            bake_snes_palette_set(blank_palette(), [16])
        with self.assertRaises(SnesPaletteBakeError):
            bake_snes_palette_set(blank_palette(), [0], slots=5)


if __name__ == "__main__":
    unittest.main()
