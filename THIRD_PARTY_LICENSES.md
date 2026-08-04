# Third-Party Licenses and Provenance

ARDK is licensed under the MIT License. This file records the pinned upstream
code references used while implementing its conversion and palette tooling.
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
- Files inspected: `src/Mode.h`, `src/Map.h`, `src/Image.cpp`, `src/Tiles.cpp`,
  `src/Palette.cpp`, `src/Palette.h`, `src/Common.h`, `src/Color.h`, and
  `src/Map.cpp`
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

## grunt-lucas/porytiles

- Repository: <https://github.com/grunt-lucas/porytiles>
- Pinned commit: `ba9a4d7cf1ff087901a97a15f39d302b8ffa0cc2`
- SPDX license identifier: `MIT`
- Files inspected:
  `porytiles/lib/domain/packing/services/best_fusion_strategy.cpp`,
  `porytiles/include/porytiles/domain/packing/services/best_fusion_strategy.hpp`,
  `porytiles/lib/domain/packing/algorithms/packing_metrics.cpp`,
  `porytiles/include/porytiles/domain/packing/algorithms/packing_metrics.hpp`,
  `porytiles/lib/domain/packing/services/backtracking_strategy.cpp`,
  `porytiles/include/porytiles/domain/packing/services/backtracking_strategy.hpp`,
  `porytiles/lib/domain/packing/services/overload_and_remove_strategy.cpp`,
  `porytiles/include/porytiles/domain/packing/services/overload_and_remove_strategy.hpp`,
  `porytiles/lib/domain/packing/services/palette_packer.cpp`,
  `porytiles/include/porytiles/domain/packing/models/palette_hint.hpp`,
  `porytiles/include/porytiles/domain/packing/models/prefilled_palette.hpp`,
  `porytiles/include/porytiles/domain/packing/models/packable_tile.hpp`,
  `porytiles/include/porytiles/domain/packing/models/packed_palette.hpp`, and
  `porytiles/lib/domain/services/anim_key_frame_mangler.cpp`; corroborating
  tests inspected:
  `porytiles/tests/unit/domain/packing/services/backtracking_strategy_test.cpp`
  and `porytiles/tests/unit/domain/services/anim_key_frame_mangler_test.cpp`
- Reuse mode: pattern-only reference for multiplicity-aware palette reuse,
  protected/locked entries, atomic palette/color hints adapted as ARDK ramp
  constraints, whole-item reassignment with exact union rebuilds, capacity
  gates, deterministic candidate order, and explicit change records; no source
  copied

Upstream license notice:

```text
MIT License

Copyright (c) 2026 grunt-lucas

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

## ares-emulator/ares

- Repository: <https://github.com/ares-emulator/ares>
- Pinned commit: `449b93716fb162632de2fd43bf2eba2064fa43f2`
- SPDX license identifier: `ISC`
- Files inspected: `ares/md/vdp/vdp.hpp`, `ares/md/vdp/sprite.cpp`,
  `ares/md/vdp/color.cpp`, `ares/md/vdp/dac.cpp`, `ares/md/mcd/mcd.hpp`,
  `ares/md/mcd/mcd.cpp`, `ares/md/mcd/pcm.cpp`,
  `ares/md/m32x/m32x.hpp`, `ares/md/m32x/m32x.cpp`,
  `ares/md/m32x/vdp.cpp`, `ares/gb/ppu/ppu.hpp`,
  `ares/gb/ppu/ppu.cpp`, `ares/gb/ppu/dmg.cpp`,
  `ares/fc/ppu/ppu.hpp`, `ares/fc/ppu/ppu.cpp`,
  `ares/fc/ppu/sprite.cpp`, `ares/fc/ppu/render.cpp`,
  `ares/ms/vdp/vdp.hpp`, `ares/ms/vdp/vdp.cpp`,
  `ares/ms/vdp/sprite.cpp`, `ares/sfc/ppu/ppu.hpp`,
  `ares/sfc/ppu/ppu.cpp`, and `ares/sfc/ppu/object.cpp`
- Reuse mode: facts-only and pattern-only reference for stable hardware
  capability limits; no source copied

Upstream license notice:

```text
Copyright (c) 2004-2025 ares team, Near et al

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY
SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
```

## fogleman/nes

- Repository: <https://github.com/fogleman/nes>
- Pinned commit: `3880f3400500b1ff2e89af4e12e90be46c73ae07`
- SPDX license identifier: `MIT`
- File inspected: `nes/palette.go`
- Reuse mode: direct-copy of the 64-entry NES master palette table into
  `tools/pipeline/nes_format.py`, reformatted as a Python tuple. The same
  table backs the zelda1-pce port's `tools/lib/nes-palette.ps1`, so both
  repositories resolve NES color indices identically.

Upstream license notice:

```text
Copyright (C) 2015 Michael Fogleman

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

## Stephane-D/SGDK

- Repository: <https://github.com/Stephane-D/SGDK>
- Pinned commit: `9c26b394f100744814863e44ecf8ec065aafb279`
- SPDX license identifier: `MIT`
- Files inspected: `tools/commons/src/sgdk/tool/ImageUtil.java`,
  `tools/rescomp/src/sgdk/rescomp/type/Tile.java`,
  `tools/rescomp/src/sgdk/rescomp/resource/Tileset.java`,
  `tools/rescomp/src/sgdk/rescomp/resource/Palette.java`, `inc/pal.h`,
  `inc/sprite_eng.h`, `inc/vdp_spr.h`, `inc/vdp.h`, `src/vdp.c`,
  `inc/vdp_tile.h`, and `src/vdp_tile.c`
- Reuse mode: the earlier SNES-scene bridge close-ports and pattern-verifies
  high-nibble-left 4bpp packing, vertical/column-major sprite tile order, and
  H32/H40 sprite limits; PalettePreviewProof uses these files pattern-only for
  palette-index assignment and row-major resource-flow verification. The
  canonical plane-map limits use the added VDP files facts-only for complete
  plane geometries and rectangular source/destination row strides. No new
  upstream source was copied for the preview or plane-limit slices.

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
