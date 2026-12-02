from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from genesis_sprite_bands import pack_sprite_bands


class SpriteBandTests(unittest.TestCase):
    def test_split_preserves_each_word_in_column_major_tile_order(self):
        words = list(range(128))
        expected_tiles = [0, 1, 2, 4, 5, 6, 8, 9, 10, 12, 13, 14, 3, 7, 11, 15]
        expected = [word for tile in expected_tiles for word in words[tile * 8:tile * 8 + 8]]
        self.assertEqual(pack_sprite_bands(words, 4, (3, 1)), expected)
        self.assertEqual(pack_sprite_bands(words, 4, (4,)), words)

    def test_rejects_invalid_dimensions_and_truncated_input(self):
        for width, heights, size in [(5, (1,), 40), (2, (), 0), (2, (5,), 80),
                                      (2, (0,), 0), (4, (3, 1), 127)]:
            with self.subTest(width=width, heights=heights, size=size):
                with self.assertRaises(ValueError):
                    pack_sprite_bands([0] * size, width, heights)


if __name__ == "__main__":
    unittest.main()
