"""Run with python -B -m unittest discover -s tools/pipeline/tests -p test_author_animation.py."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import author_animation as bridge


class Author(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.args = SimpleNamespace(assembly=root / "bank.json", folder=root / "result",
            edited=root / "edit.png", state="run", split=0, pose=2, after_ticks=1,
            image="arm", replacement="reach", track=[("lift", "1", "-4", "3")])
        meta = dict(frames=[[0, 3, 7], [1, 1, 0]], windows=[3, 1], pulses=[1, 2],
                    tracks=dict(lift=[[1, 1], [2, 0]], jaw=[[5, 6], [7, 8]]))
        doc = dict(name="actor", initial_state="run", metadata=dict(flags={}),
                   states=[dict(name="run", metadata=meta)])
        arm = dict(image="arm", x=0, y=0, tracks=["lift"])
        back = dict(image="back", x=0, y=0)
        sprite = dict(rows=["210"], palette=["000000", "ff0000", "ff0000", "000000"])
        views = [dict(name="front", forward=[1, 0], poses={"0": [arm, back], "1": [back]}),
                 dict(name="rear", forward=[-1, 0], poses={"0": [back], "1": [arm]})]
        self.bank = dict(schema="ardk-assembly-1", filename="source.json", document=doc,
                         images=dict(arm=sprite, back=sprite), views=views)
        bridge.write(self.args.assembly, self.bank)
        self.image = Image.new("RGBA", (3, 1), (255, 0, 0, 255))
        self.image.putpixel((1, 0), (255, 0, 0, 0))
        self.image.putpixel((2, 0), (0, 0, 0, 255))
        self.image.save(self.args.edited)

    def test_split_and_reindex(self):
        bridge.apply(self.args)
        folder = self.args.folder
        bank = bridge.read(folder / "actor.assembly.json")
        self.assertEqual(bridge.read(self.args.assembly), self.bank)
        self.assertEqual(bridge.read(folder / bank["filename"]), bank["document"])
        part = bridge.read(folder / "part.json")
        self.assertEqual(part, dict(id="reach", **bank["images"]["reach"]))
        self.assertEqual(part["rows"], ["203"])
        front, rear = [v["poses"] for v in bank["views"]]
        self.assertEqual(front["0"][0]["image"], "arm")
        self.assertEqual([p["image"] for p in front["2"]], ["reach", "back"])
        self.assertEqual(rear["2"], rear["0"])
        meta = bridge.state_frames(bank["document"], "run")
        self.assertEqual(meta["frames"], [[0, 2, 7], [2, 1, 0], [1, 1, 0]])
        self.assertEqual(meta["windows"], [3, 3, 1])
        self.assertEqual(meta["pulses"], [1, 0, 2])
        self.assertEqual(meta["tracks"]["jaw"], [[5, 6], [5, 6], [7, 8]])
        self.assertEqual(meta["tracks"]["lift"], [[1, 1], [-4, 3], [2, 0]])
        with self.assertRaises(FileExistsError):
            bridge.apply(self.args)

    def test_errors_before_writes(self):
        for key, bad in (("pose", 1), ("replacement", "arm"), ("split", -1),
                         ("after_ticks", 3), ("track", [("jaw", 0, 128, 0)])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                bridge.apply(SimpleNamespace(**{**vars(self.args), key: bad}))
        for pixel in ((0, 0, 0, 127), (255, 0, 1, 255)):
            self.image.putpixel((0, 0), pixel)
            self.image.save(self.args.edited)
            with self.assertRaises(ValueError):
                bridge.apply(self.args)
        Image.new("RGBA", (1, 1)).save(self.args.edited)
        with self.assertRaises(ValueError):
            bridge.apply(self.args)
        self.assertFalse(self.args.folder.exists())

    def test_correction_without_split(self):
        self.args.add_track = ["grip"]
        self.args.track = [("grip", 1, -2, 5)]
        bridge.correct(self.args)
        doc = bridge.read(self.args.folder / "tree.json")
        meta = bridge.state_frames(doc, "run")
        self.assertEqual(meta["frames"], [[0, 3, 7], [1, 1, 0]])
        self.assertEqual(meta["tracks"]["grip"], [[0, 0], [-2, 5]])
