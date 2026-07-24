"""Coverage for exporting a designed PceBackgroundScreen to PCE-native bytes.

Mirrors ``c64_export.py``'s role: pure encode functions that take an
already-designed screen/optimizer result and return bytes, with zero file
I/O (file writing lives in ``core/pipeline.py``, matching how
``_convert_sprites``/``_export_results`` already write bytes returned by
platform config classmethods).
"""

from __future__ import annotations

from pathlib import Path
import random
import sys

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.pce_export import (  # noqa: E402
    PCE_BG_CRAM_BYTES,
    PceBackgroundExport,
    encode_pce_background_bank_table,
    encode_pce_background_cram,
    encode_pce_background_screen,
    encode_pce_background_tiles,
)
from pipeline.pce_format import encode_bg_tile, encode_cram_words, rgb888_to_grb333  # noqa: E402
from pipeline.pce_screen import PceBackgroundScreen, PceBank  # noqa: E402

RGB = tuple[int, int, int]


def _bank(index: int, base_color: RGB, backdrop: RGB = (0, 0, 0)) -> PceBank:
    # 16 colors: backdrop plus 15 usable slots, each a small deterministic
    # perturbation of base_color so every color is distinct (avoids
    # coincidental equality hiding an offset/slot bug).
    colors = tuple(
        (min(255, base_color[0] + i), min(255, base_color[1] + i), min(255, base_color[2] + i))
        for i in range(15)
    )
    return PceBank(index=index, colors=(backdrop, *colors), error=0.0)


def _grid(seed: int) -> tuple[tuple[int, ...], ...]:
    rng = random.Random(seed)
    return tuple(tuple(rng.randrange(16) for _ in range(8)) for _ in range(8))


def _screen(
    *,
    width_tiles: int,
    height_tiles: int,
    banks: tuple[PceBank, ...],
    tile_bank: tuple[int, ...],
    tile_pixels: tuple[tuple[tuple[int, ...], ...], ...],
) -> PceBackgroundScreen:
    return PceBackgroundScreen(
        width_tiles=width_tiles,
        height_tiles=height_tiles,
        backdrop_color=(0, 0, 0),
        banks=banks,
        tile_bank=tile_bank,
        tile_pixels=tile_pixels,
        error=0.0,
    )


def test_encode_pce_background_cram_places_each_bank_at_its_fixed_32_byte_slot():
    bank0 = _bank(0, (10, 20, 30))
    bank5 = _bank(5, (200, 40, 90))
    screen = _screen(
        width_tiles=1, height_tiles=1,
        banks=(bank0, bank5),
        tile_bank=(0,),
        tile_pixels=(_grid(1),),
    )

    cram = encode_pce_background_cram(screen)

    assert len(cram) == PCE_BG_CRAM_BYTES == 512
    expected0 = encode_cram_words(rgb888_to_grb333(*c) for c in bank0.colors)
    expected5 = encode_cram_words(rgb888_to_grb333(*c) for c in bank5.colors)
    assert cram[0 * 32:0 * 32 + 32] == expected0
    assert cram[5 * 32:5 * 32 + 32] == expected5
    # An untouched bank slot (index 3) must be left zero-filled.
    assert cram[3 * 32:3 * 32 + 32] == bytes(32)


def test_encode_pce_background_cram_zero_pads_unused_bank_slots():
    bank0 = _bank(0, (100, 100, 100))
    screen = _screen(
        width_tiles=1, height_tiles=1,
        banks=(bank0,),
        tile_bank=(0,),
        tile_pixels=(_grid(2),),
    )

    cram = encode_pce_background_cram(screen)

    assert len(cram) == 512
    assert cram[32:512] == bytes(480)


def test_encode_pce_background_tiles_encodes_row_major_with_distinct_content():
    tile_a = _grid(10)
    tile_b = _grid(20)
    screen = _screen(
        width_tiles=2, height_tiles=1,
        banks=(_bank(0, (5, 5, 5)),),
        tile_bank=(0, 0),
        tile_pixels=(tile_a, tile_b),
    )

    chr_data = encode_pce_background_tiles(screen)

    expected = encode_bg_tile(tile_a) + encode_bg_tile(tile_b)
    assert chr_data == expected
    assert len(chr_data) == 2 * 32


def test_encode_pce_background_bank_table_is_one_byte_per_tile_row_major():
    screen = _screen(
        width_tiles=2, height_tiles=2,
        banks=(_bank(0, (1, 1, 1)), _bank(1, (2, 2, 2)), _bank(2, (3, 3, 3)), _bank(3, (4, 4, 4))),
        tile_bank=(0, 3, 1, 2),
        tile_pixels=(_grid(1), _grid(2), _grid(3), _grid(4)),
    )

    table = encode_pce_background_bank_table(screen)

    assert table == bytes((0, 3, 1, 2))


def test_encode_pce_background_screen_bundles_consistent_encodings():
    bank0 = _bank(0, (11, 22, 33))
    tile_a, tile_b = _grid(7), _grid(8)
    screen = _screen(
        width_tiles=2, height_tiles=1,
        banks=(bank0,),
        tile_bank=(0, 0),
        tile_pixels=(tile_a, tile_b),
    )

    export = encode_pce_background_screen(screen)

    assert isinstance(export, PceBackgroundExport)
    assert export.chr_data == encode_pce_background_tiles(screen)
    assert export.tile_bank_table == encode_pce_background_bank_table(screen)
    assert export.cram_data == encode_pce_background_cram(screen)
    assert export.width_tiles == 2
    assert export.height_tiles == 1
    assert export.bank_count == 1


def test_encode_pce_background_screen_end_to_end_on_real_optimizer_output():
    from PIL import Image
    from pipeline.pce_screen import optimize_pce_background_screen
    from pipeline.pce_format import decode_palette_entry

    img = Image.new("RGB", (16, 8))
    pixels = img.load()
    for y in range(8):
        for x in range(16):
            pixels[x, y] = (255, 0, 0) if x < 8 else (0, 255, 0)

    screen = optimize_pce_background_screen(img, max_banks=2, colors_per_bank=4, random_state=1)
    export = encode_pce_background_screen(screen)

    assert len(export.chr_data) == screen.width_tiles * screen.height_tiles * 32
    assert len(export.tile_bank_table) == screen.width_tiles * screen.height_tiles
    assert len(export.cram_data) == 512
    assert export.bank_count == screen.bank_count

    backdrop_bank = screen.banks[screen.tile_bank[0]]
    g, r, b = decode_palette_entry(rgb888_to_grb333(*backdrop_bank.colors[0]))
    snapped = (round(r * 255 / 7), round(g * 255 / 7), round(b * 255 / 7))
    assert snapped == backdrop_bank.colors[0]
