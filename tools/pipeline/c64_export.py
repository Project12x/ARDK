"""Deterministic VIC-II character-set export.

The Commodore 64 stores both hires and multicolor character cells as eight
bytes. Hires characters contain eight one-bit pixels per row. Multicolor
characters contain four two-bit logical pixels per row and display each logical
pixel at double width.
"""

from __future__ import annotations

from enum import Enum, IntEnum
import re
from typing import Iterable, Sequence

from PIL import Image


C64_CHARACTER_BYTES = 8
C64_MAX_CHARACTERS = 256
C64_SPRITE_WIDTH = 24
C64_SPRITE_MULTICOLOR_WIDTH = 12
C64_SPRITE_HEIGHT = 21
C64_SPRITE_DATA_BYTES = 63
C64_SPRITE_BLOCK_BYTES = 64


class C64CharacterMode(Enum):
    """VIC-II character pixel encodings."""

    HIRES = "hires"
    MULTICOLOR = "multicolor"


class C64SpriteMulticolorCode(IntEnum):
    """Semantic VIC-II multicolor-sprite bit-pair values."""

    TRANSPARENT = 0
    SHARED_0 = 1       # $D025
    LOCAL = 2          # $D027 + sprite index
    SHARED_1 = 3       # $D026


def _coerce_mode(mode: C64CharacterMode | str) -> C64CharacterMode:
    if isinstance(mode, C64CharacterMode):
        return mode
    try:
        return C64CharacterMode(mode.lower())
    except (AttributeError, ValueError) as exc:
        raise ValueError(f"Unsupported C64 character mode: {mode!r}") from exc


def _validate_codes(values: Iterable[int], maximum: int, context: str) -> list[int]:
    result = [int(value) for value in values]
    invalid = next((value for value in result if value < 0 or value > maximum), None)
    if invalid is not None:
        raise ValueError(f"{context} pixels must be in the range 0-{maximum}; got {invalid}")
    return result


def encode_hires_character(pixels: Sequence[int]) -> bytes:
    """Encode one 8x8 one-bit character, leftmost pixel in bit 7."""
    if len(pixels) != 64:
        raise ValueError(f"C64 hires character requires 64 pixels, got {len(pixels)}")
    codes = _validate_codes(pixels, 1, "C64 hires")
    rows = bytearray()
    for y in range(8):
        value = 0
        for x in range(8):
            value |= codes[y * 8 + x] << (7 - x)
        rows.append(value)
    return bytes(rows)


def encode_multicolor_character(pixels: Sequence[int]) -> bytes:
    """Encode one logical 4x8 two-bit multicolor character."""
    if len(pixels) != 32:
        raise ValueError(f"C64 multicolor character requires 32 logical pixels, got {len(pixels)}")
    codes = _validate_codes(pixels, 3, "C64 multicolor")
    rows = bytearray()
    for y in range(8):
        value = 0
        for x in range(4):
            value |= codes[y * 4 + x] << (6 - x * 2)
        rows.append(value)
    return bytes(rows)


def encode_hires_sprite(pixels: Sequence[int]) -> bytes:
    """Encode one 24x21 one-bit hires sprite, plus its zero padding byte.

    VIC-II hires sprites store three bytes per row. As with hires character
    cells, the leftmost pixel in each byte occupies bit 7. The 64th byte is
    not displayed and is kept zero so the result is a complete pointer block.
    """
    expected_pixels = C64_SPRITE_WIDTH * C64_SPRITE_HEIGHT
    if len(pixels) != expected_pixels:
        raise ValueError(
            f"C64 hires sprite requires {expected_pixels} pixels, got {len(pixels)}"
        )
    codes = _validate_codes(pixels, 1, "C64 hires sprite")
    output = bytearray()
    for y in range(C64_SPRITE_HEIGHT):
        row_offset = y * C64_SPRITE_WIDTH
        for byte_x in range(C64_SPRITE_WIDTH // 8):
            value = 0
            for bit_x in range(8):
                pixel = codes[row_offset + byte_x * 8 + bit_x]
                value |= pixel << (7 - bit_x)
            output.append(value)
    output.append(0)
    return bytes(output)


def decode_hires_sprite(sprite_data: bytes | bytearray | Sequence[int]) -> tuple[int, ...]:
    """Decode and validate one 64-byte VIC-II hires sprite pointer block."""
    data = bytes(sprite_data)
    if len(data) != C64_SPRITE_BLOCK_BYTES:
        raise ValueError(
            f"C64 hires sprite block must contain {C64_SPRITE_BLOCK_BYTES} bytes, "
            f"got {len(data)}"
        )
    if data[C64_SPRITE_DATA_BYTES] != 0:
        raise ValueError("C64 hires sprite padding byte must be zero")

    pixels: list[int] = []
    for value in data[:C64_SPRITE_DATA_BYTES]:
        pixels.extend((value >> (7 - bit_x)) & 1 for bit_x in range(8))
    return tuple(pixels)


def encode_multicolor_sprite(pixels: Sequence[int]) -> bytes:
    """Encode one logical 12x21 two-bit multicolor sprite, plus its padding byte.

    VIC-II multicolor sprites store the same three bytes per row as hires
    sprites, but each row carries twelve two-bit logical pixels displayed at
    double width. The leftmost logical pixel of each byte occupies bits 7-6, so
    the packing matches ``encode_multicolor_character`` with three bytes per row
    instead of one. Codes are ``C64SpriteMulticolorCode`` values: 0 transparent,
    1 shared ``$D025``, 2 the sprite's own ``$D027 + index``, 3 shared ``$D026``.
    The 64th byte is not displayed and is kept zero so the result is a complete
    pointer block.
    """
    expected_pixels = C64_SPRITE_MULTICOLOR_WIDTH * C64_SPRITE_HEIGHT
    if len(pixels) != expected_pixels:
        raise ValueError(
            f"C64 multicolor sprite requires {expected_pixels} logical pixels, "
            f"got {len(pixels)}"
        )
    codes = _validate_codes(pixels, 3, "C64 multicolor sprite")
    output = bytearray()
    for y in range(C64_SPRITE_HEIGHT):
        row_offset = y * C64_SPRITE_MULTICOLOR_WIDTH
        for byte_x in range(C64_SPRITE_MULTICOLOR_WIDTH // 4):
            value = 0
            for pair_x in range(4):
                value |= codes[row_offset + byte_x * 4 + pair_x] << (6 - pair_x * 2)
            output.append(value)
    output.append(0)
    return bytes(output)


def decode_multicolor_sprite(sprite_data: bytes | bytearray | Sequence[int]) -> tuple[int, ...]:
    """Decode and validate one 64-byte VIC-II multicolor sprite pointer block."""
    data = bytes(sprite_data)
    if len(data) != C64_SPRITE_BLOCK_BYTES:
        raise ValueError(
            f"C64 multicolor sprite block must contain {C64_SPRITE_BLOCK_BYTES} bytes, "
            f"got {len(data)}"
        )
    if data[C64_SPRITE_DATA_BYTES] != 0:
        raise ValueError("C64 multicolor sprite padding byte must be zero")

    pixels: list[int] = []
    for value in data[:C64_SPRITE_DATA_BYTES]:
        pixels.extend((value >> (6 - pair_x * 2)) & 3 for pair_x in range(4))
    return tuple(pixels)


def export_c64_charset(
    indexed_image: Image.Image,
    mode: C64CharacterMode | str = C64CharacterMode.HIRES,
    *,
    doubled_multicolor_preview: bool = True,
) -> bytes:
    """Export an indexed image as a row-major VIC-II character bank.

    Hires input cells are 8x8 indexed pixels with codes 0-1. Multicolor input
    cells are either 4x8 logical pixels or 8x8 previews whose horizontal pixel
    pairs are identical. A single output bank is limited to 256 characters.
    """
    resolved_mode = _coerce_mode(mode)
    if indexed_image.mode not in ("1", "L", "P"):
        raise ValueError("C64 charset input must be a 1-bit or indexed image")

    cell_width = 8
    if resolved_mode is C64CharacterMode.MULTICOLOR and not doubled_multicolor_preview:
        cell_width = 4
    if indexed_image.width == 0 or indexed_image.height == 0:
        raise ValueError("C64 charset input cannot be empty")
    if indexed_image.width % cell_width != 0 or indexed_image.height % 8 != 0:
        raise ValueError(
            f"C64 {resolved_mode.value} charset dimensions must be multiples of "
            f"{cell_width}x8; got {indexed_image.width}x{indexed_image.height}"
        )

    columns = indexed_image.width // cell_width
    rows = indexed_image.height // 8
    character_count = columns * rows
    if character_count > C64_MAX_CHARACTERS:
        raise ValueError(
            f"C64 charset contains {character_count} characters; maximum is {C64_MAX_CHARACTERS}"
        )

    pixels = indexed_image.load()

    def read_code(x: int, y: int) -> int:
        value = int(pixels[x, y])
        if indexed_image.mode == "1":
            return 1 if value else 0
        return value

    output = bytearray()
    for character_y in range(rows):
        for character_x in range(columns):
            origin_x = character_x * cell_width
            origin_y = character_y * 8
            if resolved_mode is C64CharacterMode.HIRES:
                values = [
                    read_code(origin_x + x, origin_y + y)
                    for y in range(8)
                    for x in range(8)
                ]
                output.extend(encode_hires_character(values))
                continue

            logical_values: list[int] = []
            for y in range(8):
                for logical_x in range(4):
                    if doubled_multicolor_preview:
                        left = read_code(origin_x + logical_x * 2, origin_y + y)
                        right = read_code(origin_x + logical_x * 2 + 1, origin_y + y)
                        if left != right:
                            raise ValueError(
                                "C64 doubled multicolor preview requires identical horizontal pixel pairs"
                            )
                        logical_values.append(left)
                    else:
                        logical_values.append(read_code(origin_x + logical_x, origin_y + y))
            output.extend(encode_multicolor_character(logical_values))

    return bytes(output)


def export_c64_charset_ca65(charset_data: bytes, name: str) -> str:
    """Export one VIC-II character bank as deterministic ca65 source."""
    if not charset_data or len(charset_data) % C64_CHARACTER_BYTES != 0:
        raise ValueError("C64 charset data must contain one or more complete 8-byte characters")
    character_count = len(charset_data) // C64_CHARACTER_BYTES
    if character_count > C64_MAX_CHARACTERS:
        raise ValueError(f"C64 charset contains {character_count} characters; maximum is 256")

    safe_name = re.sub(r"[^A-Za-z0-9_]", "_", name).strip("_")
    if not safe_name:
        raise ValueError("Charset name must contain at least one identifier character")
    if safe_name[0].isdigit():
        safe_name = f"_{safe_name}"
    symbol = f"charset_{safe_name}"

    lines = [
        "; Auto-generated by ARDK c64_export.py",
        f"; Format: C64 VIC-II character data ({character_count} character(s), 8 bytes each)",
        f".export {symbol}",
        "",
        f"{symbol}:",
    ]
    for offset in range(0, len(charset_data), C64_CHARACTER_BYTES):
        row = charset_data[offset:offset + C64_CHARACTER_BYTES]
        lines.append("    .byte " + ", ".join(f"${value:02X}" for value in row))
    return "\n".join(lines) + "\n"


__all__ = [
    "C64_CHARACTER_BYTES",
    "C64_MAX_CHARACTERS",
    "C64_SPRITE_WIDTH",
    "C64_SPRITE_HEIGHT",
    "C64_SPRITE_DATA_BYTES",
    "C64_SPRITE_BLOCK_BYTES",
    "C64CharacterMode",
    "C64SpriteMulticolorCode",
    "encode_hires_character",
    "encode_multicolor_character",
    "encode_multicolor_sprite",
    "decode_multicolor_sprite",
    "encode_hires_sprite",
    "decode_hires_sprite",
    "export_c64_charset",
    "export_c64_charset_ca65",
]
