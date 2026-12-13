from pathlib import Path
import sys
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pipeline.genesis_animation_pack import pack_animation


def frame(size, patches):
    image = Image.new("P", size)
    for x, y, width, height, ink in patches:
        image.paste(ink, (x, y, x + width, y + height))
    return image


def reconstruct(patterns, sprites, size):
    width, height = size
    pixels = bytearray(width * height)
    for sprite in sprites:
        for column in range(sprite.width):
            for row in range(sprite.height):
                tile = sprite.tile + column * sprite.height + row
                for py in range(8):
                    for px in range(8):
                        packed = patterns[tile * 32 + py * 4 + px // 2]
                        ink = (packed >> 4) if px % 2 == 0 else (packed & 15)
                        x, y = sprite.x + column * 8 + px, sprite.y + row * 8 + py
                        if ink:
                            if not (0 <= x < width and 0 <= y < height):
                                raise AssertionError("Nonzero sprite pixel covers the transparent border")
                            pixels[y * width + x] = ink
    return bytes(pixels)


class GenesisAnimationPackTests(unittest.TestCase):
    def test_sprite_pages_keep_padding_and_native_stride(self):
        from pipeline.genesis_animation_pack import pack_sprite_pages
        blank = frame((16, 16), [])
        page = frame((16, 16), [(0, 8, 8, 8, 3), (8, 0, 8, 8, 9)])
        self.assertEqual(pack_sprite_pages([blank, page]),
                         (bytes(128), bytes(32)+bytes([51])*32+bytes([153])*32+bytes(32)))
        for invalid in (frame((8, 16), []), frame((16, 16), [(0, 0, 1, 1, 16)])):
            with self.assertRaises(ValueError):
                pack_sprite_pages([blank, invalid])

    def test_representations_preserve_alignment_and_pixels(self):
        from pipeline.genesis_animation_pack import pack_representations
        frames = [frame((32, 24), [(0, y, 24, 8, 3), (8, y+8, 16, 8, 5)])
                  for y in (0, 8)]
        full, small = pack_representations(frames, max_entries=3, compact_entries=1)
        self.assertIs(full.patterns, small.patterns)
        self.assertEqual(small.peak_total, 1)
        self.assertGreater(full.peak_total, small.peak_total)
        for layout in (full, small):
            for image, pose in zip(frames, layout.poses):
                self.assertEqual(image.tobytes(), reconstruct(layout.patterns, pose, image.size))
        narrow, compact = pack_representations(frames, max_entries=3, compact_entries=1, tile_budget=6)
        self.assertEqual((len(narrow.patterns), narrow.peak_total, compact.peak_total), (192, 2, 1))
        for layout in (narrow, compact):
            for image, pose in zip(frames, layout.poses):
                self.assertEqual(image.tobytes(), reconstruct(layout.patterns, pose, image.size))
        with self.assertRaises(ValueError):
            pack_representations(frames, max_entries=3, compact_entries=1, tile_budget=1)
        with self.assertRaises(ValueError):
            pack_representations(frames, max_entries=3, compact_entries=3)

    def test_column_major_pattern_and_off_grid_pose(self):
        image = frame((23, 29), (
            (3, 5, 8, 8, 1), (3, 13, 8, 8, 2), (11, 5, 8, 8, 3), (11, 13, 8, 8, 15),
        ))
        packed = pack_animation([image], reserve_total=79, reserve_sprites=19, reserve_columns=38)
        sprite, = packed.poses[0]
        self.assertEqual((sprite.x, sprite.y, sprite.width, sprite.height, sprite.tile), (3, 5, 2, 2, 0))
        self.assertEqual(packed.patterns, bytes([0x11] * 32 + [0x22] * 32 + [0x33] * 32 + [0xFF] * 32))
        self.assertEqual(reconstruct(packed.patterns, packed.poses[0], image.size), image.tobytes())
        self.assertEqual((packed.peak_total, packed.peak_line_sprites, packed.peak_line_columns), (1, 1, 2))

    def test_motion_and_transparent_pose_reuse_one_run(self):
        images = [frame((61, 31), patches) for patches in (
            ((1, 2, 5, 5, 6),), (), ((52, 22, 5, 5, 6),), ((1, 2, 5, 5, 6),),
        )]
        packed = pack_animation(images, reserve_total=79, reserve_sprites=19, reserve_columns=39)
        self.assertEqual(len(packed.patterns), 32)
        self.assertEqual([len(pose) for pose in packed.poses], [1, 0, 1, 1])
        self.assertEqual([reconstruct(packed.patterns, pose, image.size) for image, pose in zip(images, packed.poses)],
                         [image.tobytes() for image in images])
        self.assertEqual(packed, pack_animation(images, reserve_total=79, reserve_sprites=19, reserve_columns=39))
        self.assertTrue(all(sum(layout.selected for layout in pose) == 1 for pose in packed.layout_choices))

    def test_peak_is_measured_for_each_covered_scanline(self):
        image = frame((64, 35), ((1, 2, 8, 15, 4), (51, 2, 8, 15, 5)))
        packed = pack_animation([image], reserve_total=78, reserve_sprites=18, reserve_columns=38)
        pose = packed.poses[0]
        self.assertEqual((packed.peak_total, packed.peak_line_sprites, packed.peak_line_columns), (2, 2, 2))
        self.assertEqual(reconstruct(packed.patterns, pose, image.size), image.tobytes())
        self.assertEqual(packed.sprite_peak_lines[0], (0, 2))
        self.assertIn((0, 17), packed.column_peak_lines)
        for reservations in (dict(reserve_total=79), dict(reserve_sprites=19), dict(reserve_columns=39)):
            with self.subTest(reservations=reservations):
                with self.assertRaisesRegex(ValueError, "pose 0"):
                    pack_animation([image], **reservations)

    def test_empty_pose_spends_no_capacity(self):
        packed = pack_animation([Image.new("P", (9, 11))], reserve_total=80, reserve_sprites=20, reserve_columns=40)
        self.assertEqual((packed.patterns, packed.poses), (b"", ((),)))
        self.assertEqual((packed.peak_total, packed.peak_line_sprites, packed.peak_line_columns), (0, 0, 0))

    def test_nonindexed_or_out_of_range_sources_are_rejected(self):
        for frames in (
            [], [Image.new("RGB", (8, 8))],
            [Image.new("P", (8, 8)), Image.new("P", (8, 9))],
            [frame((8, 8), ((0, 0, 1, 1, 16),))],
            [Image.new("P", (513, 8))],
        ):
            with self.subTest(frames=frames):
                with self.assertRaises(ValueError):
                    pack_animation(frames)
        for reservation in (-1, 21, True):
            with self.subTest(reservation=reservation):
                with self.assertRaises(ValueError):
                    pack_animation([Image.new("P", (8, 8))], reserve_sprites=reservation)


if __name__ == "__main__":
    unittest.main()
