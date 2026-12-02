from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from genesis_scroll_tilt import compile_tilt


class ScrollTiltTests(unittest.TestCase):
    def test_neutral_and_angular_reversal(self):
        neutral, clockwise, counterclockwise = compile_tilt([0, 800, -800])
        self.assertEqual(neutral, ((0,) * 224, (0,) * 20))
        self.assertEqual(clockwise[0][112], 0)
        self.assertEqual((clockwise[0][0], clockwise[0][-1]), (16, -16))
        self.assertEqual((clockwise[1][0], clockwise[1][-1]), (21, -21))
        for plus, minus in zip(clockwise, counterclockwise):
            self.assertEqual(plus, tuple(-value for value in minus))

    def test_off_center_pivot_is_stationary(self):
        ((rows, columns),) = compile_tilt([600], 72, 90)
        self.assertEqual(rows[90], 0)
        self.assertEqual(columns[4], 0)
        self.assertEqual((columns[3], columns[5]), (2, -2))
        self.assertGreater(rows[60], 0)
        self.assertLess(rows[120], 0)

    def test_rejects_out_of_bounds_angles_and_viewport(self):
        for angles in ([], [801], [True], [1.5], [0] * 257):
            with self.subTest(angles=angles), self.assertRaises(ValueError):
                compile_tilt(angles)
        for x, y in ((320, 112), (160, -1), (1.5, 100)):
            with self.subTest(x=x, y=y), self.assertRaises(ValueError):
                compile_tilt([0], x, y)


if __name__ == "__main__":
    unittest.main()
