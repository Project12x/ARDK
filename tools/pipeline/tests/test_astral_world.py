import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS))
import astral_world


BAY = dict(id="bay", slot=0, width=512, height=224, viewWidth=320, viewHeight=224)
PEAK = dict(id="peak_2", slot=15, width=1, height=32767, viewWidth=1, viewHeight=123)


def package(levels):
    return json.dumps(dict(schema="astral-world/1", levels=levels), sort_keys=True).encode()


class World(unittest.TestCase):
    def test_isolated_cli_and_reorder(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "world.json"
            output = Path(directory) / "world_levels.h"
            command = [sys.executable, "-I", "-B", TOOLS / "astral_world.py", source]
            expected = (b'#include "md_world.h"\n'
                        b'static const MdLevel astral_level_bay = {0,512,224,320,224};\n'
                        b'static const MdLevel astral_level_peak_2 = {15,1,32767,1,123};\n')
            for levels in [[BAY, PEAK], [PEAK, BAY]]:
                source.write_bytes(package(levels))
                subprocess.run([*command, output], check=True)
                self.assertEqual(output.read_bytes(), expected)
            self.assertEqual(subprocess.run([*command, source], capture_output=True).returncode, 2)
            self.assertEqual(source.read_bytes(), package([PEAK, BAY]))
            source.write_bytes(package([dict(BAY, viewHeight=225)]))
            self.assertEqual(subprocess.run([*command, output], capture_output=True).returncode, 2)
            self.assertEqual(output.read_bytes(), expected)

    def test_identity_and_size(self):
        levels = [dict(BAY, id=f"a{i:031d}", slot=i) for i in range(16)]
        self.assertEqual(astral_world.header(package(levels)).count("static const"), 16)
        for rows in [[], levels + [BAY], None, {}, [None], [{}], [dict(BAY, extra=1)],
                     [BAY, dict(PEAK, id="bay")], [BAY, dict(PEAK, slot=0)]]:
            with self.assertRaises(ValueError):
                astral_world.header(package(rows))
        for name in ["", "a" * 33, "A", "0a", "é", "a-b", "a\n", None]:
            with self.assertRaises(ValueError):
                astral_world.header(package([dict(BAY, id=name)]))

    def test_numeric_bounds(self):
        for field in ("slot", "width", "height", "viewWidth", "viewHeight"):
            invalid = [-1, 16] if field == "slot" else [0, 32768]
            for value in [*invalid, True, 1.0, None, "1"]:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    astral_world.header(package([{**BAY, field: value}]))
        for level in [dict(BAY, viewWidth=513), dict(BAY, viewHeight=225)]:
            with self.assertRaises(ValueError):
                astral_world.header(package([level]))

    def test_document(self):
        good = package([BAY])
        for data in [b'null', b'\xff', good + b' ' * 1048576, good.replace(b'/1', b'/2'),
                     b'{"extra":0,' + good[1:], b'{"levels":[],' + good[1:],
                     good.replace(b'"slot":', b'"slot":1,"slot":')]:
            with self.assertRaises(ValueError):
                astral_world.header(data)
