import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS))
import astral_actions


CAST = dict(id="cast", mask=16, mode="pressed")


def package(bindings):
    return json.dumps(dict(schema="astral-actions/1", bindings=bindings)).encode()


class Actions(unittest.TestCase):
    def test_isolated_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "actions.json"
            output = Path(directory) / "bindings.h"
            command = [sys.executable, "-I", "-B", TOOLS / "astral_actions.py", source]
            data = package([CAST, dict(id="run_2", mask=1, mode="held"),
                            dict(id="stop", mask=65535, mode="released")])
            source.write_bytes(data)
            subprocess.run([*command, output], check=True)
            expected = (b'#include "md_actions.h"\n'
                        b'#define ASTRAL_CAST(pad,prev) md_action_pressed((pad),(prev),16u)\n'
                        b'#define ASTRAL_RUN_2(pad,prev) md_action_held((pad),(prev),1u)\n'
                        b'#define ASTRAL_STOP(pad,prev) md_action_released((pad),(prev),65535u)\n')
            self.assertEqual(output.read_bytes(), expected)
            self.assertEqual(subprocess.run([*command, source], capture_output=True).returncode, 2)
            self.assertEqual(source.read_bytes(), data)
            source.write_bytes(package([CAST, CAST]))
            self.assertEqual(subprocess.run([*command, output], capture_output=True).returncode, 2)
            self.assertEqual(output.read_bytes(), expected)

    def test_binding_limits(self):
        bindings = [dict(CAST, id=f"a{i:031d}") for i in range(16)]
        self.assertEqual(astral_actions.header(package(bindings)).count("#define "), 16)
        for rows in [[], bindings + [CAST], [CAST, CAST], None, {}, [None], [{}],
                     [dict(CAST, other=0)]]:
            with self.assertRaises(ValueError):
                astral_actions.header(package(rows))
        for key, values in {
            "id": [None, "", "a" * 33, "0a", "A", "é", "a-b", "a\n", "a)"],
            "mask": [0, -1, 65536, True, 1.0, "16", None],
            "mode": [None, [], "press", "Held", "held()"],
        }.items():
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    astral_actions.header(package([{**CAST, key: value}]))

    def test_document(self):
        good = package([CAST])
        for data in [b'null', b'\xff', good + b' ' * 1048576, good.replace(b'/1', b'/2'),
                     b'{"extra":0,' + good[1:], b'{"bindings":[],' + good[1:],
                     good.replace(b'"mask":', b'"mask":1,"mask":')]:
            with self.assertRaises(ValueError):
                astral_actions.header(data)
