"""Offline character authoring checks. No GUI or external renderer."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from character import read
from character_desk import save, studio_take


class DeskTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "character.json"
        self.path.write_text(json.dumps({"schema": "md-character/1", "name": "hero",
             "clips": {"step": [{"ticks": 2, "pose": 0, "attach": [3, -2]}]}}))
        self.before = self.path.read_bytes()
        self.doc = read(self.path)
        self.doc["clips"]["step"][0]["attach"][0] += 3

    def test_atomic_save_and_stale_source(self):
        after = save(self.path, self.before, self.doc)
        with self.assertRaises(ValueError):
            save(self.path, self.before, self.doc)
        self.assertEqual(self.path.read_bytes(), after)

    def test_take_keeps_independent_saved_marker(self):
        out = self.path.parent / "take"
        Image.new("RGBA", (16, 16), "white").save(self.path.with_name("poses.png"))
        studio_take(self.doc, self.path, "step", out)
        frame = json.loads((out / "motion.rig.json").read_bytes())["frames"][0]
        self.assertEqual(frame["Reference"], [67, 62])
        self.assertEqual(frame["Attach"], [70, 62])
        self.assertEqual(self.path.read_bytes(), self.before)
