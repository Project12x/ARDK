import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from rig_export import export_rig


def flight():
    wing = [(0, 0, 4, 4, "WING_BASE", 0, 2, True),
            (32, 0, 3, 4, "WING_BASE", 16, 2, True),
            (0, 32, 4, 2, "WING_BASE", 28, 2, True),
            (32, 32, 3, 2, "WING_BASE", 36, 2, True)]
    ribs = [[(0, y, 2, 4, "PLUME_BASE", i * 16 + y // 4, 2, True)
             for y in (0, 32)] for i in range(10)]
    body = [(0, 0, 4, 4, "BIRD_BASE", 0, 2, True),
            (32, 0, 4, 4, "BIRD_BASE", 16, 2, True),
            (0, 32, 4, 1, "BIRD_BASE", 32, 2, True),
            (32, 32, 4, 1, "BIRD_BASE", 36, 2, True)]
    return [wing, *ribs, body]


class RigExport(unittest.TestCase):
    def test_moving_anchors(self):
        header = export_rig("flight", flight())
        for key, value in (("PIECES", 28), ("ENTRIES", 14), ("COLUMNS", 35)):
            self.assertIn(f"#define FLIGHT_{key} {value}\n", header)
        self.assertEqual(header.count("md_rig_put("), 28)
        # Width and sprite peaks can be on distinct lines in one anchor.
        narrow = (0, -8, 1, 1, 0, 0, 0, False)
        wide = (0, 0, 4, 1, 0, 0, 0, False)
        header = export_rig("a", [[narrow, narrow, wide], [(0, 70, *wide[2:])]])
        self.assertIn("A_ENTRIES 3\n", header)
        self.assertIn("A_COLUMNS 8\n", header)

    def test_invalid_geometry(self):
        piece = (0, 0, 2, 2, 2040, 4, 3, False)
        export_rig("valid", [[piece]])
        for index, bad in enumerate((32768, -32769, 0, 5, 2041, -1, 4, 1)):
            with self.subTest(index=index), self.assertRaises(ValueError):
                export_rig("bad", [[piece[:index] + (bad,) + piece[index + 1:]]])
        for groups in ([], [[]], [[piece] * 81], [[piece[:-1]]],
                       [[(*piece[:4], "BASE+4", *piece[5:])]]):
            with self.assertRaises(ValueError):
                export_rig("bad", groups)
        with self.assertRaises(ValueError):
            export_rig("bad-name", [[piece]])

    @unittest.skipUnless(shutil.which("gcc") and os.environ.get("ASTRAL_MD_ROOT"),
                         "Set ASTRAL_MD_ROOT and provide gcc to test the Astral writer")
    def test_sdk_writer(self):
        sdk = Path(os.environ["ASTRAL_MD_ROOT"]).resolve()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "flight.h").write_text(export_rig("flight", flight()), encoding="ascii")
            (root / "check.c").write_text("""
#include <assert.h>
#define WING_BASE 100
#define PLUME_BASE 200
#include "flight.h"
int main(void) {
    VDPSprite sat[32] = {0};
    MdRigAnchor a[12] = {{0}};
    assert(!md_rig_fits(2, 80, FLIGHT_PIECES, FLIGHT_ENTRIES, FLIGHT_COLUMNS));
    assert(md_rig_fits(0, 80, FLIGHT_PIECES+2, FLIGHT_ENTRIES+1, FLIGHT_COLUMNS+4));
    sat[1].link = 2;
    sat[30].link = 77;
    assert(flight_emit(sat, 2, a) == 30);
    assert(sat[1].link == 2 && sat[30].link == 77);
    for (int i = 2; i < 30; ++i) assert(sat[i].link == i + 1);
    assert(sat[3].size == 11 && sat[3].x == 160 && sat[3].attribut == (0xc000 | 116));
    assert(sat[29].size == 12 && sat[29].attribut == (0xc000 | 2044));
    a[0].x = -128;
    a[1].y = -32;
    a[11].x = 320;
    sat[21].link = 66;
    assert(flight_emit(sat, 2, a) == 21);
    assert(sat[2].y == 128 && sat[2].attribut == (0xc000 | 208));
    assert(sat[20].link == 21 && sat[21].link == 66);
}
""", encoding="ascii")
            exe = root / "check.exe"
            cmd = ["gcc", "-std=c11", "-Wall", "-Werror", "-I", sdk / "tools/host_tests/stubs",
                   "-I", sdk / "inc", root / "check.c", "-o", exe]
            subprocess.run([*cmd, "-DBIRD_BASE=2008"], check=True)
            subprocess.run([exe], check=True)
            bad = subprocess.run([*cmd, "-DBIRD_BASE=2009"], capture_output=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn(b"BIRD_BASE tile range", bad.stderr)
