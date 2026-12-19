import json
from pathlib import Path
import subprocess
import sys
import tempfile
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

    def test_generated_names(self):
        for name, keys in (("runner", ("go", "go_frames")), ("RUNNER", ("GO_TICKS", "GO")),
                           ("ARDK", ("CHARACTER_ARDK_H",))):
            with self.subTest(keys=keys), self.assertRaises(ValueError):
                character.header(dict(self.doc, name=name, clips={key: [self.frame] for key in keys}))
        # A suffix alone causes no collision.
        character.header(dict(self.doc, clips={"go_frames": [self.frame]}))

    def test_cli_preserves_hardlinked_package(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "character.json"
            output = Path(directory) / "character.h"
            original = json.dumps(self.doc).encode()
            source.write_bytes(original)
            try:
                output.hardlink_to(source)
            except OSError as error:
                self.skipTest(f"Hard links unavailable: {error}")
            result = subprocess.run([sys.executable, "-I", "-B", character.__file__, source, output],
                                    capture_output=True)
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(result.returncode, 2)

    def test_cli_limits_and_stale_header(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "character.json"
            output = Path(directory) / "character.h"
            command = [sys.executable, "-I", "-B", character.__file__, source, output]
            frames = [dict(ticks=255, pose=65535, event=65535)] * 255
            source.write_text(json.dumps(dict(self.doc, clips={"reach": frames})), encoding="ascii")
            subprocess.run(command, check=True)
            expected = output.read_bytes()
            self.assertIn(b"#define RUNNER_REACH_TICKS 65025u", expected)
            self.assertEqual(expected.count(b"{255, 65535, 65535,"), 255)
            source.write_text(json.dumps(dict(self.doc, clips={"reach": frames + [self.frame]})),
                              encoding="ascii")
            self.assertEqual(subprocess.run(command, capture_output=True).returncode, 2)
            self.assertEqual(output.read_bytes(), expected)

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
