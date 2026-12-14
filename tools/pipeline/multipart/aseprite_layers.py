"""Minimal binary .ase/.aseprite reader: per-layer RGBA cels, tags, durations.

Reads RGBA (32 bpp) and indexed (8 bpp) sprites with raw, linked and
zlib-compressed image cels. Grouped layers, tilemaps and blend modes are not
interpreted; every normal layer is returned flat. Spec:
https://github.com/aseprite/aseprite/blob/main/docs/ase-file-specs.md
"""

import struct
import zlib
from dataclasses import dataclass, field

from PIL import Image


@dataclass
class AseDocument:
    width: int
    height: int
    layers: list                       # layer names in stacking order
    frames: list = field(default_factory=list)   # [{layer_index: Image RGBA}]
    durations: list = field(default_factory=list)  # milliseconds per frame
    tags: dict = field(default_factory=dict)       # name -> (first, last)

    def layer_image(self, frame, layer):
        """Full-canvas RGBA image of one layer, transparent where empty."""
        index = self.layers.index(layer)
        return self.frames[frame].get(index) or Image.new("RGBA", (self.width, self.height))

    def composite(self, frame, layers=None):
        out = Image.new("RGBA", (self.width, self.height))
        for index, name in enumerate(self.layers):
            if layers is None or name in layers:
                if index in self.frames[frame]:
                    out.alpha_composite(self.frames[frame][index])
        return out


def read_aseprite(path):
    data = open(path, "rb").read()
    _, magic, count, width, height, depth = struct.unpack_from("<IHHHHH", data, 0)
    if magic != 0xA5E0:
        raise ValueError(f"{path}: not an Aseprite file")
    if depth not in (32, 8):
        raise ValueError(f"{path}: unsupported colour depth {depth}")
    transparent = data[28]
    doc = AseDocument(width, height, [])
    palette = [(0, 0, 0, 0)] * 256
    offset = 128
    for frame_index in range(count):
        size, fmagic, old_chunks, duration = struct.unpack_from("<IHHH", data, offset)
        if fmagic != 0xF1FA:
            raise ValueError(f"{path}: bad frame {frame_index}")
        new_chunks = struct.unpack_from("<I", data, offset + 12)[0]
        chunks = new_chunks or old_chunks
        cels = {}
        at = offset + 16
        for _ in range(chunks):
            csize, ctype = struct.unpack_from("<IH", data, at)
            body = at + 6
            if ctype == 0x2004:  # layer
                name_len = struct.unpack_from("<H", data, body + 16)[0]
                doc.layers.append(data[body + 18:body + 18 + name_len].decode("utf-8"))
            elif ctype == 0x2019:  # palette
                total, first, last = struct.unpack_from("<III", data, body)
                p = body + 20
                for index in range(first, last + 1):
                    flags, r, g, b, a = struct.unpack_from("<HBBBB", data, p)
                    p += 6
                    if flags & 1:
                        p += 2 + struct.unpack_from("<H", data, p)[0]
                    palette[index] = (r, g, b, a)
            elif ctype == 0x2005:  # cel
                layer, x, y, opacity, kind = struct.unpack_from("<HhhBH", data, body)
                pixels = body + 16
                if kind == 1:
                    linked = struct.unpack_from("<H", data, pixels)[0]
                    if layer in doc.frames[linked]:
                        cels[layer] = doc.frames[linked][layer].copy()
                elif kind in (0, 2):
                    w, h = struct.unpack_from("<HH", data, pixels)
                    raw = data[pixels + 4:at + csize]
                    if kind == 2:
                        raw = zlib.decompress(raw)
                    if depth == 32:
                        image = Image.frombytes("RGBA", (w, h), raw[:w * h * 4])
                    else:
                        rgba = bytearray()
                        for value in raw[:w * h]:
                            rgba += bytes((0, 0, 0, 0) if value == transparent else palette[value])
                        image = Image.frombytes("RGBA", (w, h), bytes(rgba))
                    canvas = Image.new("RGBA", (width, height))
                    canvas.alpha_composite(image, (max(x, 0), max(y, 0)),
                                           (max(-x, 0), max(-y, 0)))
                    cels[layer] = canvas
            elif ctype == 0x2018:  # tags
                tag_count = struct.unpack_from("<H", data, body)[0]
                p = body + 10
                for _ in range(tag_count):
                    first, last = struct.unpack_from("<HH", data, p)
                    p += 17
                    name_len = struct.unpack_from("<H", data, p)[0]
                    doc.tags[data[p + 2:p + 2 + name_len].decode("utf-8")] = (first, last)
                    p += 2 + name_len
            at += csize
        doc.frames.append(cels)
        doc.durations.append(duration)
        offset += size
    return doc
