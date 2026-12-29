from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from word_delta import encode_word_delta


class WordDeltaTests(unittest.TestCase):
    def test_wire_format(self):
        # Two equal words stay inside the first run, three start a new one.
        current = bytes.fromhex("0000 1234 0000 0000 00ab 0000 0000 0000 cd00 0000")
        self.assertEqual(encode_word_delta(bytes(len(current)), current),
                         bytes.fromhex("0001 0004 1234 0000 0000 00ab 0003 0001 cd00"))
        self.assertEqual(encode_word_delta(current, current), b"")

    def test_strip_replay(self):
        old = bytes(range(256)) * 20
        for stride in (1, 4, 7, 129, 5119):
            new = bytes(x ^ (i % stride == 0) for i, x in enumerate(old))
            patch = encode_word_delta(old, new)
            resident = bytearray(old)
            pos = dst = 0
            while pos < len(patch):
                skip, count = struct.unpack_from(">HH", patch, pos)
                self.assertGreater(count, 0)
                pos += 4
                dst += 2 * skip
                self.assertLessEqual(dst + 2 * count, len(old))
                self.assertLessEqual(pos + 2 * count, len(patch))
                resident[dst:dst + 2 * count] = patch[pos:pos + 2 * count]
                dst += 2 * count
                pos += 2 * count
            self.assertEqual(resident, new)
            self.assertLessEqual(len(patch), 5124)

    def test_word_limits(self):
        old = bytes(65535 * 2)
        self.assertEqual(encode_word_delta(old, old[:-2] + b"ab"), b"\xff\xfe\x00\x01ab")
        self.assertEqual(len(encode_word_delta(old, bytes(4) + b"ab" * 65533)), 131070)
        with self.assertRaisesRegex(ValueError, "encoded"):
            encode_word_delta(old, bytes(2) + b"ab" * 65534)

    def test_invalid_inputs(self):
        for left, right in ((0, 0), (1, 1), (2, 4), (131072, 131072)):
            with self.assertRaises(ValueError):
                encode_word_delta(bytes(left), bytes(right))
        with self.assertRaises(TypeError):
            encode_word_delta(b"ab", "ab")
