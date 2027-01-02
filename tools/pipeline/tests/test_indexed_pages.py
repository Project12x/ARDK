"""Page packing and GS order contracts. No source images required."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from indexed_cel import gs_clut, pack_cel
from indexed_pages import pack_pages


def swatch(h, w, *colors):
    return np.resize(np.array(colors, "<u4"), (h, w))


class GraphicsSynthesizer(unittest.TestCase):
    def test_rows_are_low_nibble_first_quadwords(self):
        row = memoryview(bytes([0, 1, 2, 15] + [0] * 29 + [3, 0])).cast("B", shape=(1, 35))
        cel = pack_cel(row, pivot=(4, 0), layout="ps2")
        self.assertEqual(cel, (-3, 0, 33, 1, 32, bytes.fromhex("210f") + bytes(14) + b"\x03" + bytes(15)))
        self.assertEqual(pack_cel(row, layout="ps2", flip=True).data[:1], b"\x03")
        self.assertEqual(pack_cel(row, layout="ps2", trim=False).pitch, 32)

    def test_clut_order(self):
        words = np.frombuffer(gs_clut(range(1, 257), depth=8), "<u4")
        # The GS finds entry n where bits 3 and 4 of n are exchanged.
        for n in range(256):
            self.assertEqual(words[(n & ~24) | (n & 8) << 1 | (n & 16) >> 1], n + 1)
        self.assertEqual(gs_clut([7, 8], depth=4), bytes([7, 0, 0, 0, 8, 0, 0, 0]) + bytes(56))
        # Ten colours on an 8bpp page still need the exchange.
        few = np.frombuffer(gs_clut(range(1, 11), depth=8), "<u4")
        self.assertEqual((few[7], few[8], few[16], few[17], few.size), (8, 0, 9, 10, 256))
        for bad, depth in (([], 8), (range(257), 8), (range(17), 4), ([-1], 4), ([1 << 32], 4), ([1], 2)):
            with self.assertRaises(ValueError):
                gs_clut(bad, depth=depth)


class Pages(unittest.TestCase):
    def check(self, images, pages, spots, groups=None):
        taken = [np.zeros(p.pixels.shape, bool) for p in pages]
        for n, (image, spot) in enumerate(zip(images, spots)):
            h, w = image.shape
            page = pages[spot.page]
            area = np.s_[spot.y:spot.y + h, spot.x:spot.x + w]
            self.assertFalse(taken[spot.page][area].any())
            taken[spot.page][area] = True
            np.testing.assert_array_equal(np.array(page.colors, "<u4")[page.pixels[area]], image)
            if groups:
                self.assertEqual(page.group, groups[n])
        for page, used in zip(pages, taken):
            self.assertFalse(page.pixels[~used].any())
            self.assertEqual(page.colors[0], 0)

    def test_exact_round_trip(self):
        rng = np.random.default_rng(1)
        images = [rng.integers(0, 40, (h, w), dtype="u4") * 0x01010101
                  for h, w in rng.integers(1, 33, (60, 2))]
        groups = [n % 3 for n in range(60)]
        pages, spots = pack_pages(images, size=(64, 64), groups=groups, row_align=16)
        self.check(images, pages, spots, groups)
        self.assertTrue(all(p.pixels.shape[0] % 16 == 0 and p.pixels.shape[1] == 64 for p in pages))

    def test_colour_budget_splits_pages(self):
        images = [swatch(2, 2, 1, 2, 3), swatch(2, 2, 4, 5), swatch(2, 2, 1, 3)]
        pages, spots = pack_pages(images, size=(64, 64), colors=4)
        self.check(images, pages, spots)
        self.assertEqual([s.page for s in spots], [0, 1, 0])
        self.assertEqual(len(pack_pages(images, size=(64, 64), colors=6)[0]), 1)

    def test_refusals(self):
        for images, options in (([swatch(1, 65, 1)], {}), ([swatch(65, 1, 1)], {}),
                                ([swatch(2, 2, 1, 2, 3, 4)], dict(colors=4)),
                                ([np.zeros((0, 4), "u4")], {}), ([np.zeros((2, 2), "f4")], {}),
                                ([swatch(1, 1, 1)], dict(groups=[])),
                                ([swatch(1, 1, 1)], dict(colors=257)),
                                ([swatch(1, 1, 1)], dict(row_align=48))):
            with self.assertRaises((ValueError, TypeError)):
                pack_pages(images, size=(64, 64), **options)


if __name__ == "__main__":
    unittest.main()
