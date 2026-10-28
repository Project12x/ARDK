import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest
import subprocess
import os

HERE = Path(__file__).resolve().parents[1] / 'native32x_room.py'
spec = importlib.util.spec_from_file_location('pipeline.native32x_room', HERE)
room = importlib.util.module_from_spec(spec)
import sys
sys.modules[spec.name] = room
spec.loader.exec_module(room)


class RoomTest(unittest.TestCase):
    def run_manifest(self, manifest, atlas):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            a = root / 'atlas.bin'; a.write_bytes(atlas)
            m = root / 'manifest.json'; raw = json.dumps(manifest).encode(); m.write_bytes(raw)
            return room.convert(m, hashlib.sha256(raw).hexdigest(), a, '5ef22e28f7a3446e82dd826a6c852bef009cf9f8')

    def fixture(self):
        atlas = bytes([0, 1, 15] * 21 + [0]) + bytes([0, 2] * 32)
        manifest = {'schema': room.SCHEMA, 'atlas_sha256': hashlib.sha256(atlas).hexdigest(),
                    'width':32, 'height':32,
                    'descriptors':[{'tile':0,'palette_base':16,'rank':0,'flip':3},
                                   {'tile':1,'palette_base':32,'rank':7,'flip':1}],
                    'layers':[[0]*1024, [1]*1024]}
        return manifest, atlas

    def test_palette_folding_and_endian_records(self):
        m, a = self.fixture(); b = self.run_manifest(m, a)
        self.assertEqual(b.atlas[:4], bytes([0,17,31,0]))
        self.assertEqual(struct.unpack('>IBBBB',b.descriptors[:8]), (0,0,0,3,31))
        self.assertEqual(struct.unpack('>IBBBB',b.descriptors[8:]), (64,0,7,1,34))
        self.assertEqual(b.layers[1], b'\x00\x01' * 1024)
        self.assertEqual(b, self.run_manifest(m, a))

    def test_rejects_invalid_descriptor_and_map(self):
        m, a = self.fixture(); m['layers'][0][0] = 1
        with self.assertRaises(room.FormatError): self.run_manifest(m,a)
        m, a = self.fixture(); m['layers'][1][0] = 2
        with self.assertRaises(room.FormatError): self.run_manifest(m,a)
        m, a = self.fixture(); m['descriptors'][0]['palette_base'] = 250
        with self.assertRaises(room.FormatError): self.run_manifest(m,a)
        m, a = self.fixture(); m['layers'][0].pop()
        with self.assertRaises(room.FormatError): self.run_manifest(m,a)

    def test_identical_baked_tiles_deduplicate(self):
        m, a = self.fixture(); m['descriptors'][1] = dict(m['descriptors'][0], rank=11)
        b = self.run_manifest(m,a)
        self.assertEqual(len(b.atlas),64)
        self.assertEqual(struct.unpack('>I',b.descriptors[8:12])[0],0)

    def test_maximum_map_and_eight_bit_indices(self):
        m, a = self.fixture()
        m['width']=m['height']=64; m['layers']=[[0]*4096,[1]*4096]
        a = bytes([0,200]*32) + a[64:]
        m['atlas_sha256']=hashlib.sha256(a).hexdigest()
        b = self.run_manifest(m,a)
        self.assertEqual(b.atlas[:2],bytes([0,216]))
        self.assertEqual(len(b.layers[0]),8192)
        self.assertEqual(json.loads(b.metadata)['binary_bytes'],len(b.atlas)+len(b.descriptors)+16384)

    def test_bad_atlas_hash_and_boolean_values_rejected(self):
        m, a = self.fixture(); m['atlas_sha256']='0'*64
        with self.assertRaises(room.FormatError): self.run_manifest(m,a)
        m, a = self.fixture(); m['descriptors'][0]['flip']=True
        with self.assertRaises(room.FormatError): self.run_manifest(m,a)

    def test_cli_dry_run_write_metadata_and_refusal(self):
        m, a = self.fixture()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); atlas = root / 'source.bin'; atlas.write_bytes(a)
            manifest = root / 'manifest.json'; raw = json.dumps(m).encode(); manifest.write_bytes(raw)
            out = root / 'bundle'
            cli = HERE.parents[1] / 'convert_native32x_room.py'
            args = [sys.executable, str(cli), '--manifest', str(manifest), '--manifest-sha256',
                    hashlib.sha256(raw).hexdigest(), '--atlas', str(atlas), '--ardk-revision',
                    '5ef22e28f7a3446e82dd826a6c852bef009cf9f8', '--output-dir', str(out)]
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
            dry = subprocess.run(args, capture_output=True, text=True, env=env)
            self.assertEqual(dry.returncode, 0, dry.stderr); self.assertFalse(out.exists())
            self.assertEqual(json.loads(dry.stdout)['schema'],room.SCHEMA)
            invalid = args.copy(); invalid[invalid.index('--manifest-sha256')+1] = '0'*64
            rejected = subprocess.run(invalid+['--write'], capture_output=True, text=True, env=env)
            self.assertEqual(rejected.returncode, 2); self.assertFalse(out.exists())
            result = subprocess.run(args+['--write'], capture_output=True, text=True, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            meta = json.loads((out/'metadata.json').read_bytes())
            self.assertEqual(meta, json.loads(result.stdout))
            self.assertEqual(meta['cli_module_sha256'],hashlib.sha256(cli.read_bytes()).hexdigest())
            self.assertEqual(meta['atlas_sha256'],hashlib.sha256((out/'atlas.bin').read_bytes()).hexdigest())
            self.assertEqual(meta['descriptors_sha256'],hashlib.sha256((out/'descriptors.bin').read_bytes()).hexdigest())
            self.assertEqual(meta['layer_sha256'],[hashlib.sha256((out/f'layer{i}.bin').read_bytes()).hexdigest() for i in range(2)])
            refused = subprocess.run(args+['--write'], capture_output=True, text=True, env=env)
            self.assertEqual(refused.returncode, 2)
            self.assertEqual((out/'metadata.json').read_bytes(),result.stdout.encode())


if __name__ == '__main__': unittest.main()
