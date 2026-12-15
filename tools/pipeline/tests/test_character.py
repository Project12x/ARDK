import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import character


class Character(unittest.TestCase):
    def setUp(self):
        self.frame = dict(ticks=3, pose=2, event=4, hit=[15, -3, 8, 4], attach=[18, 1])
        self.doc = dict(schema="md-character/1", name="runner", clips={"reach": [self.frame]})

    def test_native_fields_and_duration(self):
        output = character.header(self.doc)
        self.assertIn("#define RUNNER_REACH_TICKS 3u", output)
        self.assertIn("{3, 2, 4, {15, -3, 8, 4}, {0, 0, 0, 0}, {18, 1}}", output)

    def test_reject_mistyped_or_unbounded_data(self):
        for key, value in (("ticks", True), ("ticks", 0), ("ticks", 256), ("pose", -1),
                           ("event", 65536), ("hit", [0, 0, 3, 0]), ("attach", [128, 2]),
                           ("hurt", [3]), ("events", 1)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                character.header(dict(self.doc, clips={"reach": [dict(self.frame, **{key: value})]}))
        with self.assertRaises(ValueError):
            json.loads('{"pose":1,"pose":2}', object_pairs_hook=character.distinct)
        for delta in (dict(name="bad-name"), dict(sources={"art": "D:/a.png"}),
                      dict(clips={"go": [self.frame], "GO": [self.frame]})):
            with self.assertRaises(ValueError):
                character.header(dict(self.doc, **delta))
