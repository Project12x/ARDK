"""Synthetic CPS3 cell fixtures; ARDK tools directory must be on PYTHONPATH."""
import contextlib
import io
import json
import struct
import tempfile
import unittest
from pathlib import Path

from PIL import Image

import pipeline  # noqa: F401  (loads the ARDK package the backend lives in)
from importers import cps3_cells

native32x = cps3_cells.native32x
REVISION = "a" * 40
TILE_ORIGINS = ((0, 0), (8, 0), (0, 8), (8, 8))


def sheet_pixels(width, height):
    """Deterministic indices: 0 at each 16x16 cell origin, else 1..136."""
    return [0 if x % 16 == 0 and y % 16 == 0 else 1 + (x % 16) * 8 + (y % 16)
            for y in range(height) for x in range(width)]


def save_sheet(path, width, height, pixels):
    """Save an 8bpp indexed sheet; a 256-entry palette keeps indices exact."""
    image = Image.new("P", (width, height))
    image.putpalette([level for index in range(256) for level in (index, index, index)])
    image.putdata(pixels)
    image.save(path)


def expected_tile(pixels, width, cell, cells_per_row, offset_x, offset_y):
    left = (cell % cells_per_row) * 16
    top = (cell // cells_per_row) * 16
    return bytes(pixels[(top + offset_y + row) * width + left + offset_x + column]
                 for row in range(8) for column in range(8))


class Cps3CellsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.pixels = sheet_pixels(16, 16)
        self.sheet = self.root / "walk.png"
        save_sheet(self.sheet, 16, 16, self.pixels)
        self.manifest = {
            "schema": cps3_cells.SCHEMA,
            "frames": [{"id": 0, "name": "walk", "palette_base": 64, "flip": 0,
                        "x": -8, "y": -32, "image": "walk.png"}],
        }

    def tearDown(self):
        self.temp.cleanup()

    def pin(self, manifest=None):
        raw = json.dumps(self.manifest if manifest is None else manifest,
                         separators=(",", ":")).encode()
        path = self.root / "cells.json"
        path.write_bytes(raw)
        return path, native32x.sha(raw)

    def run_import(self, manifest=None):
        path, digest = self.pin(manifest)
        return cps3_cells.convert(path, digest, REVISION)

    def test_sixteen_pixel_cell_splits_into_four_ordered_tiles(self):
        imported = self.run_import()
        atlas = b"".join(expected_tile(self.pixels, 16, 0, 1, dx, dy) for dx, dy in TILE_ORIGINS)
        self.assertEqual(imported.bundle.atlas, atlas)
        self.assertEqual(len(atlas), 4 * 64)
        expected = b"".join(struct.pack(">IhhBBBB", n * 64, x, y, 10, 0, 64, max(atlas[n * 64:(n + 1) * 64]))
                            for n, (x, y) in enumerate(((0, -24), (8, -24), (0, -16), (8, -16))))
        self.assertEqual(imported.bundle.records, expected)
        # Zero index is transparent and is not counted as a palette value.
        self.assertEqual(atlas[0], 0)
        self.assertEqual(max(atlas), 136)

    def test_multi_cell_sheet_keeps_cell_major_record_order(self):
        pixels = sheet_pixels(32, 16)
        save_sheet(self.sheet, 32, 16, pixels)
        imported = self.run_import()
        atlas = b"".join(expected_tile(pixels, 32, cell, 2, dx, dy)
                         for cell in range(2) for dx, dy in TILE_ORIGINS)
        self.assertEqual(imported.bundle.atlas, atlas)
        records = [native32x.RECORD.unpack_from(imported.bundle.records, n * 12) for n in range(8)]
        self.assertEqual([r[0] for r in records], [n * 64 for n in range(8)])
        self.assertEqual([(r[1], r[2]) for r in records],
                         [(0, -24), (8, -24), (0, -16), (8, -16),
                          (16, -24), (24, -24), (16, -16), (24, -16)])

    def test_manifest_fields_flip_base_and_hashes(self):
        self.manifest["frames"][0].update({"id": 3, "name": "punch", "flip": 3,
                                          "palette_base": 24, "rank": 14})
        imported = self.run_import()
        metadata = json.loads(imported.bundle.metadata)
        self.assertEqual(metadata["schema"], native32x.SCHEMA)
        self.assertEqual(metadata["atlas_sha256"], native32x.sha(imported.bundle.atlas))
        self.assertEqual(metadata["manifest_sha256"], native32x.sha(imported.manifest))
        self.assertEqual(metadata["record_count"], 4)
        self.assertEqual(metadata["tile_count"], 4)
        self.assertEqual(metadata["frame_names"], {"3": "punch"})
        self.assertEqual(metadata["frame_table_entries"], 4)
        self.assertEqual(len(imported.bundle.frames), 4 * native32x.FRAME.size)
        self.assertEqual(native32x.FRAME.unpack_from(imported.bundle.frames, 0), (0xffffffff, 0, 0))
        self.assertEqual(native32x.FRAME.unpack_from(imported.bundle.frames, 24), (0, 4, 0))
        maxima = []
        for n in range(4):
            _, _, _, rank, flip, base, maximum = native32x.RECORD.unpack_from(
                imported.bundle.records, n * 12)
            self.assertEqual((rank, flip, base), (14, 3, 24))
            maxima.append(maximum)
        self.assertEqual(maxima, [64, 128, 72, 136])
        derived = json.loads(imported.manifest)
        self.assertEqual(derived["atlas_sha256"], native32x.sha(imported.bundle.atlas))
        self.assertEqual(imported.manifest.count(b"\n"), 1)
        self.assertTrue(imported.manifest.endswith(b"\n"))
        self.assertEqual(self.run_import().bundle, imported.bundle)

    def test_palette_base_overflow_rejected_at_boundary(self):
        self.manifest["frames"][0]["palette_base"] = 120  # 136 + 120 == 256
        with self.assertRaisesRegex(cps3_cells.CellError, "0\\.\\.255 index range"):
            self.run_import()
        self.manifest["frames"][0]["palette_base"] = 119  # 136 + 119 == 255
        self.assertEqual(len(self.run_import().bundle.records), 4 * 12)

    def test_dry_run_writes_nothing_and_prints_the_derived_manifest(self):
        path, digest = self.pin()
        out = self.root / "out"
        before = sorted(p.name for p in self.root.iterdir())
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cps3_cells.main(["--input", str(path), "--input-sha256", digest,
                                    "--ardk-revision", REVISION, "--output-dir", str(out)])
        self.assertEqual(code, 0)
        self.assertIn("DRY RUN", stderr.getvalue())
        self.assertFalse(out.exists())
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), before)
        derived = json.loads(stdout.getvalue())
        self.assertEqual(derived["schema"], native32x.SCHEMA)
        self.assertEqual(derived["atlas_sha256"], native32x.sha(self.run_import().bundle.atlas))

    def test_write_matches_backend_output_for_the_same_input(self):
        path, digest = self.pin()
        out = self.root / "out"
        self.assertEqual(cps3_cells.main(["--input", str(path), "--input-sha256", digest,
                                          "--ardk-revision", REVISION,
                                          "--output-dir", str(out), "--write"]), 0)
        self.assertEqual(sorted(p.name for p in out.iterdir()),
                         ["atlas.bin", "frames.bin", "metadata.json",
                          "native32x_manifest.json", "records.bin"])

        atlas = b"".join(expected_tile(self.pixels, 16, 0, 1, dx, dy) for dx, dy in TILE_ORIGINS)
        records = [{"tile": n, "x": x, "y": y, "rank": 10, "flip": 0, "palette_base": 64}
                   for n, (x, y) in enumerate(((0, -24), (8, -24), (0, -16), (8, -16)))]
        expected_manifest = {"schema": native32x.SCHEMA, "atlas_sha256": native32x.sha(atlas),
                             "frames": [{"id": 0, "name": "walk", "records": records}]}
        raw = (json.dumps(expected_manifest, separators=(",", ":"), sort_keys=True) + "\n").encode()
        source = self.root / "source"
        source.mkdir()
        (source / "atlas.bin").write_bytes(atlas)
        (source / "manifest.json").write_bytes(raw)
        bundle = native32x.convert(source / "manifest.json", native32x.sha(raw),
                                   source / "atlas.bin", REVISION)

        self.assertEqual((out / "atlas.bin").read_bytes(), bundle.atlas)
        self.assertEqual((out / "records.bin").read_bytes(), bundle.records)
        self.assertEqual((out / "frames.bin").read_bytes(), bundle.frames)
        self.assertEqual((out / "native32x_manifest.json").read_bytes(), raw)
        written = json.loads((out / "metadata.json").read_bytes())
        self.assertEqual(written, json.loads(bundle.metadata))

    def test_write_refuses_an_existing_destination(self):
        path, digest = self.pin()
        out = self.root / "out"
        out.mkdir()
        with contextlib.redirect_stderr(io.StringIO()):
            code = cps3_cells.main(["--input", str(path), "--input-sha256", digest,
                                    "--ardk-revision", REVISION,
                                    "--output-dir", str(out), "--write"])
        self.assertEqual(code, 2)
        self.assertEqual(list(out.iterdir()), [])

    def test_malformed_sheets_and_manifests_fail_closed(self):
        save_sheet(self.sheet, 24, 16, [1] * (24 * 16))
        with self.assertRaisesRegex(cps3_cells.CellError, "multiple of 16"):
            self.run_import()

        image = Image.new("RGB", (16, 16))
        image.save(self.sheet)
        with self.assertRaisesRegex(cps3_cells.CellError, "8bpp indexed or grayscale"):
            self.run_import()

        self.manifest["frames"][0]["unknown"] = 1
        with self.assertRaises(native32x.FormatError):
            self.run_import()

        self.manifest["frames"][0].pop("unknown")
        self.manifest["frames"][0]["rank"] = 7
        with self.assertRaisesRegex(cps3_cells.CellError, "rank must be"):
            self.run_import()

        self.manifest["frames"][0]["rank"] = 10
        path, _ = self.pin()
        with self.assertRaises(native32x.ardk_scene.SnesGenesisSceneError):
            cps3_cells.convert(path, "0" * 64, REVISION)

    def test_record_limit_is_enforced_before_the_backend(self):
        save_sheet(self.sheet, 16, 16 * 513, [1] * (16 * 16 * 513))
        with self.assertRaisesRegex(cps3_cells.CellError, "2048 records"):
            self.run_import()

    def test_unsupported_or_empty_manifest_rejected(self):
        with self.assertRaisesRegex(cps3_cells.CellError, "unsupported schema"):
            self.run_import({"schema": "ardk.cps3.cells.v2", "frames": []})
        with self.assertRaisesRegex(cps3_cells.CellError, "frames must be a nonempty array"):
            self.run_import({"schema": cps3_cells.SCHEMA, "frames": []})


if __name__ == "__main__":
    unittest.main()
