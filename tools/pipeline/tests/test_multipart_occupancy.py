"""Per-cel band occupancy records against per-rectangle band charging (Python and C)."""

import os
import random
import shutil
import subprocess
import tempfile
import unittest

from pipeline.multipart import compile_character, emit_header, report
from pipeline.multipart import occupancy as occ
from pipeline.tests.test_multipart import ASTRAL, SPEC, _sheet


def _random_cel(rng):
    oy = rng.randrange(-40, 8)
    rects = []
    for _ in range(rng.randrange(1, 7)):
        h = rng.randrange(1, 5)
        rects.append((rng.randrange(-32, 32), oy + 8 * rng.randrange(0, 6), rng.randrange(1, 5), h, 0))
    return rects


class OccupancyTest(unittest.TestCase):
    def test_record_equals_per_rect_at_every_alignment(self):
        rng = random.Random(27)
        checked = clipped = 0
        for _ in range(400):
            rects = _random_cel(rng)
            rec = occ.cel_record(rects)
            for top in range(-48, 240):
                if occ.record_valid(rec, top):
                    self.assertEqual(occ.apply_record(rec, top), occ.per_rect(rects, top, rec[0]))
                    checked += 1
                else:
                    clipped += 1
        self.assertGreater(checked, 50000)
        self.assertGreater(clipped, 10000)

    def test_overlap_and_capacity_edges(self):
        # Two rectangles on one row and a tall one: charges add per band.
        rects = [(0, 0, 4, 1, 0), (32, 0, 4, 1, 0), (0, 8, 2, 4, 0)]
        rec = occ.cel_record(rects)
        self.assertEqual(rec, (0, [2 * 516, 514, 514, 514, 514], [0, 2 * 516, 0, 0, 0, 514][1:]))
        self.assertEqual(occ.apply_record(rec, 16), {2: 1032, 3: 514, 4: 514, 5: 514, 6: 514})
        # Misaligned: band 3 holds rows 0 and 1 of the cel.
        self.assertEqual(occ.apply_record(rec, 17), occ.per_rect(rects, 17, 0))
        self.assertTrue(occ.record_valid(rec, 224 - 40))
        self.assertFalse(occ.record_valid(rec, 224 - 39))
        self.assertFalse(occ.record_valid(rec, -1))
        with self.assertRaises(ValueError):
            occ.cel_record([(0, 0, 1, 1, 0), (0, 3, 1, 1, 0)])

    def test_dedupe_and_report(self):
        d = tempfile.mkdtemp()
        try:
            _sheet(os.path.join(d, "sheet.png"))
            ch = compile_character(SPEC, d)
            records, index, words, _ = occ.occupancy_table(ch.cels)
            self.assertEqual(len(index), len(ch.cels))
            self.assertLessEqual(len(records), len(ch.cels))
            data = report(ch)["occupancy"]
            self.assertEqual(data["rom_bytes"], 2 * (len(words) + len(index)))
            self.assertEqual(emit_header(ch), emit_header(ch, occupancy_tables=False))
            self.assertNotIn("_occ", emit_header(ch))
        finally:
            shutil.rmtree(d)

    @unittest.skipUnless(shutil.which("gcc") and os.path.isdir(os.path.join(ASTRAL, "inc")),
                         "gcc and an Astral MD checkout are needed for the C check")
    def test_emitted_tables_match_band_build(self):
        d = tempfile.mkdtemp()
        try:
            _sheet(os.path.join(d, "sheet.png"))
            ch = compile_character(SPEC, d)
            with open(os.path.join(d, "probe.h"), "w") as f:
                f.write(emit_header(ch, occupancy_tables=True))
            main = """#include <stdio.h>
#include <string.h>
#include "probe.h"
int main(void) {
  long checked = 0, bad = 0;
  for (unsigned c = 0; c < sizeof probe_cel_occ / sizeof probe_cel_occ[0]; ++c) {
    const u16 *r = probe_occ + probe_cel_occ[c];
    const s16 oy = (s16)r[0]; const u16 rows = r[1];
    const u16 *T = r + 2, *E = r + 2 + rows;
    const MdMpCel *cel = &probe_cels[c];
    for (int top = 0; top + 8 * rows <= 224; ++top) {
      VDPSprite s[8]; SatBandBudget want, got;
      for (unsigned i = 0; i < cel->rect_count; ++i) {
        const MdPackedAnimSprite *q = &probe_rects[cel->rect_first + i];
        s[i].y = (s16)(top + q->y - oy + 128); s[i].size = q->size; s[i].x = 200;
      }
      sat_build_band_budget(&want, s, cel->rect_count);
      memset(&got, 0, sizeof got);
      const u16 base = (u16)top >> 3;
      for (u16 j = 0; j < rows; ++j) got.charge[base + j] += T[j];
      if (top & 7) for (u16 j = 1; j <= rows; ++j) got.charge[base + j] += E[j - 1];
      bad += memcmp(&want, &got, sizeof got) != 0; ++checked;
    }
  }
  printf("%ld %ld\\n", checked, bad);
  return 0;
}
"""
            src, exe = os.path.join(d, "main.c"), os.path.join(d, "occ.exe")
            with open(src, "w") as f:
                f.write(main)
            subprocess.run(["gcc", "-std=c99", "-Wall", "-Werror", "-Wno-unused-variable", "-I", d,
                            "-I", os.path.join(ASTRAL, "tools", "host_tests", "stubs"),
                            "-I", os.path.join(ASTRAL, "inc"), src,
                            os.path.join(ASTRAL, "src", "sat_budget.c"), "-o", exe], check=True)
            checked, bad = map(int, subprocess.run([exe], check=True, capture_output=True,
                                                   text=True).stdout.split())
            self.assertGreater(checked, 500)
            self.assertEqual(bad, 0)
        finally:
            shutil.rmtree(d)


if __name__ == "__main__":
    unittest.main()
