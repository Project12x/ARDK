from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from genesis_sprite_bands import (SpriteBand, SpriteRectangle, pack_sprite_bands,
                                  plan_sprite_bands, plan_sprite_rectangle, trim_sprite_bands)


class SpriteBandTests(unittest.TestCase):
    def test_split_preserves_each_word_in_column_major_tile_order(self):
        words = list(range(128))
        expected_tiles = [0, 1, 2, 4, 5, 6, 8, 9, 10, 12, 13, 14, 3, 7, 11, 15]
        expected = [word for tile in expected_tiles for word in words[tile * 8:tile * 8 + 8]]
        self.assertEqual(pack_sprite_bands(words, 4, (3, 1)), expected)
        self.assertEqual(pack_sprite_bands(words, 4, (4,)), words)

    def test_animated_bounds_keep_shared_origins_and_drop_empty_bands(self):
        # Two actors' poses occupy opposite sides of the same upper band.
        frames = [[0] * 96 for _ in range(2)]
        frames[0][24] = 0x12345678
        frames[1][48] = 0x87654321
        frames[1][88] = 1
        layout, packed = trim_sprite_bands(frames, 4, (1, 1, 1))
        self.assertEqual(layout, [SpriteBand(1, 0, 2, 1, 0), SpriteBand(3, 2, 1, 1, 2)])
        for original, words in zip(frames, packed):
            restored = [0] * len(original)
            for band in layout:
                for col in range(band.width):
                    src = (band.tile_offset + col * band.height) * 8
                    dst = ((band.x + col) * 3 + band.y) * 8
                    restored[dst:dst + 8 * band.height] = words[src:src + 8 * band.height]
            self.assertEqual(restored, original)

    def test_wide_actor_splits_into_hardware_widths(self):
        frame = list(range(7 * 2 * 8))
        layout, packed = trim_sprite_bands([frame], 7, (2,))
        self.assertEqual(layout, [SpriteBand(0, 0, 4, 2, 0), SpriteBand(4, 0, 3, 2, 8)])
        self.assertEqual(packed, [frame])

    def test_all_transparent_animation_has_no_sat_geometry(self):
        self.assertEqual(trim_sprite_bands([[0] * 16], 1, (2,)), ([], [[]]))

    def test_budget_planner_chooses_sparse_span_and_obeys_column_limit(self):
        # Greedily consuming columns 0..3 makes column 4 a second part
        # and fetches five columns. Isolating column 0 needs only three.
        words = [0] * 40
        for x in (0, 3, 4):
            words[x * 8] = x + 1
        layout, packed = plan_sprite_bands([words], 5, 1, max_entries=2, max_line_columns=3)
        self.assertEqual(layout, [SpriteBand(0, 0, 1, 1, 0), SpriteBand(3, 0, 2, 1, 1)])
        self.assertEqual(packed[0], words[:8] + words[24:])
        with self.assertRaisesRegex(ValueError, "No lossless"):
            plan_sprite_bands([words], 5, 1, max_entries=1)

    def test_budget_selects_between_rom_cost_and_sat_cost(self):
        words = [0] * 64
        words[0] = words[56] = 1
        tight, _ = plan_sprite_bands([words], 4, 2, max_entries=1)
        roomy, _ = plan_sprite_bands([words], 4, 2, max_entries=2)
        self.assertEqual(sum(b.width * b.height for b in tight), 8)
        self.assertEqual(sum(b.width * b.height for b in roomy), 2)

    def test_pixel_rectangle_reanchors_across_input_tile_boundary(self):
        frame = [0] * 32
        frame[4] = 0x00000012  # (6, 4) and (7, 4)
        frame[20] = 0x34500000  # (8, 4) through (10, 4)
        second = frame.copy()
        second[9] = 0x00000060  # (6, 9) expands the vertical envelope
        rect, (first, next_pose) = plan_sprite_rectangle([frame, second], 2, 2)
        self.assertEqual(rect, SpriteRectangle(6, 4, 1, 1))
        self.assertEqual(first, [0x12345000] + [0] * 7)
        self.assertEqual(next_pose[5], 0x60000000)
        self.assertEqual(plan_sprite_rectangle([[0] * 32], 2, 2), (SpriteRectangle(0, 0, 1, 1), [[0] * 8]))

    def test_pixel_rectangle_preserves_extent_against_far_canvas_edges(self):
        frame = [0] * 32
        frame[-1] = 0x00000001
        rect, (words,) = plan_sprite_rectangle([frame], 2, 2)
        self.assertEqual(rect, SpriteRectangle(8, 8, 1, 1))
        self.assertEqual(words, [0] * 7 + [1])

    def test_rejects_invalid_dimensions_and_truncated_input(self):
        for width, heights, size in [(5, (1,), 40), (2, (), 0), (2, (5,), 80),
                                      (2, (0,), 0), (4, (3, 1), 127)]:
            with self.subTest(width=width, heights=heights, size=size):
                with self.assertRaises(ValueError):
                    pack_sprite_bands([0] * size, width, heights)


if __name__ == "__main__":
    unittest.main()
