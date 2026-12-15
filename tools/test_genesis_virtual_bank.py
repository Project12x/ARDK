"""Virtual bank compiler: default output, canonical poses and lookahead metadata."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pipeline.genesis_virtual_bank import (canonical_frames, emit_bank, pack_bank,
                                           route_cost, transition_cost)


def tile(v):
    return bytes([v]) * 32


class VirtualBankTest(unittest.TestCase):
    def setUp(self):
        a = tile(1) + tile(2) + tile(3) + tile(4)
        b = tile(1) + tile(5) + tile(6) + tile(4)
        self.walk = [a, b, b, a, tile(7) * 4, tile(7) * 4]

    def test_round_trip_and_rejections(self):
        tiles, ids, size = pack_bank(self.walk)
        self.assertEqual(size, 4)
        for i, frame in enumerate(self.walk):
            self.assertEqual(b"".join(tiles[j*32:(j+1)*32] for j in ids[i*4:(i+1)*4]), frame)
        for bad in ([], [b""], [tile(1), tile(1)[:16]], [tile(1), tile(1) * 2]):
            with self.assertRaises(ValueError):
                pack_bank(bad)

    def test_default_header_has_no_metadata(self):
        text = emit_bank(self.walk, "walk")
        self.assertIn("WALK_FRAMES = 6", text)
        self.assertNotIn("_canon", text)
        self.assertNotIn("LOGICAL", text)

    def test_canonical_poses_dedupe_ids(self):
        unique, canon = canonical_frames(self.walk)
        self.assertEqual(canon, (0, 1, 1, 0, 2, 2))
        self.assertEqual(len(unique), 3)
        text = emit_bank(self.walk, "walk", canonical=True)
        self.assertIn("WALK_FRAMES = 3", text)
        self.assertIn("WALK_LOGICAL = 6", text)
        self.assertRegex(text, r"walk_canon\[\] = \{\n    0, 1, 1, 0, 2, 2,")
        # Fewer index words in ROM than the logical sequence.
        ids = re.search(r"walk_ids\[\] = \{([^}]*)\}", text).group(1)
        self.assertEqual(len(ids.replace(",", " ").split()), 12)

    def test_lookahead_metadata(self):
        text = emit_bank(self.walk, "walk", canonical=True,
                         holds=[11, 11, 11, 11, 3, 3], successors=[1, 2, 3, 4, 5, 0])
        self.assertIn("static const u8 walk_hold[]", text)
        self.assertIn("static const u16 walk_next[]", text)
        for holds, nxt in (([0] * 6, None), ([1] * 5, None), (None, [6] * 6), (None, [0] * 5)):
            with self.assertRaises(ValueError):
                emit_bank(self.walk, "walk", holds=holds, successors=nxt)

    def test_transition_cost_matches_selective_runs(self):
        _, ids, size = pack_bank(self.walk[:2])
        # Tiles 1 and 2 change, with consecutive dictionary indices: one run.
        self.assertEqual(transition_cost(ids, size, 0, 1), (2, 1))
        self.assertEqual(transition_cost(ids, size, 0, 0), (0, 0))
        # 0->1 one run of two; 1->0 one run of two; 0->2 four runs because a
        # repeated tile is not consecutive; 2->0 one run of four.
        text = emit_bank(self.walk, "walk", canonical=True)
        self.assertIn("Sequence transfer: 12 tiles in 7 runs, full pages 16 tiles.", text)

    def test_route_tracks_hidden_page_and_held_frames(self):
        _, ids, size = pack_bank(self.walk)
        # Frame 0 is visible. First load writes all of frame 1 to the
        # unknown page. Returning to 0 then 1 reuses both resident pages.
        self.assertEqual(route_cost(ids, size, [0, 0]), (0, 0))
        self.assertEqual(route_cost(ids, size, [0, 1, 1, 0, 1]), (4, 3))
        self.assertEqual(route_cost(ids, size, [1, 0, 1], burst=1), (4, 4))
        # Nonsequential 4 overwrites 0. Target 2 matches hidden frame 1.
        self.assertEqual(route_cost(ids, size, [1, 4, 2]), (8, 7))
        # A matching tile between changed neighbours splits a run.
        self.assertEqual(route_cost((0, 1, 2, 3, 4, 5, 3, 1, 4), 3, [1, 2]), (5, 3))

    def test_pack_runs_weights_repeated_edges_over_first_load(self):
        a, b, c = tile(1), tile(2), tile(3)
        frames = [a+b+c, a+c+b, b+c+a]
        route = [1] + [0, 1, 2] * 4
        tiles, ids, size = pack_bank(frames, run_route=iter(route), burst=3)
        original, first, _ = pack_bank(frames)
        _, cold, _ = pack_bank(frames, run_route=[1], burst=3)
        self.assertEqual(route_cost(first, size, route, burst=3), (27, 20))
        self.assertEqual(route_cost(cold, size, route, burst=3), (27, 25))
        self.assertEqual(route_cost(ids, size, route, burst=3), (27, 16))
        self.assertEqual((len(tiles), len(ids)), (len(original), len(first)))
        self.assertEqual(b"".join(tiles[i*32:(i+1)*32] for i in ids), b"".join(frames))
        self.assertEqual(pack_bank(frames, run_route=route, burst=3), (tiles, ids, size))

    def test_fallback_respects_burst_and_byte_order(self):
        a, b, c = tile(1), tile(2), tile(3)
        frames = [a+b+c, a+b+c, b+c+a]
        route = [2, 1, 0, 1, 2]
        # A three-tile chain saves a run, but a burst cap of two erases it.
        original = emit_bank(frames, "turn")
        self.assertNotEqual(emit_bank(frames, "turn", run_route=route, burst=3), original)
        for burst in (1, 2):
            self.assertEqual(emit_bank(frames, "turn", run_route=route, burst=burst), original)
        self.assertEqual(emit_bank(frames, "turn", run_route=[]), original)

    def test_canonical_route_uses_logical_indices_and_raw_is_unchanged(self):
        a, b, c = tile(1), tile(2), tile(3)
        frames = [a+b+c, a+b+c, a+c+b]
        options = dict(canonical=True, holds=[1, 2, 3], successors=[1, 2, 0])
        route = [2, 1, 0, 1, 2]
        text = emit_bank(frames, "turn", run_route=route, **options)
        self.assertIn("turn_ids[] = {\n    0, 2, 1, 0, 1, 2,", text)
        for key, values in (("canon", "0, 0, 1"), ("hold", "1, 2, 3"), ("next", "1, 2, 0")):
            self.assertIn(f"turn_{key}[] = {{\n    {values},", text)
        self.assertEqual(emit_bank(frames, "turn", raw=True, run_route=route, **options),
                         emit_bank(frames, "turn", raw=True, **options))

    def test_route_rejections(self):
        for route in (1, [-1], [6], [1.5], [True]):
            with self.assertRaises(ValueError):
                pack_bank(self.walk, run_route=route)
        for burst in (0, -1, 65536, 1.5, True):
            with self.assertRaises(ValueError):
                emit_bank(self.walk, "walk", canonical=True, run_route=[1], burst=burst)
        for ids, size in (((), 1), ((0,), 0), ((0,), 2), ((65535,), 1)):
            with self.assertRaises(ValueError):
                route_cost(ids, size, [0])

    def test_raw_spans(self):
        text = emit_bank(self.walk, "walk", canonical=True, raw=True)
        self.assertIn("walk_raw[] __attribute__((aligned(32)))", text)
        self.assertNotIn("walk_tiles[]", text)
        self.assertIn("{ 0, walk_ids, WALK_TILES, WALK_FRAMES, walk_raw }", text)
        # 0->1 span 2, 1->0 span 2, 0->2 span 4, 2->0 span 4; 3 frames of 128 bytes.
        self.assertIn("Raw spans: 12 tiles in one run per change; ROM 384 bytes vs dictionary 224.", text)
        words = re.search(r"walk_raw\[\][^{]*\{([^}]*)\}", text).group(1)
        self.assertEqual(len(words.replace(",", " ").split()), 3 * 4 * 8)


if __name__ == "__main__":
    unittest.main()
