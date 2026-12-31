"""Run with python -B -m unittest discover -s tools/pipeline/tests -p test_studio_animation.py."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import studio_animation as bridge


class Timing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.args = SimpleNamespace(tree=root/"test.json", assembly=root/"preview.json",
            folder=root/"studio", output=root/"candidate.json", recipe=None,
            state="move", ticks=[1, 3], view=0, phase=0)
        self.meta = dict(frames=[[0, 2, 1], [1, 2, 0]], tracks={"lift": [[1, -2], [0, 0]]})
        self.doc = dict(name="actor", initial_state="move", metadata={"flags": {}},
                        states=[dict(name="move", metadata=self.meta)])
        part = dict(image="body", x=0, y=0, flipX=True, tracks=["lift"])
        self.bank = dict(schema="ardk-assembly-1", filename="test.json", document=self.doc,
            images={"body": dict(rows=["10"], palette=["000000", "ff0000"])},
            views=[dict(name="left", forward=[-1, 0], poses={"0": [part], "1": [part]})])
        bridge.write(self.args.tree, self.doc)
        bridge.write(self.args.assembly, self.bank)

    def studio(self, args, action, clip, *rest):
        if action == "--select":
            return {"pixel_review": {"ok": True}}
        sha = bridge.digest
        revision = bridge.sha256((sha(args.folder/"motion.sprite.json") +
                                  sha(args.folder/"actor.png")).encode()).hexdigest()
        timing = [2, 2] if clip == "motion/1" else self.args.ticks
        clips = [dict(name=f"Cell {i}", duration_ms=t*1000/60) for i, t in enumerate(timing)]
        return dict(revision=revision, clip=clip, tracks=[dict(clips=clips)])

    def test_named_entry_ticks(self):
        self.doc["metadata"]["cues"] = dict(strike=1, counter=32768, unused=2)
        self.meta["frames"] = [[0, 2, 32768], [1, 2, 32769]]
        self.meta["windows"] = [2, 2]
        self.args.tree.write_text(json.dumps(self.doc))
        self.args.assembly.write_text(json.dumps(self.bank))
        # Exercise the receipt without generating art or invoking Godot.
        digest = bridge.digest
        def fixture_digest(path):
            return "0" * 64 if path.name == "actor.png" else digest(path)

        with patch.object(bridge, "digest", fixture_digest), patch.object(bridge, "sheet"), \
                patch.object(bridge, "model"), patch.object(bridge, "studio", self.studio), \
                patch("builtins.print") as output:
            bridge.prepare(self.args)
            bridge.review(self.args)
        receipt = json.loads(output.call_args.args[0])
        self.assertEqual(receipt["cue_ticks"], {
            "strike": {"before": [2], "after": [1]},
            "counter": {"before": [0, 2], "after": [0, 1]}})
        self.meta["frames"] = [[0, 1, 32768], [1, 3, 32769]]
        self.assertEqual(bridge.read(self.args.output), self.doc)
        expected = bridge.export_document(self.doc)
        self.assertEqual(receipt["header"], bridge.sha256(expected.encode()).hexdigest())

    def test_pivot_and_return(self):
        bridge.prepare(self.args)
        budget = bridge.read(self.args.folder / "md-budget.json")
        self.assertEqual(budget["sheet_sha256"], bridge.digest(self.args.folder / "actor.png"))
        self.assertEqual(budget["frames"], [dict(sprites=1, line_sprites=1,
            line_columns=1, tiles=1, dma_bytes=32)] * 2)
        self.assertEqual(bridge.pressure([(0, 33, 33), (39, 8, 8)]),
            dict(sprites=5, line_sprites=3, line_columns=6, tiles=26, dma_bytes=832))
        with bridge.Image.open(self.args.folder/"actor.png") as im:
            self.assertEqual(im.getpixel((64, 62)), (255, 0, 0, 255))
            self.assertEqual(im.getpixel((193, 64)), (255, 0, 0, 255))
        with patch.object(bridge, "studio", self.studio):
            bridge.review(self.args)
            with self.assertRaises(FileExistsError):
                bridge.review(self.args)
        self.assertEqual(bridge.read(self.args.tree), self.doc)
        self.meta["frames"] = [[0, 1, 1], [1, 3, 0]]
        self.assertEqual(bridge.read(self.args.output), self.doc)

    def test_stale_or_changed_total(self):
        self.args.ticks = [1, 4]
        with self.assertRaisesRegex(ValueError, "total"):
            bridge.prepare(self.args)
        self.args.ticks = [1, 3]
        bridge.prepare(self.args)
        with patch.object(bridge, "studio", self.studio):
            self.args.ticks = [1, 4]
            with self.assertRaisesRegex(ValueError, "total"):
                bridge.review(self.args)
            self.args.ticks = [1, 3]
            self.args.tree.write_text(json.dumps(self.doc))
            with self.assertRaisesRegex(ValueError, "Stale"):
                bridge.review(self.args)
        self.assertFalse(self.args.output.exists())
