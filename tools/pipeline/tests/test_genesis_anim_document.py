import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from genesis_anim_document import export_document
from animation_fsm import AnimationFSM
from genesis_anim_tree import export_tree


class Documents(unittest.TestCase):
    def setUp(self):
        self.m = {"frames": [[1, 4, 0], [1, 1, 2]]}
        self.doc = dict(name="wolf", initial_state="wait", metadata={"flags": {}},
                        states=[dict(name="wait", metadata=self.m), dict(name="hold")])

    def test_parity_and_zero_fill(self):
        original = export_tree(AnimationFSM.from_dict(self.doc), {})
        self.assertEqual(export_document(self.doc), original)
        self.m["tracks"] = {"lift": [[-128,127],[1,2]]}
        header = export_document(self.doc)
        self.assertTrue(header.startswith(original))
        self.assertIn("{-128, 127},\n    {1, 2},\n    {0, 0},", header)

    def test_reject_invalid_tracks(self):
        for key, row in (("x", []), ("x", [[1,128]]*2), ("x", [[True,1]]*2),
                         ("x;", [[1,2]]*2), ("nodes", [[1,2]]*2)):
            self.m["tracks"] = {key: row}
            with self.assertRaises(ValueError):
                export_document(self.doc)
