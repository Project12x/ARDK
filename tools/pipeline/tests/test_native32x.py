"""Synthetic fixtures only; ARDK tools directory must be on PYTHONPATH."""
import json
import importlib.util
import struct
import sys
import tempfile
import unittest
from pathlib import Path

# Load the backend from the same checkout as this test.
import pipeline
_here = Path(__file__).resolve()
_backend_spec = importlib.util.spec_from_file_location("pipeline.native32x", _here.parents[1] / "native32x.py")
native32x = importlib.util.module_from_spec(_backend_spec)
sys.modules[_backend_spec.name] = native32x
_backend_spec.loader.exec_module(native32x)
_cli_spec = importlib.util.spec_from_file_location("staged_convert_native32x", _here.parents[2] / "convert_native32x.py")
convert_native32x = importlib.util.module_from_spec(_cli_spec)
sys.modules[_cli_spec.name] = convert_native32x
_cli_spec.loader.exec_module(convert_native32x)


class Native32xTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.atlas = bytes([0, 1, 7, 15] * 16) + bytes([0, 200] * 32)
        self.atlas_path = self.root / "source.bin"
        self.atlas_path.write_bytes(self.atlas)
        self.manifest = {"schema": native32x.SCHEMA, "atlas_sha256": native32x.sha(self.atlas),
                         "frames": [{"id": 2, "name": "walk", "records": [{"tile": 1, "x": -2, "y": 3, "rank": 14,
                                      "flip": 3, "palette_base": 55},
                                     {"tile": 0, "x": 4, "y": -5, "rank": 2,
                                      "flip": 0, "palette_base": 112}]},
                                    {"id": 0, "name": "idle", "records": []}]}
        self.revision = "a" * 40

    def tearDown(self):
        self.temp.cleanup()

    def write_manifest(self):
        raw = json.dumps(self.manifest, separators=(",", ":")).encode()
        path = self.root / "manifest.json"
        path.write_bytes(raw)
        return path, native32x.sha(raw)

    def convert(self):
        path, digest = self.write_manifest()
        return native32x.convert(path, digest, self.atlas_path, self.revision)

    def test_exact_order_and_big_endian_record_bytes(self):
        bundle = self.convert()
        self.assertEqual(bundle.atlas, self.atlas)
        self.assertEqual(bundle.records, struct.pack(">IhhBBBBIhhBBBB", 64, -2, 3, 14, 3, 55, 200,
                                                     0, 4, -5, 2, 0, 112, 15))
        self.assertEqual(bundle.frames, struct.pack(">IHHIHHIHH", 24, 0, 0, 0xffffffff, 0, 0, 0, 2, 0))
        metadata = json.loads(bundle.metadata)
        self.assertEqual(metadata["schema"], "ardk.native32x.sprite.v2")
        self.assertEqual(metadata["format_version"], 2)
        self.assertEqual(metadata["record_count"], 2)
        self.assertEqual(metadata["frame_count"], 2)
        self.assertEqual(metadata["frame_table_entries"], 3)
        self.assertEqual(metadata["frame_names"], {"0": "idle", "2": "walk"})
        self.assertEqual(metadata["frames_sha256"], native32x.sha(bundle.frames))
        self.assertEqual(metadata["backend_module_sha256"], native32x.sha(Path(native32x.__file__).read_bytes()))
        self.assertEqual(metadata["companion_cli_sha256"], native32x.sha(Path(convert_native32x.__file__).read_bytes()))
        self.assertEqual(bundle, self.convert())

    def test_source_pin_and_palette_range_fail_closed(self):
        self.manifest["atlas_sha256"] = "0" * 64
        with self.assertRaisesRegex(native32x.FormatError, "SHA-256 mismatch"):
            self.convert()
        self.manifest["atlas_sha256"] = native32x.sha(self.atlas)
        self.manifest["frames"][0]["records"][0]["palette_base"] = 56
        with self.assertRaisesRegex(native32x.FormatError, "palette index range"):
            self.convert()

    def test_invalid_tile_flags_rank_and_fields(self):
        for field, value in (("tile", 2), ("flip", 4), ("rank", 7), ("x", True)):
            with self.subTest(field=field):
                prior = self.manifest["frames"][0]["records"][0][field]
                self.manifest["frames"][0]["records"][0][field] = value
                with self.assertRaises(native32x.FormatError):
                    self.convert()
                self.manifest["frames"][0]["records"][0][field] = prior
        self.manifest["frames"][0]["records"][0]["unknown"] = 0
        with self.assertRaises(native32x.FormatError):
            self.convert()

    def test_manifest_hash_and_unaligned_atlas_rejected(self):
        path, _ = self.write_manifest()
        with self.assertRaises(native32x.ardk_scene.SnesGenesisSceneError):
            native32x.convert(path, "0" * 64, self.atlas_path, self.revision)
        self.atlas_path.write_bytes(b"x" * 63)
        self.manifest["atlas_sha256"] = native32x.sha(b"x" * 63)
        with self.assertRaisesRegex(native32x.FormatError, "complete"):
            self.convert()

    def test_duplicate_keys_and_parser_manifest_limit_rejected(self):
        path = self.root / "manifest.json"
        duplicate = b'{"schema":"one","schema":"two"}'
        path.write_bytes(duplicate)
        with self.assertRaisesRegex(native32x.ardk_scene.SnesGenesisSceneError, "duplicate"):
            native32x.convert(path, native32x.sha(duplicate), self.atlas_path, self.revision)
        too_large = b" " * (native32x.ardk_scene.DEFAULT_MAX_MANIFEST_BYTES + 1)
        path.write_bytes(too_large)
        with self.assertRaisesRegex(native32x.ardk_scene.SnesGenesisSceneError, "limit"):
            native32x.convert(path, native32x.sha(too_large), self.atlas_path, self.revision)

    def test_record_limit_and_untrusted_shapes(self):
        record = self.manifest["frames"][0]["records"][1]
        self.manifest["frames"][0]["records"] = [record] * native32x.MAX_RECORDS
        self.assertEqual(len(self.convert().records), native32x.MAX_RECORDS * native32x.RECORD.size)
        self.manifest["frames"][0]["records"].append(record)
        with self.assertRaisesRegex(native32x.FormatError, "bounded"):
            self.convert()
        self.manifest["frames"][0]["records"] = [None]
        with self.assertRaisesRegex(native32x.FormatError, "missing or unexpected"):
            self.convert()

    def test_duplicate_or_out_of_bounds_frames_fail(self):
        for key, value in (("id", 2), ("name", "walk"), ("id", 2048), ("id", True), ("name", "bad-name")):
            with self.subTest(key=key, value=value):
                prior = self.manifest["frames"][1][key]
                self.manifest["frames"][1][key] = value
                with self.assertRaises(native32x.FormatError):
                    self.convert()
                self.manifest["frames"][1][key] = prior
        self.manifest["frames"] = []
        with self.assertRaisesRegex(native32x.FormatError, "frames"):
            self.convert()

    def test_highest_sparse_id_has_constant_time_directory_entry(self):
        self.manifest["frames"][1]["id"] = native32x.MAX_FRAMES - 1
        bundle = self.convert()
        self.assertEqual(len(bundle.frames), native32x.MAX_FRAMES * native32x.FRAME.size)
        self.assertEqual(native32x.FRAME.unpack_from(bundle.frames, 8), (0xffffffff, 0, 0))
        self.assertEqual(native32x.FRAME.unpack_from(bundle.frames, (native32x.MAX_FRAMES - 1) * 8), (24, 0, 0))

    def test_empty_and_oversized_atlas_and_revision_rejected(self):
        for data in (b"", b"x" * (native32x.MAX_ATLAS_BYTES + 1)):
            self.atlas_path.write_bytes(data)
            self.manifest["atlas_sha256"] = native32x.sha(data)
            with self.assertRaisesRegex(native32x.FormatError, "complete"):
                self.convert()
        path, digest = self.write_manifest()
        for revision in ("x" * 40, None):
            with self.assertRaisesRegex(native32x.FormatError, "revision"):
                native32x.convert(path, digest, self.atlas_path, revision)

    def test_cli_dry_run_and_refuses_existing_output(self):
        path, digest = self.write_manifest()
        out = self.root / "out"
        args = ["--manifest", str(path), "--manifest-sha256", digest,
                "--atlas", str(self.atlas_path), "--ardk-revision", self.revision,
                "--output-dir", str(out)]
        self.assertEqual(convert_native32x.main(args), 0)
        self.assertFalse(out.exists())
        self.assertEqual(convert_native32x.main(args + ["--write"]), 0)
        self.assertEqual((out / "records.bin").read_bytes(), self.convert().records)
        self.assertEqual((out / "frames.bin").read_bytes(), self.convert().frames)
        self.assertEqual(convert_native32x.main(args + ["--write"]), 2)


if __name__ == "__main__":
    unittest.main()
