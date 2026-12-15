import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from genesis_anim_layers import export_layers


class Layers(unittest.TestCase):
    def test_shared_rows(self):
        out = export_layers("actor", [(0, False), (1, True)], [[0,1],[4,5],[0,1]], 6)
        self.assertIn("actor_offsets[] = {\n    0, 2, 0,", out)
        self.assertIn("actor_cels[] = {\n    0, 1, 4, 5,", out)
        self.assertIn("actor_bases[] = {\n    0, 6,", out)

    def test_bounds(self):
        export_layers("actor", [(255, True)], [[255]], 256)
        for dirs in ([], [(0, 1)], [(-1, True)], [(256, False)]):
            with self.assertRaises(ValueError):
                export_layers("actor", dirs, [[1]], 256)
        for rows in ([], [[]], [[True]], [[0], [1,2]], [[-1]], [[4]]):
            with self.assertRaises(ValueError):
                export_layers("actor", [(0, False)], rows, 4)
