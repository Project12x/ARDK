"""In-memory index and registration contracts. No source images required."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from indexed_cel import indexed_bounds, pack_cel, pack_planes, pack_tiles
from pipeline.pce_format import encode_sprite_cell
from pipeline.snes_genesis_scene import decode_snes_planar_tile


def grid(height, width, values=None):
    return memoryview(bytes(height * width if values is None else values)).cast(
        "B", shape=(height, width))


class IndexedCel(unittest.TestCase):
    def test_virtualboy(self):
        values = [0, 1, 2, 3] * 2 + [3, 2, 1, 0] * 2 + [1] + [0] * 6 + [2] + [0] * 40
        self.assertEqual(pack_tiles(grid(8, 8, values), layout="virtualboy", depth=2),
                         bytes.fromhex("e4e41b1b018000000000000000000000"))
        quadrants = [(y // 8) * 2 + x // 8 for y in range(16) for x in range(16)]
        self.assertEqual(pack_tiles(grid(16, 16, quadrants), layout="virtualboy", depth=2),
                         b"".join(bytes([byte]) * 16 for byte in (0, 85, 170, 255)))
        for pixels, depth in ((grid(8, 8), 4), (grid(8, 8), 2.0), (grid(8, 9), 2),
                              (grid(9, 8), 2), (grid(8, 8, [4] * 64), 2)):
            with self.assertRaises(ValueError):
                pack_tiles(pixels, layout="virtualboy", depth=depth)

    def test_bounds(self):
        pixels = grid(3, 4, [0, 0, 0, 0, 0, 0, 0, 15, 0, 1, 0, 0])
        self.assertEqual(indexed_bounds(pixels), (1, 1, 4, 3))
        self.assertEqual(indexed_bounds(pixels[::-1]), (1, 0, 4, 2))
        self.assertIsNone(indexed_bounds(grid(2, 2)))
        with self.assertRaises(ValueError):
            indexed_bounds(grid(1, 1, [16]))

    def test_crop_registration_and_flip(self):
        pixels = grid(4, 5, bytes(5) + bytes.fromhex("00 01 02 0f 00 00 00 03 00 00") + bytes(5))
        for layout, pitch in (("packed", 2), ("saturn", 4), ("ps1", 8),
                              ("3do", 8), ("jaguar", 8)):
            for flip in (False, True):
                with self.subTest(layout=layout, flip=flip):
                    cel = pack_cel(pixels, pivot=(6, -2), layout=layout, flip=flip)
                    first = ("2f01" if flip else "210f") if layout == "ps1" else ("f210" if flip else "12f0")
                    second = "30" if layout == "ps1" else "03"
                    data = b"".join(bytes.fromhex(row).ljust(pitch, b"\0")
                                    for row in (first, second))
                    self.assertEqual(cel, (2 if flip else -5, 3, 3, 2, pitch, data))

    def test_full_canvas_and_blank(self):
        self.assertIsNone(pack_cel(grid(1, 17), layout="3do"))
        for layout, pitch in (("ps1", 12), ("3do", 12), ("jaguar", 16)):
            self.assertEqual(pack_cel(grid(1, 17), pivot=(-3, 0), layout=layout,
                                      trim=False, flip=True),
                             (-20, 0, 17, 1, pitch, bytes(pitch)))
        self.assertEqual(pack_cel(grid(1, 3, [0, 1, 2]), layout="packed",
                                  trim=False, flip=True).data, b"\x21\x00")

    def test_planes(self):
        pixels = grid(2, 16, [1] + [0] * 14 + [2, 4] + [0] * 14 + [8])
        self.assertEqual(pack_planes(pixels, layout="aga"),
                         bytes.fromhex("8000 0001 0000 0000 0000 0000 8000 0001"))
        self.assertEqual(pack_planes(pixels, layout="planar"),
                         bytes.fromhex("8000 0000 0001 0000 0000 8000 0000 0001"))

    def test_tiles(self):
        pixels = grid(8, 8, [1, 2, 4, 8, 0, 0, 0, 15] + [0] * 56)
        self.assertEqual(pack_tiles(pixels, layout="gamegear"),
                         bytes.fromhex("81 41 21 11") + bytes(28))
        self.assertEqual(pack_tiles(pixels, layout="snes"),
                         b"\x81\x41" + bytes(14) + b"\x21\x11" + bytes(14))
        for depth in (2, 4):
            values = [(i // 8 + 2 * (i // 128) + i * 7) % (1 << depth) for i in range(256)]
            data = pack_tiles(grid(16, 16, values), layout="snes", depth=depth)
            step = 8 * depth
            for i, base in enumerate((0, 8, 128, 136)):
                expected = tuple(values[base + y * 16 + x] for y in range(8) for x in range(8))
                self.assertEqual(decode_snes_planar_tile(data[i*step:(i+1)*step], depth), expected)

    def test_objects(self):
        pixels = grid(16, 16, [8] + [0] * 7 + [1, 2, 4, 8] + [0] * 243 + [1])
        neo = bytearray(128)
        neo[:4] = bytes.fromhex("01 04 02 08")
        neo[60] = 128
        neo[67] = 1
        self.assertEqual(pack_tiles(pixels, layout="neogeo"), neo)
        rows = [[(x * 3 + y + x // 16 + 2 * (y // 16)) % 16 for x in range(32)]
                for y in range(32)]
        expected = b"".join(encode_sprite_cell([row[x:x+16] for row in rows[y:y+16]])
                            for y in (0, 16) for x in (0, 16))
        self.assertEqual(pack_tiles(grid(32, 32, sum(rows, [])), layout="pce"), expected)

    def test_rejections(self):
        for bad in (b"", bytes(8), grid(1, 1, [16]), grid(1, 1, [255]),
                    memoryview(bytes(2)).cast("h", shape=(1, 1))):
            with self.assertRaises(ValueError):
                pack_cel(bad, layout="packed")
        with self.assertRaises(TypeError):
            pack_cel(grid(1, 1), layout="saturn", pivot=(0.5, 1))
        for layout, depth, pixels in (("snes", 2, grid(8, 8, [4] * 64)),
                                      ("snes", 4, grid(9, 8)), ("gamegear", 4, grid(8, 9)),
                                      ("pce", 4, grid(16, 8)), ("neogeo", 2, grid(16, 16)),
                                      ("other", 4, grid(8, 8))):
            with self.assertRaises(ValueError):
                pack_tiles(pixels, layout=layout, depth=depth)
        with self.assertRaises(ValueError):
            pack_planes(grid(1, 7), layout="aga")
