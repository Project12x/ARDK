"""Experimental ARDK 32X room backend: normalized indexed data only.

Uses ARDK's pinned manifest parser; no game-specific extraction or PPU data.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import struct
from dataclasses import dataclass
from pathlib import Path
from . import snes_genesis_scene as ardk_scene

SCHEMA = 'ardk.native32x.room.v1'
MAX_ATLAS_BYTES = 4 * 1024 * 1024
MAX_BUNDLE_BYTES = 4 * 1024 * 1024
MAX_DESCRIPTORS = 2048
RECORD = struct.Struct('>IBBBB')
_SHA = re.compile(r'[0-9a-fA-F]{64}\Z')
_REV = re.compile(r'[0-9a-fA-F]{40}\Z')


class FormatError(ValueError):
    pass


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def number(value, name, low, high):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise FormatError(f'{name} must be an integer in [{low},{high}]')
    return value


def exact(value, keys, name):
    if not isinstance(value, dict) or set(value) != keys:
        raise FormatError(f'{name} has missing or unexpected fields')
    return value


@dataclass(frozen=True)
class Bundle:
    atlas: bytes
    descriptors: bytes
    layers: tuple[bytes, bytes]
    metadata: bytes


def convert(manifest_path: Path, manifest_hash: str, atlas_path: Path,
            ardk_revision: str) -> Bundle:
    if not isinstance(ardk_revision, str) or not _REV.fullmatch(ardk_revision):
        raise FormatError('declared ARDK revision must be 40 hexadecimal characters')
    manifest, actual = ardk_scene.load_pinned_scene_manifest(manifest_path, manifest_hash)
    m = exact(manifest, {'schema','atlas_sha256','width','height','descriptors','layers'}, 'manifest')
    if m['schema'] != SCHEMA:
        raise FormatError('unsupported schema')
    expected = m['atlas_sha256']
    if not isinstance(expected, str) or not _SHA.fullmatch(expected):
        raise FormatError('atlas_sha256 must be 64 hexadecimal characters')
    with atlas_path.open('rb') as stream:
        source = stream.read(MAX_ATLAS_BYTES + 1)
    if not source or len(source)>MAX_ATLAS_BYTES or len(source)%64:
        raise FormatError('atlas must contain 1..65536 complete 64-byte tiles')
    if not hmac.compare_digest(sha(source),expected.lower()):
        raise FormatError('atlas SHA-256 mismatch')
    w = number(m['width'],'width',32,64); h = number(m['height'],'height',32,64)
    if w not in (32,64) or h not in (32,64):
        raise FormatError('dimensions must be 32 or 64 tiles')
    descriptors = m['descriptors']
    if not isinstance(descriptors,list) or not 1<=len(descriptors)<=MAX_DESCRIPTORS:
        raise FormatError('descriptors must be a nonempty bounded array')
    atlas = bytearray(); records = bytearray(); dedup = {}; ranks = []
    for n, item in enumerate(descriptors):
        item = exact(item, {'tile','palette_base','rank','flip'},f'descriptor {n}')
        tile = number(item['tile'],'tile',0,len(source)//64-1)
        palette = number(item['palette_base'],'palette_base',0,255)
        rank = number(item['rank'],'rank',0,11)
        if rank not in (0,7,11): raise FormatError('rank must be 0, 7 or 11')
        flip = number(item['flip'],'flip',0,3)
        raw = source[tile*64:tile*64+64]
        if max(raw)+palette>255: raise FormatError(f'descriptor {n} exceeds palette range')
        baked = bytes((v+palette if v else 0) for v in raw)
        offset = dedup.get(baked)
        if offset is None:
            offset = len(atlas); dedup[baked] = offset; atlas.extend(baked)
        records.extend(RECORD.pack(offset,0,rank,flip,max(baked)))
        ranks.append(rank)
    layers = m['layers']
    if not isinstance(layers,list) or len(layers)!=2:
        raise FormatError('exactly two layers are required')
    result = []
    for layer, cells in enumerate(layers):
        if not isinstance(cells,list) or len(cells)!=w*h:
            raise FormatError('layer size does not match dimensions')
        out = bytearray()
        for cell in cells:
            index = number(cell,'handle',0,len(descriptors)-1)
            if ranks[index] not in ((0,) if layer==0 else (7,11)):
                raise FormatError('descriptor rank does not match layer')
            out.extend(struct.pack('>H',index))
        result.append(bytes(out))
    atlas = bytes(atlas); records = bytes(records)
    total = len(atlas)+len(records)+sum(map(len,result))
    if total>MAX_BUNDLE_BYTES: raise FormatError('bundle exceeds 4 MiB ROM budget')
    metadata = {'schema':SCHEMA,'format_version':1,'width':w,'height':h,
                'manifest_sha256':actual,'source_atlas_sha256':sha(source),
                'atlas_sha256':sha(atlas),'descriptors_sha256':sha(records),
                'layer_sha256':[sha(x) for x in result], 'descriptor_size':RECORD.size,
                'descriptor_count':len(descriptors),'source_tile_count':len(source)//64,
                'output_tile_count':len(atlas)//64,'binary_bytes':total,
                'ardk_revision_declared':ardk_revision.lower(),
                'ardk_scene_module_sha256':sha(Path(ardk_scene.__file__).read_bytes()),
                'backend_module_sha256':sha(Path(__file__).read_bytes()),
                'cli_module_sha256':sha((Path(__file__).resolve().parents[1] / 'convert_native32x_room.py').read_bytes()),
                'contract':'pre-folded 8bpp; zero transparent; two native handle maps'}
    return Bundle(atlas, records, (result[0],result[1]),
                  (json.dumps(metadata,indent=2,sort_keys=True)+'\n').encode())
