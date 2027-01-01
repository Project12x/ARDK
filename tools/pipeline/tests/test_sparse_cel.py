"""Decode the emitted pattern planes at their actual object positions."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sparse_cel import pack_8x16, reduce_registered


class SparseCel(unittest.TestCase):
    def check_cover(self, rows, limit, **options):
        h, w = len(rows), len(rows[0])
        pixels = memoryview(b"".join(rows)).cast("B", shape=(h, w))
        for src in (pixels, pixels[::-1]):
            objects = pack_8x16(src, limit=limit, **options)
            self.assertLessEqual(len(objects), limit)
            decoded = [bytearray(w) for _ in range(h)]
            for x, y, patterns in objects:
                self.assertEqual(len(patterns), 64)
                for j in range(16):
                    for i in range(8):
                        value = sum(((patterns[4*j+b] >> (7-i)) & 1) << b for b in range(4))
                        if value:
                            self.assertTrue(0 <= y+j < h and 0 <= x+i < w)
                            self.assertEqual(decoded[y+j][x+i], 0)
                            decoded[y+j][x+i] = value
            self.assertEqual(b"".join(decoded), src.tobytes())

    def test_joint_grid(self):
        # One long arm and one long leg approach different canvas edges.
        # Extending either must not move the torso or rescale the other.
        for w, h in [(60, 12), (12, 60), (60, 60)]:
            src = memoryview(bytearray(w*h)).cast("B", shape=(h, w))
            for y in range(h):
                for x in range(w):
                    if x < 8 and y < 8:
                        src[y, x] = 3
                    elif 4 <= x < 8 or 4 <= y < 8:
                        src[y, x] = 14
            x, y, view = reduce_registered(src, pivot=(4, 4), scale=(1, 4))
            self.assertEqual((x, y, view.shape), (-1, -1, (h//4, w//4)))
            self.assertEqual(view[0, 0], 3)
            self.assertEqual(view[1, 1], 3)
            self.assertEqual(view[1, -1], 14)
            self.assertEqual(view[-1, 1], 14)

    def test_line_priority(self):
        # Eight slots on row ten. Two disjoint objects under a seven-slot
        # rival must not both extend their transparent margins through it.
        rows = [bytearray(16) for _ in range(16)]
        rows[0][0] = 9
        rows[1][15] = 12
        pixels = memoryview(b"".join(rows)).cast("B", shape=(16, 16))

        def crowded(ys):
            return sum(y <= 10 < y + 16 for y in ys)

        original = pack_8x16(pixels, limit=2)
        optimized = pack_8x16(pixels, limit=2, line_cost=crowded)
        self.assertLess(crowded([o.y for o in optimized]), crowded([o.y for o in original]))
        self.assertLessEqual(7 + crowded([o.y for o in optimized]), 8)
        self.check_cover(rows, 2, line_cost=crowded)
        self.assertEqual(pack_8x16(pixels, limit=2), original)
        with self.assertRaises(ValueError):
            pack_8x16(pixels, line_cost=True)

    def test_phase(self):
        src = memoryview(bytes([7])*100).cast("B", shape=(10, 10))
        x, y, view = reduce_registered(src, pivot=(5, 5), scale=(11, 50))
        self.assertEqual((x, y, view.shape), (-2, -2, (4, 4)))
        self.assertEqual(view.tobytes(), bytes([0]*4 + [0,7,7,0]*2 + [0]*4))
        for scale in ((1, 0), (2, 1), (0, 2), (True, 1)):
            with self.assertRaises(ValueError):
                reduce_registered(src, pivot=(0, 0), scale=scale)

    def test_reach(self):
        rows = [bytearray(53) for _ in range(44)]
        for y, row in enumerate(rows):
            row[11:22] = bytes([y % 15 + 1]) * 11
        rows[15][0:53] = bytes([14]) * 53
        rows[43][36] = 3
        self.check_cover(rows, 12)

    def test_stagger(self):
        # No single alignment of horizontal or vertical bands covers
        # these two intersecting rectangles in just two objects.
        rows = [bytearray(11) for _ in range(23)]
        for y in range(16):
            rows[y][0:8] = bytes([2]) * 8
            rows[y+7][3:11] = bytes([5]) * 8
        self.check_cover(rows, 2)
        self.check_cover(rows, 2, line_cost=lambda ys: sum(ys))

    def test_reject_instead_of_squeezing(self):
        pixels = memoryview(bytes([9]) * 9).cast("B", shape=(1, 9))
        for limit in (1, 0, 65, True):
            with self.assertRaises(ValueError):
                pack_8x16(pixels, limit=limit)
        with self.assertRaises(ValueError):
            pack_8x16(memoryview(b"\x10").cast("B", shape=(1, 1)))
        self.assertEqual(pack_8x16(memoryview(bytes(9)).cast("B", shape=(3, 3))), [])
