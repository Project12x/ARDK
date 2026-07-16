"""Exact NES 2bpp to layered C64 hires sprite conversion.

This module deliberately performs no image processing. It decodes indexed NES
tiles, assembles exact 16x16 frames, and assigns each of the three opaque source
indices to a separate 24x21 VIC-II hires sprite pointer block.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from .c64_export import (
    C64_SPRITE_BLOCK_BYTES,
    C64_SPRITE_HEIGHT,
    C64_SPRITE_WIDTH,
    decode_hires_sprite,
    encode_hires_sprite,
)
from .palette_converter import PaletteConverter, PaletteFormat


MANIFEST_SCHEMA = "ardk.nes2bpp-c64-layered-hires.v1"
GENERATOR_VERSION = "1.0.0"
NES_TILE_BYTES = 16
NES_TILE_WIDTH = 8
NES_TILE_HEIGHT = 8
FRAME_WIDTH = 16
FRAME_HEIGHT = 16
OPAQUE_LAYER_COUNT = 3
C64_LAYERED_SPRITE_RESERVATION_START = 0x5800
C64_LAYERED_SPRITE_RESERVATION_END = 0x67FF

_SHA256_RE = re.compile(r"[0-9a-fA-F]{64}\Z")
_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


class LayeredSpriteError(ValueError):
    """Raised when exact layered-sprite conversion cannot be proven safe."""


@dataclass(frozen=True)
class LayeredFrame:
    """One verified indexed frame and its three target pointer blocks."""

    name: str
    indexed_pixels: tuple[int, ...]
    blocks: tuple[bytes, bytes, bytes]
    addresses: tuple[int, int, int]
    pointers: tuple[int, int, int]


@dataclass(frozen=True)
class LayeredSpriteBundle:
    """Deterministic artifacts produced by a verified conversion."""

    asset_name: str
    frames: tuple[LayeredFrame, ...]
    binary_data: bytes
    ca65_include: str
    metadata_json: str
    report: Mapping[str, Any]


def sha256_bytes(data: bytes) -> str:
    """Return a lowercase SHA-256 digest."""
    return hashlib.sha256(data).hexdigest()


def _canonical_json_bytes(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _normalize_sha256(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
        raise LayeredSpriteError(f"{field} must be exactly 64 hexadecimal characters")
    return value.lower()


def _verify_sha256(data: bytes, expected: Any, field: str) -> str:
    expected_hash = _normalize_sha256(expected, field)
    actual_hash = sha256_bytes(data)
    if not hmac.compare_digest(actual_hash, expected_hash):
        raise LayeredSpriteError(
            f"{field} mismatch: expected {expected_hash}, calculated {actual_hash}"
        )
    return actual_hash


def _mapping(value: Any, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise LayeredSpriteError(f"{field} must be an object")
    return value


def _exact_keys(value: Mapping[str, Any], expected: set[str], field: str) -> None:
    actual = set(value)
    missing = sorted(expected - actual)
    unexpected = actual - expected
    if missing:
        raise LayeredSpriteError(f"{field} is missing required field(s): {', '.join(missing)}")
    if unexpected:
        rendered = ", ".join(sorted(str(key) for key in unexpected))
        raise LayeredSpriteError(f"{field} contains unsupported field(s): {rendered}")


def _identifier(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER_RE.fullmatch(value):
        raise LayeredSpriteError(
            f"{field} must be a ca65-safe identifier matching {_IDENTIFIER_RE.pattern!r}"
        )
    return value


def _integer(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise LayeredSpriteError(f"{field} must be an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        try:
            if text.startswith("$"):
                return int(text[1:], 16)
            return int(text, 0)
        except ValueError as exc:
            raise LayeredSpriteError(f"{field} must be an integer address") from exc
    raise LayeredSpriteError(f"{field} must be an integer address")


def _integer_list(value: Any, length: int, field: str) -> list[int]:
    if not isinstance(value, list) or len(value) != length:
        raise LayeredSpriteError(f"{field} must contain exactly {length} integers")
    if any(isinstance(item, bool) or not isinstance(item, int) for item in value):
        raise LayeredSpriteError(f"{field} must contain exactly {length} integers")
    return list(value)


def decode_nes_2bpp_tile(tile_data: bytes | bytearray | Sequence[int]) -> tuple[int, ...]:
    """Decode one NES tile: low plane, high plane, bit 7 at the left edge."""
    data = bytes(tile_data)
    if len(data) != NES_TILE_BYTES:
        raise LayeredSpriteError(
            f"NES 2bpp tile must contain {NES_TILE_BYTES} bytes, got {len(data)}"
        )

    pixels: list[int] = []
    for y in range(NES_TILE_HEIGHT):
        low = data[y]
        high = data[NES_TILE_HEIGHT + y]
        for x in range(NES_TILE_WIDTH):
            shift = 7 - x
            pixels.append(((low >> shift) & 1) | (((high >> shift) & 1) << 1))
    return tuple(pixels)


def decode_nes_2bpp_tiles(source_data: bytes) -> tuple[tuple[int, ...], ...]:
    """Decode a non-empty, whole-tile NES 2bpp extract."""
    if not source_data:
        raise LayeredSpriteError("NES 2bpp source cannot be empty")
    if len(source_data) % NES_TILE_BYTES:
        raise LayeredSpriteError(
            f"NES 2bpp source length must be a multiple of {NES_TILE_BYTES} bytes; "
            f"got {len(source_data)}"
        )
    return tuple(
        decode_nes_2bpp_tile(source_data[offset:offset + NES_TILE_BYTES])
        for offset in range(0, len(source_data), NES_TILE_BYTES)
    )


def assemble_16x16_frame(
    decoded_tiles: Sequence[Sequence[int]],
    tile_indices: Sequence[int],
    *,
    flip_horizontal: bool = False,
) -> tuple[int, ...]:
    """Assemble four decoded tiles in row-major order, then optionally flip the frame."""
    if len(tile_indices) != 4:
        raise LayeredSpriteError("A 16x16 frame requires exactly four tile indices")
    if not isinstance(flip_horizontal, bool):
        raise LayeredSpriteError("flip_horizontal must be true or false")

    frame = [0] * (FRAME_WIDTH * FRAME_HEIGHT)
    for quadrant, tile_index in enumerate(tile_indices):
        if isinstance(tile_index, bool) or not isinstance(tile_index, int):
            raise LayeredSpriteError("Frame tile indices must be integers")
        if tile_index < 0 or tile_index >= len(decoded_tiles):
            raise LayeredSpriteError(
                f"Frame tile index {tile_index} is outside the decoded tile range "
                f"0-{len(decoded_tiles) - 1}"
            )
        tile = decoded_tiles[tile_index]
        if len(tile) != NES_TILE_WIDTH * NES_TILE_HEIGHT:
            raise LayeredSpriteError(f"Decoded tile {tile_index} is not 8x8")
        origin_x = (quadrant % 2) * NES_TILE_WIDTH
        origin_y = (quadrant // 2) * NES_TILE_HEIGHT
        for y in range(NES_TILE_HEIGHT):
            for x in range(NES_TILE_WIDTH):
                frame[(origin_y + y) * FRAME_WIDTH + origin_x + x] = int(
                    tile[y * NES_TILE_WIDTH + x]
                )

    if flip_horizontal:
        frame = [
            frame[y * FRAME_WIDTH + (FRAME_WIDTH - 1 - x)]
            for y in range(FRAME_HEIGHT)
            for x in range(FRAME_WIDTH)
        ]
    return tuple(frame)


def split_indexed_frame(
    indexed_pixels: Sequence[int],
    transparent_index: int,
    opaque_indices: Sequence[int],
) -> tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...]]:
    """Split an exact 16x16 indexed frame into three top-left-padded masks."""
    if len(indexed_pixels) != FRAME_WIDTH * FRAME_HEIGHT:
        raise LayeredSpriteError("Indexed frame must contain exactly 16x16 pixels")
    if len(opaque_indices) != OPAQUE_LAYER_COUNT or len(set(opaque_indices)) != OPAQUE_LAYER_COUNT:
        raise LayeredSpriteError("Exactly three distinct opaque indices are required")
    if transparent_index in opaque_indices:
        raise LayeredSpriteError("Transparent index cannot also be an opaque index")

    allowed = {transparent_index, *opaque_indices}
    actual = set(indexed_pixels)
    if actual - allowed:
        raise LayeredSpriteError(
            f"Indexed frame contains undeclared source indices: {sorted(actual - allowed)}"
        )
    actual_opaque = actual - {transparent_index}
    if actual_opaque != set(opaque_indices):
        raise LayeredSpriteError(
            "Indexed frame must use exactly the three declared opaque indices; "
            f"found {sorted(actual_opaque)}"
        )

    masks = [[0] * (C64_SPRITE_WIDTH * C64_SPRITE_HEIGHT) for _ in opaque_indices]
    layer_for_index = {source_index: layer for layer, source_index in enumerate(opaque_indices)}
    for y in range(FRAME_HEIGHT):
        for x in range(FRAME_WIDTH):
            source_index = int(indexed_pixels[y * FRAME_WIDTH + x])
            if source_index != transparent_index:
                masks[layer_for_index[source_index]][y * C64_SPRITE_WIDTH + x] = 1
    return tuple(tuple(mask) for mask in masks)  # type: ignore[return-value]


def reconstruct_indexed_frame(
    blocks: Sequence[bytes],
    transparent_index: int,
    opaque_indices: Sequence[int],
) -> tuple[int, ...]:
    """Reconstruct a 16x16 indexed frame and reject overlap or nonzero target padding."""
    if len(blocks) != OPAQUE_LAYER_COUNT or len(opaque_indices) != OPAQUE_LAYER_COUNT:
        raise LayeredSpriteError("Reconstruction requires exactly three layer blocks and indices")
    decoded = [decode_hires_sprite(block) for block in blocks]
    reconstructed: list[int] = []
    for y in range(C64_SPRITE_HEIGHT):
        for x in range(C64_SPRITE_WIDTH):
            offset = y * C64_SPRITE_WIDTH + x
            occupied_layers = [layer for layer, pixels in enumerate(decoded) if pixels[offset]]
            if len(occupied_layers) > 1:
                raise LayeredSpriteError(f"Layer planes overlap at target pixel ({x}, {y})")
            if x >= FRAME_WIDTH or y >= FRAME_HEIGHT:
                if occupied_layers:
                    raise LayeredSpriteError(
                        f"Target padding must be transparent; found a pixel at ({x}, {y})"
                    )
                continue
            reconstructed.append(
                opaque_indices[occupied_layers[0]] if occupied_layers else transparent_index
            )
    return tuple(reconstructed)


def c64_sprite_pointer(address: int, vic_bank_start: int) -> int:
    """Calculate a VIC-II sprite pointer after validating bank and 64-byte alignment."""
    if vic_bank_start not in (0x0000, 0x4000, 0x8000, 0xC000):
        raise LayeredSpriteError("VIC bank start must be one of $0000, $4000, $8000, or $C000")
    if address % C64_SPRITE_BLOCK_BYTES:
        raise LayeredSpriteError(f"Sprite address ${address:04X} is not 64-byte aligned")
    offset = address - vic_bank_start
    if offset < 0 or offset + C64_SPRITE_BLOCK_BYTES > 0x4000:
        raise LayeredSpriteError(
            f"Sprite block at ${address:04X} is outside VIC bank ${vic_bank_start:04X}"
        )
    return offset // C64_SPRITE_BLOCK_BYTES


def _parse_manifest_bytes(manifest_data: bytes, suffix: str) -> Mapping[str, Any]:
    try:
        text = manifest_data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise LayeredSpriteError("Manifest must be UTF-8 text") from exc

    if suffix.lower() in (".yaml", ".yml"):
        try:
            import yaml
        except ImportError as exc:
            raise LayeredSpriteError(
                "PyYAML is required for YAML manifests; install requirements-ai.txt"
            ) from exc
        try:
            parsed = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise LayeredSpriteError(f"Invalid YAML manifest: {exc}") from exc
    elif suffix.lower() == ".json":
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise LayeredSpriteError(f"Invalid JSON manifest: {exc}") from exc
    else:
        raise LayeredSpriteError("Manifest filename must end in .json, .yaml, or .yml")
    return _mapping(parsed, "manifest")


def load_pinned_manifest(path: Path, expected_sha256: str) -> tuple[Mapping[str, Any], str]:
    """Read and hash-verify a JSON/YAML manifest before parsing it."""
    data = path.read_bytes()
    manifest_hash = _verify_sha256(data, expected_sha256, "manifest SHA-256")
    return _parse_manifest_bytes(data, path.suffix), manifest_hash


def _validate_conversion_policy(conversion: Mapping[str, Any]) -> tuple[int, tuple[int, int, int]]:
    expected_keys = {
        "tile_width", "tile_height", "frame_width", "frame_height",
        "transparent_index", "opaque_indices", "bit_order", "plane_order",
        "resize", "dither", "merge_colors", "sprite_mode", "placement", "padding",
    }
    _exact_keys(conversion, expected_keys, "conversion")
    fixed_values = {
        "tile_width": NES_TILE_WIDTH,
        "tile_height": NES_TILE_HEIGHT,
        "frame_width": FRAME_WIDTH,
        "frame_height": FRAME_HEIGHT,
        "bit_order": "msb-left",
        "plane_order": "low-then-high",
        "resize": False,
        "dither": False,
        "merge_colors": False,
        "sprite_mode": "hires",
        "placement": "top-left",
        "padding": "transparent",
    }
    for field, required in fixed_values.items():
        if conversion[field] != required or isinstance(required, bool) and not isinstance(
            conversion[field], bool
        ):
            raise LayeredSpriteError(f"conversion.{field} must be {required!r}")

    transparent_index = _integer(conversion["transparent_index"], "conversion.transparent_index")
    opaque = _integer_list(
        conversion["opaque_indices"], OPAQUE_LAYER_COUNT, "conversion.opaque_indices"
    )
    if len(set(opaque)) != OPAQUE_LAYER_COUNT:
        raise LayeredSpriteError("conversion.opaque_indices must be distinct")
    if {transparent_index, *opaque} != {0, 1, 2, 3}:
        raise LayeredSpriteError(
            "NES 2bpp conversion must declare one transparent and three opaque indices covering 0-3"
        )
    return transparent_index, tuple(opaque)


def _validate_palette(
    palette: Mapping[str, Any], opaque_indices: Sequence[int]
) -> dict[str, tuple[int, int, int]]:
    _exact_keys(
        palette,
        {"converter", "source_format", "target_format", "c64_palette", "variants"},
        "palette",
    )
    required_strings = {
        "converter": "ardk-palette-converter",
        "source_format": "nes",
        "target_format": "c64",
        "c64_palette": "vice-3.10-colodore-pal",
    }
    for field, required in required_strings.items():
        if palette[field] != required:
            raise LayeredSpriteError(f"palette.{field} must be {required!r}")

    variants = _mapping(palette["variants"], "palette.variants")
    if not variants:
        raise LayeredSpriteError("palette.variants cannot be empty")
    if any(not isinstance(name, str) for name in variants):
        raise LayeredSpriteError("palette variant names must be strings")
    converter = PaletteConverter()
    validated: dict[str, tuple[int, int, int]] = {}
    for variant_name in sorted(variants):
        _identifier(variant_name, "palette variant name")
        variant = _mapping(variants[variant_name], f"palette.variants.{variant_name}")
        _exact_keys(variant, {"source_values", "target_values"}, f"palette.variants.{variant_name}")
        source_values = _integer_list(
            variant["source_values"], len(opaque_indices),
            f"palette.variants.{variant_name}.source_values",
        )
        target_values = _integer_list(
            variant["target_values"], len(opaque_indices),
            f"palette.variants.{variant_name}.target_values",
        )
        if any(value < 0 or value > 0x3F for value in source_values):
            raise LayeredSpriteError(
                f"palette.variants.{variant_name}.source_values must be NES indices 0-63"
            )
        if any(value < 0 or value > 0x0F for value in target_values):
            raise LayeredSpriteError(
                f"palette.variants.{variant_name}.target_values must be C64 indices 0-15"
            )
        calculated = converter.convert_raw(
            source_values, PaletteFormat.NES_6BIT, PaletteFormat.C64_4BIT
        )
        if calculated != target_values:
            raise LayeredSpriteError(
                f"palette variant {variant_name!r} pins {target_values}, but the declared "
                f"ARDK conversion calculates {calculated}"
            )
        if len(set(target_values)) != OPAQUE_LAYER_COUNT:
            raise LayeredSpriteError(
                f"palette variant {variant_name!r} merges opaque layer colors; "
                "three distinct C64 indices are required"
            )
        validated[variant_name] = tuple(target_values)
    return validated


def _validate_target(target: Mapping[str, Any], block_count: int) -> dict[str, Any]:
    _exact_keys(
        target,
        {
            "vic_bank_start", "reservation_start", "reservation_end",
            "allocation_start", "allocation_end", "ca65_segment",
        },
        "target",
    )
    bank = _integer(target["vic_bank_start"], "target.vic_bank_start")
    reservation_start = _integer(target["reservation_start"], "target.reservation_start")
    reservation_end = _integer(target["reservation_end"], "target.reservation_end")
    allocation_start = _integer(target["allocation_start"], "target.allocation_start")
    allocation_end = _integer(target["allocation_end"], "target.allocation_end")
    ca65_segment = _identifier(target["ca65_segment"], "target.ca65_segment")

    if reservation_start < C64_LAYERED_SPRITE_RESERVATION_START or (
        reservation_end > C64_LAYERED_SPRITE_RESERVATION_END
    ):
        raise LayeredSpriteError(
            "Declared reservation must stay within the supported $5800-$67FF sprite range"
        )
    if reservation_start > reservation_end:
        raise LayeredSpriteError("target reservation start must not exceed its end")
    if reservation_start % C64_SPRITE_BLOCK_BYTES or (
        reservation_end + 1
    ) % C64_SPRITE_BLOCK_BYTES:
        raise LayeredSpriteError("Target reservation must use complete 64-byte blocks")
    if allocation_start % C64_SPRITE_BLOCK_BYTES:
        raise LayeredSpriteError("target.allocation_start must be 64-byte aligned")
    if allocation_start < reservation_start or allocation_end > reservation_end:
        raise LayeredSpriteError("Target allocation is outside the declared reservation")
    expected_end = allocation_start + block_count * C64_SPRITE_BLOCK_BYTES - 1
    if allocation_end != expected_end:
        raise LayeredSpriteError(
            f"target.allocation_end must be ${expected_end:04X} for {block_count} blocks"
        )

    addresses = tuple(
        allocation_start + block * C64_SPRITE_BLOCK_BYTES for block in range(block_count)
    )
    pointers = tuple(c64_sprite_pointer(address, bank) for address in addresses)
    return {
        "vic_bank_start": bank,
        "reservation_start": reservation_start,
        "reservation_end": reservation_end,
        "allocation_start": allocation_start,
        "allocation_end": allocation_end,
        "ca65_segment": ca65_segment,
        "addresses": addresses,
        "pointers": pointers,
    }


def _format_ca65(
    asset_name: str,
    frames: Sequence[LayeredFrame],
    palette_variants: Mapping[str, Sequence[int]],
    target: Mapping[str, Any],
    source_hash: str,
    manifest_hash: str,
) -> str:
    data_symbol = f"sprite_{asset_name}_data"
    constant_prefix = f"SPRITE_{asset_name.upper()}"
    lines = [
        "; Auto-generated by ARDK c64_layered_sprite.py",
        "; Format: three disjoint VIC-II hires pointer blocks per indexed 16x16 frame",
        f"; Source SHA-256: {source_hash}",
        f"; Manifest SHA-256: {manifest_hash}",
        f'.segment "{target["ca65_segment"]}"',
        ".align 64",
        f".export {data_symbol}",
        "",
        f"{data_symbol}:",
        f'    .assert {data_symbol} = ${target["allocation_start"]:04X}, lderror, '
        f'"{data_symbol} must start at ${target["allocation_start"]:04X}"',
    ]
    for frame in frames:
        for layer, block in enumerate(frame.blocks):
            symbol = f"sprite_{asset_name}_{frame.name}_layer_{layer}"
            lines.extend([
                f".export {symbol}",
                f"{symbol}:",
                f'    .assert {symbol} = ${frame.addresses[layer]:04X}, lderror, '
                f'"{symbol} address mismatch"',
            ])
            for offset in range(0, len(block), 8):
                row = block[offset:offset + 8]
                lines.append("    .byte " + ", ".join(f"${value:02X}" for value in row))
    lines.extend([
        f'    .assert * = ${target["allocation_end"] + 1:04X}, lderror, '
        f'"{data_symbol} size mismatch"',
        "",
    ])

    for frame in frames:
        frame_prefix = f"{constant_prefix}_{frame.name.upper()}"
        for layer, pointer in enumerate(frame.pointers):
            name = f"{frame_prefix}_LAYER_{layer}_POINTER"
            lines.extend([f".export {name}", f"{name} = ${pointer:02X}"])
    lines.append("")
    for variant_name in sorted(palette_variants):
        variant_prefix = f"{constant_prefix}_{variant_name.upper()}"
        for layer, color in enumerate(palette_variants[variant_name]):
            name = f"{variant_prefix}_LAYER_{layer}_COLOR"
            lines.extend([f".export {name}", f"{name} = ${color:02X}"])
    lines.append("")
    return "\n".join(lines)


def convert_nes_to_c64_layered(
    source_data: bytes,
    manifest: Mapping[str, Any],
    *,
    manifest_sha256: str,
) -> LayeredSpriteBundle:
    """Convert data according to an already hash-verified strict manifest."""
    _exact_keys(
        manifest,
        {"schema", "asset", "source", "conversion", "frames", "palette", "target"},
        "manifest",
    )
    if manifest["schema"] != MANIFEST_SCHEMA:
        raise LayeredSpriteError(f"manifest.schema must be {MANIFEST_SCHEMA!r}")
    asset_name = _identifier(manifest["asset"], "manifest.asset")
    normalized_manifest_hash = _normalize_sha256(manifest_sha256, "manifest SHA-256")

    source = _mapping(manifest["source"], "source")
    _exact_keys(source, {"format", "sha256"}, "source")
    if source["format"] != "nes-2bpp":
        raise LayeredSpriteError("source.format must be 'nes-2bpp'")
    source_hash = _verify_sha256(source_data, source["sha256"], "source SHA-256")
    decoded_tiles = decode_nes_2bpp_tiles(source_data)

    conversion = _mapping(manifest["conversion"], "conversion")
    transparent_index, opaque_indices = _validate_conversion_policy(conversion)
    palette_variants = _validate_palette(
        _mapping(manifest["palette"], "palette"), opaque_indices
    )

    frame_definitions = manifest["frames"]
    if not isinstance(frame_definitions, list) or not frame_definitions:
        raise LayeredSpriteError("frames must be a non-empty list")
    seen_names: set[str] = set()
    validated_frame_definitions: list[tuple[str, list[int], bool]] = []
    for frame_index, frame_value in enumerate(frame_definitions):
        frame = _mapping(frame_value, f"frames[{frame_index}]")
        _exact_keys(frame, {"name", "tiles", "flip_horizontal"}, f"frames[{frame_index}]")
        name = _identifier(frame["name"], f"frames[{frame_index}].name")
        if name in seen_names:
            raise LayeredSpriteError(f"Frame name {name!r} is duplicated")
        seen_names.add(name)
        tile_indices = _integer_list(frame["tiles"], 4, f"frames[{frame_index}].tiles")
        flip_horizontal = frame["flip_horizontal"]
        if not isinstance(flip_horizontal, bool):
            raise LayeredSpriteError(f"frames[{frame_index}].flip_horizontal must be true or false")
        validated_frame_definitions.append((name, tile_indices, flip_horizontal))

    block_count = len(validated_frame_definitions) * OPAQUE_LAYER_COUNT
    target = _validate_target(_mapping(manifest["target"], "target"), block_count)
    addresses = target["addresses"]
    pointers = target["pointers"]

    frames: list[LayeredFrame] = []
    for frame_index, (name, tile_indices, flip_horizontal) in enumerate(
        validated_frame_definitions
    ):
        indexed = assemble_16x16_frame(
            decoded_tiles, tile_indices, flip_horizontal=flip_horizontal
        )
        masks = split_indexed_frame(indexed, transparent_index, opaque_indices)
        blocks = tuple(encode_hires_sprite(mask) for mask in masks)
        reconstructed = reconstruct_indexed_frame(blocks, transparent_index, opaque_indices)
        if reconstructed != indexed:
            raise LayeredSpriteError(
                f"Frame {name!r} failed exact indexed reconstruction verification"
            )
        block_offset = frame_index * OPAQUE_LAYER_COUNT
        frames.append(LayeredFrame(
            name=name,
            indexed_pixels=indexed,
            blocks=blocks,  # type: ignore[arg-type]
            addresses=tuple(addresses[block_offset:block_offset + OPAQUE_LAYER_COUNT]),
            pointers=tuple(pointers[block_offset:block_offset + OPAQUE_LAYER_COUNT]),
        ))

    binary_data = b"".join(block for frame in frames for block in frame.blocks)
    ca65_include = _format_ca65(
        asset_name, frames, palette_variants, target, source_hash, normalized_manifest_hash
    )
    ca65_bytes = ca65_include.encode("utf-8")
    provenance = {
        "generator": f"ardk-c64-layered-sprite/{GENERATOR_VERSION}",
        "manifest_schema": MANIFEST_SCHEMA,
        "manifest_sha256": normalized_manifest_hash,
        "source_format": "nes-2bpp",
        "source_sha256": source_hash,
    }
    provenance_hash = sha256_bytes(_canonical_json_bytes(provenance))
    metadata = {
        "schema": "ardk.c64-layered-hires-metadata.v1",
        "asset": asset_name,
        "generator": {
            "name": "ardk-c64-layered-sprite",
            "version": GENERATOR_VERSION,
            "processing": {
                "resize": False,
                "dither": False,
                "merge_colors": False,
                "sprite_mode": "hires",
                "placement": "top-left",
                "padding": "transparent",
                "deduplicate_blocks": False,
            },
        },
        "provenance": {**provenance, "sha256": provenance_hash},
        "source": {
            "bytes": len(source_data),
            "format": "nes-2bpp",
            "sha256": source_hash,
            "tile_count": len(decoded_tiles),
        },
        "indexed_format": {
            "frame_width": FRAME_WIDTH,
            "frame_height": FRAME_HEIGHT,
            "transparent_index": transparent_index,
            "opaque_indices": list(opaque_indices),
        },
        "target": {
            "vic_bank_start": target["vic_bank_start"],
            "reservation_start": target["reservation_start"],
            "reservation_end": target["reservation_end"],
            "allocation_start": target["allocation_start"],
            "allocation_end": target["allocation_end"],
            "ca65_segment": target["ca65_segment"],
            "sprite_width": C64_SPRITE_WIDTH,
            "sprite_height": C64_SPRITE_HEIGHT,
            "block_bytes": C64_SPRITE_BLOCK_BYTES,
        },
        "palette_variants": {
            name: {"c64_indices": list(values)}
            for name, values in sorted(palette_variants.items())
        },
        "frames": [
            {
                "name": frame.name,
                "indexed_sha256": sha256_bytes(bytes(frame.indexed_pixels)),
                "reconstruction_sha256": sha256_bytes(bytes(reconstruct_indexed_frame(
                    frame.blocks, transparent_index, opaque_indices
                ))),
                "layers": [
                    {
                        "source_index": opaque_indices[layer],
                        "address": frame.addresses[layer],
                        "pointer": frame.pointers[layer],
                        "sha256": sha256_bytes(frame.blocks[layer]),
                    }
                    for layer in range(OPAQUE_LAYER_COUNT)
                ],
            }
            for frame in frames
        ],
        "artifacts": {
            "binary": {"bytes": len(binary_data), "sha256": sha256_bytes(binary_data)},
            "ca65": {"bytes": len(ca65_bytes), "sha256": sha256_bytes(ca65_bytes)},
        },
    }
    metadata_json = json.dumps(metadata, indent=2, sort_keys=True) + "\n"
    metadata_hash = sha256_bytes(metadata_json.encode("utf-8"))
    report = {
        "asset": asset_name,
        "frames": len(frames),
        "layers_per_frame": OPAQUE_LAYER_COUNT,
        "blocks": block_count,
        "bytes": len(binary_data),
        "source_sha256": source_hash,
        "manifest_sha256": normalized_manifest_hash,
        "provenance_sha256": provenance_hash,
        "artifacts": {
            "binary_sha256": sha256_bytes(binary_data),
            "ca65_sha256": sha256_bytes(ca65_bytes),
            "metadata_sha256": metadata_hash,
        },
    }
    return LayeredSpriteBundle(
        asset_name=asset_name,
        frames=tuple(frames),
        binary_data=binary_data,
        ca65_include=ca65_include,
        metadata_json=metadata_json,
        report=report,
    )


def convert_pinned_files(
    source_path: Path,
    manifest_path: Path,
    expected_manifest_sha256: str,
) -> LayeredSpriteBundle:
    """Hash-verify and convert source and manifest files without logging raw bytes."""
    manifest, manifest_hash = load_pinned_manifest(manifest_path, expected_manifest_sha256)
    return convert_nes_to_c64_layered(
        source_path.read_bytes(), manifest, manifest_sha256=manifest_hash
    )


def write_bundle(bundle: LayeredSpriteBundle, output_directory: Path) -> dict[str, Path]:
    """Write all deterministic artifacts and return their paths."""
    output_directory.mkdir(parents=True, exist_ok=True)
    paths = {
        "binary": output_directory / f"{bundle.asset_name}.sprites.bin",
        "ca65": output_directory / f"{bundle.asset_name}.sprites.inc",
        "metadata": output_directory / f"{bundle.asset_name}.sprites.metadata.json",
    }
    paths["binary"].write_bytes(bundle.binary_data)
    paths["ca65"].write_text(bundle.ca65_include, encoding="utf-8", newline="\n")
    paths["metadata"].write_text(bundle.metadata_json, encoding="utf-8", newline="\n")
    return paths


__all__ = [
    "MANIFEST_SCHEMA",
    "GENERATOR_VERSION",
    "NES_TILE_BYTES",
    "NES_TILE_WIDTH",
    "NES_TILE_HEIGHT",
    "FRAME_WIDTH",
    "FRAME_HEIGHT",
    "OPAQUE_LAYER_COUNT",
    "C64_LAYERED_SPRITE_RESERVATION_START",
    "C64_LAYERED_SPRITE_RESERVATION_END",
    "LayeredSpriteError",
    "LayeredFrame",
    "LayeredSpriteBundle",
    "sha256_bytes",
    "decode_nes_2bpp_tile",
    "decode_nes_2bpp_tiles",
    "assemble_16x16_frame",
    "split_indexed_frame",
    "reconstruct_indexed_frame",
    "c64_sprite_pointer",
    "load_pinned_manifest",
    "convert_nes_to_c64_layered",
    "convert_pinned_files",
    "write_bundle",
]
