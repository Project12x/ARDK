# Third-Party Licenses and Provenance

ARDK is licensed under the MIT License. This file records the pinned upstream
code references used while implementing its SNES-to-Genesis conversion path.
The notices below apply to the identified upstream material; they do not grant
rights to user-supplied ROMs, artwork, audio, or other game assets.

## snesrev/zelda3

- Repository: <https://github.com/snesrev/zelda3>
- Pinned commit: `fbbb3f967a51fafe642e6140d0753979e73b4090`
- SPDX license identifier: `MIT`
- File inspected: `assets/sprite_sheets.py`
- Reuse mode: close-port of the SNES 2bpp, 3bpp, and 4bpp decoding
  conventions, modified for ARDK's generic codecs and manifests

Upstream license notice:

```text
MIT License

Copyright (c) 2022 snesrev
Copyright (c) 2021 elzo_d

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

The additional Opus notice in the upstream repository is not reproduced here
because ARDK does not reuse the upstream Opus component.

## Optiroc/SuperFamiconv

- Repository: <https://github.com/Optiroc/SuperFamiconv>
- Pinned commit: `d903daf1b74c9ec6db7949fe62af2f0b58bdc23b`
- SPDX license identifier: `MIT`
- Files inspected: `src/Mode.h`, `src/Map.h`, `src/Tiles.cpp`,
  `src/Palette.cpp`, and `src/Map.cpp`
- Reuse mode: pattern-only reference and output verification; no source copied

Upstream license notice:

```text
Copyright (C) 2017-2024 David Lindecrantz

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

## Stephane-D/SGDK

- Repository: <https://github.com/Stephane-D/SGDK>
- Pinned commit: `595f7984d47f4f608ea5d35c2a79ba0d25121554`
- SPDX license identifier: `MIT`
- Files inspected: `tools/commons/src/sgdk/tool/ImageUtil.java`,
  `tools/rescomp/src/sgdk/rescomp/resource/Tileset.java`, `inc/sprite_eng.h`,
  and `inc/vdp_spr.h`
- Reuse mode: close-port and pattern verification for high-nibble-left 4bpp
  packing, vertical/column-major sprite tile order, and H32/H40 sprite limits

Upstream license notice:

```text
MIT License - Copyright (c) 2025 Stephane Dallongeville

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"),
to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense,
and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE
OR OTHER DEALINGS IN THE SOFTWARE.
```
