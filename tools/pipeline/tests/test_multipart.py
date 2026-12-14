"""Multipart character compiler: structure checks, packing, attachment, C parity."""

import copy
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from PIL import Image, ImageDraw

from pipeline.multipart import SpecError, compile_character, emit_header, report, validate
from pipeline.multipart.model import Simulation

ASTRAL = os.environ.get("ASTRAL_MD_ROOT", os.path.join(os.path.dirname(__file__), *[".."] * 5, "astral-md"))


def _sheet(path):
    """Four 32x32 frames: legs a/b, torso, arm. Pivot convention in the spec."""
    im = Image.new("RGBA", (128, 32))
    d = ImageDraw.Draw(im)
    d.rectangle([4, 20, 11, 31], fill=(200, 40, 40, 255))      # legs a: hip at (8, 20)
    d.rectangle([36, 21, 43, 31], fill=(200, 40, 40, 255))     # legs b: hip at (40, 21) (bob)
    d.rectangle([68, 4, 79, 19], fill=(40, 40, 200, 255))      # torso: pivot (72, 20)
    d.rectangle([96, 14, 109, 17], fill=(240, 200, 40, 255))   # arm: shoulder (96, 16)
    im.save(path)


SPEC = {
    "name": "probe",
    "palette": [[200, 40, 40], [40, 40, 200], [240, 200, 40]],
    "sources": {"sheet": {"png": "sheet.png"}},
    "parts": [
        {"id": "legs", "channel": "legs", "sockets": ["hip"], "required": True,
         "tiers": ["full", "compact"]},
        {"id": "torso", "parent": "legs", "socket": "hip", "channel": "upper",
         "sockets": ["shoulder"], "required": True, "group": 1, "tiers": ["full", "compact"]},
        {"id": "arm", "parent": "torso", "socket": "shoulder", "channel": "upper",
         "sockets": ["muzzle"], "group": 1, "rank": 0, "tiers": ["full"]},
    ],
    "cels": {
        "legs": [
            {"name": "a", "source": "sheet", "crop": [0, 0, 32, 32], "pivot": [8, 32], "sockets": {"hip": [8, 20]}},
            {"name": "b", "source": "sheet", "crop": [32, 0, 32, 32], "pivot": [40, 32], "sockets": {"hip": [40, 21]}},
        ],
        "torso": [{"name": "t", "source": "sheet", "crop": [64, 0, 32, 32], "pivot": [72, 20],
                   "sockets": {"shoulder": [80, 8]}}],
        "arm": [{"name": "fwd", "source": "sheet", "crop": [96, 0, 32, 32], "pivot": [96, 16],
                 "sockets": {"muzzle": [110, 16]}},
                {"name": "up", "source": "sheet", "crop": [96, 0, 32, 32], "pivot": [96, 16],
                 "sockets": {"muzzle": [110, 16]}, "rotate": {"degrees": 90, "about": [96, 16]}}],
    },
    "channels": [
        {"id": "legs", "poses": [{"name": "a", "cels": {"legs": "a"}}, {"name": "b", "cels": {"legs": "b"}}]},
        {"id": "upper", "poses": [{"name": "fwd", "cels": {"torso": "t", "arm": "fwd"}},
                                  {"name": "up", "cels": {"torso": "t", "arm": "up"}}]},
    ],
    "clips": [
        {"name": "run", "channel": "legs", "loop": True, "frames": [{"pose": "a", "ticks": 3}, {"pose": "b", "ticks": 3, "dy": -1}]},
        {"name": "aim_fwd", "channel": "upper", "loop": True, "frames": [{"pose": "fwd", "ticks": 8}]},
        {"name": "aim_up", "channel": "upper", "loop": True, "frames": [{"pose": "up", "ticks": 8}]},
        {"name": "recoil", "channel": "upper", "frames": [{"pose": "fwd", "ticks": 2, "dx": -2}]},
    ],
    "draw": ["arm", "torso", "legs"],
    "previews": [{"name": "run_fire", "clips": {"legs": "run", "upper": "aim_fwd"}, "ticks": 12,
                  "events": [{"tick": 4, "overlay": {"upper": "recoil"}},
                             {"tick": 8, "play": {"upper": "aim_up"}, "mode": "sync"}]}],
}


class MultipartTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        _sheet(os.path.join(self.dir, "sheet.png"))
        self.spec = copy.deepcopy(SPEC)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_structure_errors(self):
        bad = copy.deepcopy(SPEC)
        bad["parts"][0]["parent"], bad["parts"][0]["socket"] = "arm", "muzzle"
        with self.assertRaisesRegex(SpecError, "cycle"):
            validate(bad)
        bad = copy.deepcopy(SPEC)
        bad["parts"][2]["socket"] = "elbow"
        with self.assertRaisesRegex(SpecError, "no socket"):
            validate(bad)
        bad = copy.deepcopy(SPEC)
        bad["channels"][0]["poses"][0]["cels"]["arm"] = "fwd"
        with self.assertRaisesRegex(SpecError, "not on channel"):
            validate(bad)
        self.assertEqual(validate(SPEC), ["legs", "torso", "arm"])

    def test_packing_is_pivot_relative_and_shared(self):
        ch = compile_character(self.spec, self.dir)
        legs = ch.cel("legs", "a")
        # Legs ink x 4..11, y 20..31: one 8x16 rect starting 4 px left of the pivot.
        self.assertEqual(legs.rects, [(-4, -12, 1, 2, 0)])
        self.assertEqual(legs.sockets, [(0, -12)])
        # legs a and b differ in height only by a pixel row; the torso is unique.
        self.assertLess(len(ch.bank) // 8, sum(c.tiles for c in ch.cels) + 1)
        up = ch.cel("arm", "up")
        self.assertEqual(up.sockets, [(0, -14)])  # 90 degrees counter-clockwise
        self.assertTrue(any("interim art" in w for w in ch.warnings))

    def test_detached_part_is_reported(self):
        self.spec["cels"]["torso"][0]["sockets"]["shoulder"] = [90, 0]
        data = report(compile_character(self.spec, self.dir))
        self.assertTrue(any("arm detached from torso" in w for w in data["warnings"]))
        clean = report(compile_character(copy.deepcopy(SPEC), self.dir))
        self.assertFalse(any("detached" in w for w in clean["warnings"]))
        p = clean["previews"][0]
        self.assertLessEqual(p["peak_line_sprites"], 20)
        self.assertGreater(p["distinct_cel_combinations"], 2)

    def test_model_flip_mirrors_anchors(self):
        sim = Simulation(compile_character(self.spec, self.dir))
        right = sim.run(SPEC["previews"][0], 0).frames
        left = sim.run(SPEC["previews"][0], 1).frames
        for (_, _, _, a), (_, _, _, b) in zip(right, left):
            for name in a:
                self.assertEqual((-a[name][0], a[name][1]), b[name])

    @unittest.skipUnless(shutil.which("gcc") and os.path.isdir(os.path.join(ASTRAL, "inc")),
                         "gcc and an Astral MD checkout are needed for the C parity check")
    def test_c_contract_matches_model(self):
        ch = compile_character(self.spec, self.dir)
        with open(os.path.join(self.dir, "probe.h"), "w") as f:
            f.write(emit_header(ch))
        events = SPEC["previews"][0]["events"]
        main = """#include <stdio.h>
#include "probe.h"
static u16 tile(void *c, const MdMpActor *a, u8 p, u16 cel) { (void)c; (void)a; (void)p; return cel; }
int main(void) {
  static const u16 pal[4] = {0};
  MdMpPresent ps = {tile, 0, pal, -64, -72, 0, 224, 30};
  VDPSprite sat[80];
  for (int facing = 0; facing < 2; ++facing) {
    const u8 start[2] = {PROBE_CLIP_RUN, PROBE_CLIP_AIM_FWD};
    MdMpActor a; md_mp_init(&a, &probe_def, start, 0, 0, facing);
    for (int t = 0; t < 12; ++t) {
      if (t == 4) md_mp_overlay(&a, PROBE_CH_UPPER, PROBE_CLIP_RECOIL);
      if (t == 8) md_mp_play(&a, PROBE_CH_UPPER, PROBE_CLIP_AIM_UP, MD_MP_SYNC);
      md_mp_stage(&a, &ps, sat, 0, 80, 0); md_mp_publish(&a);
      s16 x, y; md_mp_anchor(&a, PROBE_ARM, PROBE_ARM_MUZZLE, &x, &y);
      printf("%d %d %d %d\\n", facing, t, x, y);
      md_mp_tick(&a);
    }
  }
  return 0;
}
"""
        assert events[0]["tick"] == 4 and events[1]["tick"] == 8
        src = os.path.join(self.dir, "main.c")
        with open(src, "w") as f:
            f.write(main)
        exe = os.path.join(self.dir, "probe.exe")
        subprocess.run(["gcc", "-std=c99", "-Wall", "-Werror", "-I", self.dir,
                        "-I", os.path.join(ASTRAL, "tools", "host_tests", "stubs"),
                        "-I", os.path.join(ASTRAL, "inc"), src,
                        os.path.join(ASTRAL, "src", "sat_budget.c"), "-o", exe], check=True)
        lines = subprocess.run([exe], check=True, capture_output=True, text=True).stdout.split()
        got = [tuple(int(v) for v in lines[i:i + 4]) for i in range(0, len(lines), 4)]
        sim = Simulation(ch)
        want = []
        for facing in (0, 1):
            for tick, _, _, anchors in sim.run(SPEC["previews"][0], facing).frames:
                want.append((facing, tick) + anchors["arm.muzzle"])
        self.assertEqual(got, want)


if __name__ == "__main__":
    unittest.main()
