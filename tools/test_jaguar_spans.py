import unittest
from struct import pack

from jaguar_spans import aperture, column_bounds, split_steps


class SpanTests(unittest.TestCase):
    def test_bands(self):
        raw = bytes([0, 1, 2, 0, 1, 0, 2, 0, 2, 2, 2, 2, 0, 0, 0, 0])
        self.assertEqual(column_bounds(raw, 4), bytes([1,3,0,3,0,4,4,0]))
        self.assertEqual(aperture(raw, 4, 1, 3), (1, 4))
        self.assertIsNone(aperture(raw[:12], 4, 2, 3))
        with self.assertRaises(ValueError):
            aperture(raw, 4, 0, 5)
        with self.assertRaises(ValueError):
            column_bounds(raw, 3)

    def test_dma_round_trip(self):
        records = bytearray()
        for axis in range(2):
            for yaw in range(3):
                for phase in range(4):
                    for row in range(5):
                        records.extend(pack(">iiI", -phase, 10*yaw+row-32*axis, 0xff000000+row))
        starts, steps = split_steps(records, 3, 4, 5)
        out = bytearray()
        for i in range(120):
            j = 8*((i//20)%3*5 + i%5) + 4*(i//60)
            out.extend(starts[i*8:i*8+4]+steps[j:j+4]+starts[i*8+4:i*8+8])
        self.assertEqual(out, records)
        records[64] ^= 1
        with self.assertRaises(ValueError):
            split_steps(records, 3, 4, 5)


if __name__ == "__main__":
    unittest.main()
