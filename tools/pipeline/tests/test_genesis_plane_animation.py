import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pipeline.genesis_animation_pack import pack_plane_animation


def raster(tiles):
    return b"".join(tile[y:y+8] for y in range(0, 64, 8) for tile in tiles)


class PlaneStreamTest(unittest.TestCase):
    def test_round_trip_arbitrary_seek_and_flips(self):
        a = bytes(range(8)) * 8
        b, c = bytes([9])*64, bytes([10])*64
        frames = [raster([a, b, a[::-1]]), raster([a, c, a]), raster([a, b, a])]
        clip = pack_plane_animation(frames, 24, 8, tile_budget=3)
        self.assertEqual((clip.page_tiles, clip.bank_ids, clip.spans), (1, (0, 1, 0), ((1, 2),)))
        for i in (2, 1, 0):
            chars = clip.resident + clip.banks[clip.bank_ids[i]]
            words = clip.initial[:1] + clip.patches[i]
            tiles = []
            for word in words:
                offset = (word & 2047)*32
                px = bytes(v for byte in chars[offset:offset+32] for v in (byte >> 4, byte & 15))
                tiles.append(bytes(px[(y ^ (7 if word & 4096 else 0))*8 +
                                      (x ^ (7 if word & 2048 else 0))]
                                   for y in range(8) for x in range(8)))
            self.assertEqual(raster(tiles), frames[i])
        with self.assertRaisesRegex(ValueError, "3 slots"):
            pack_plane_animation(frames, 24, 8, tile_budget=2)

    def test_screen_body_and_row_boundaries(self):
        blank = bytes(320*224)
        moving = bytearray(blank)
        moving[319], moving[320*8] = 5, 6
        moving2 = bytes(7 if x else 0 for x in moving)
        moving3 = bytes(8 if x else 0 for x in moving)
        clip = pack_plane_animation([blank, bytes(moving), moving2, moving3], 320, 224)
        self.assertEqual(clip.spans, ((39, 1), (40, 1)))
        self.assertEqual(clip.banks[0], b"")
        self.assertEqual(len(clip.resident), 32)
        self.assertEqual(clip.page_tiles, 2)
        self.assertEqual(pack_plane_animation([blank, moving2], 320, 224).page_tiles, 0)
        self.assertFalse(pack_plane_animation([blank], 320, 224).spans)

    def test_invalid_inputs(self):
        for bad in ([], [bytes(63)], [bytes([16])*64]):
            with self.assertRaises(ValueError):
                pack_plane_animation(bad, 8, 8)
