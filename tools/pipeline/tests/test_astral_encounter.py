import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS))
import astral_encounter


ROW = dict(y=32, x=96, at=0, duration=100, halfHeight=5, halfWidth=4, kind=3)


def package(rows):
    return json.dumps({"schema": "astral-encounter/1", "rows": rows}).encode()


class Encounter(unittest.TestCase):
    def test_cli_order_and_file_safety(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "rows.json"
            output = Path(directory) / "rows.h"
            command = [sys.executable, "-I", "-B", TOOLS / "astral_encounter.py", source]
            data = package([ROW, dict(ROW, kind=1), dict(ROW, at=65534, duration=1)])
            source.write_bytes(data)
            subprocess.run([*command, output], check=True)
            expected = (b'#include "md_encounter.h"\nstatic const MdEncounterRow astral_rows[] = {\n'
                        b'    {0, 100, 3, 96, 32, 4, 5},\n'
                        b'    {0, 100, 1, 96, 32, 4, 5},\n'
                        b'    {65534, 1, 3, 96, 32, 4, 5},\n};\n#define ASTRAL_ROW_COUNT 3u\n')
            self.assertEqual(output.read_bytes(), expected)
            self.assertEqual(subprocess.run([*command, source], capture_output=True).returncode, 2)
            self.assertEqual(source.read_bytes(), data)
            source.write_bytes(package([dict(ROW, at=1), ROW]))
            self.assertEqual(subprocess.run([*command, output], capture_output=True).returncode, 2)
            self.assertEqual(output.read_bytes(), expected)

    def test_limits(self):
        first = dict(ROW, duration=65535, kind=255, x=-32768, y=32767, halfWidth=1, halfHeight=127)
        self.assertIn("ASTRAL_ROW_COUNT 128u", astral_encounter.header(package([first] * 128)))
        for field, invalid in {
            "at": [-1, 65535], "duration": [0, 65536], "kind": [0, 256],
            "x": [-32769, 32768], "y": [-32769, 32768],
            "halfWidth": [0, 128], "halfHeight": [0, 128],
        }.items():
            for value in [*invalid, True, 1.0, "1", None]:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    astral_encounter.header(package([{**ROW, field: value}]))
        for rows in [[], [ROW] * 129, {}, [None], [{}], [dict(ROW, extra=1)],
                     [dict(ROW, at=65534, duration=2)]]:
            with self.assertRaises(ValueError):
                astral_encounter.header(package(rows))

    def test_strict_json(self):
        good = package([ROW])
        for data in [b'null', b'\xff', good + b" " * 1048576, good.replace(b"/1", b"/2"),
                     b'{"extra":0,' + good[1:], b'{"rows":[],' + good[1:],
                     good.replace(b'"x":', b'"x":1,"x":')]:
            with self.assertRaises(ValueError):
                astral_encounter.header(data)
