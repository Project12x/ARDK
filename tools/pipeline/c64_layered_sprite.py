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


MANIFEST_SCHEMA = "ardk.nes2bpp-c64-layered-hires.v2"
MANIFEST_SCHEMA_V3 = "ardk.nes2bpp-c64-layered-hires.v3"
GENERATOR_VERSION = "1.3.1"
NES_TILE_BYTES = 16
NES_TILE_WIDTH = 8
NES_TILE_HEIGHT = 8
FRAME_WIDTH = 16
FRAME_HEIGHT = 16
OPAQUE_LAYER_COUNT = 3
C64_LAYERED_SPRITE_RESERVATION_START = 0x5800
C64_LAYERED_SPRITE_RESERVATION_END = 0x67FF

# Defaults are deliberately well above the eight-frame player profile while
# hard maxima keep direct API and CLI configuration inside a small, auditable
# local-asset envelope. The 4 KiB output maximum is the complete $5800-$67FF
# reservation; three 64-byte blocks therefore cap a bundle at 21 frames.
DEFAULT_MAX_MANIFEST_BYTES = 256 * 1024
DEFAULT_MAX_SOURCE_BYTES = 256 * 1024
DEFAULT_MAX_TILE_COUNT = 4096
DEFAULT_MAX_TILE_INDEX = 4095
DEFAULT_MAX_MANIFEST_DEPTH = 32
DEFAULT_MAX_COLLECTION_ITEMS = 4096
DEFAULT_MAX_STRING_CHARS = 4096
DEFAULT_MAX_MANIFEST_NODES = 16384
DEFAULT_MAX_FRAMES = 16
DEFAULT_MAX_PALETTE_VARIANTS = 16
DEFAULT_MAX_OUTPUT_BYTES = 4096

_SAFE_MAXIMA = {
    "max_manifest_bytes": 1024 * 1024,
    "max_source_bytes": 1024 * 1024,
    "max_tile_count": 65536,
    "max_tile_index": 65535,
    "max_manifest_depth": 64,
    "max_collection_items": 16384,
    "max_string_chars": 32768,
    "max_manifest_nodes": 65536,
    "max_frames": 21,
    "max_palette_variants": 64,
    "max_output_bytes": 4096,
}

_SHA256_RE = re.compile(r"[0-9a-fA-F]{64}\Z")
_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


class LayeredSpriteError(ValueError):
    """Raised when exact layered-sprite conversion cannot be proven safe."""


@dataclass(frozen=True)
class LayeredSpriteLimits:
    """Configurable conversion limits constrained by fixed safe maxima."""

    max_manifest_bytes: int = DEFAULT_MAX_MANIFEST_BYTES
    max_source_bytes: int = DEFAULT_MAX_SOURCE_BYTES
    max_tile_count: int = DEFAULT_MAX_TILE_COUNT
    max_tile_index: int = DEFAULT_MAX_TILE_INDEX
    max_manifest_depth: int = DEFAULT_MAX_MANIFEST_DEPTH
    max_collection_items: int = DEFAULT_MAX_COLLECTION_ITEMS
    max_string_chars: int = DEFAULT_MAX_STRING_CHARS
    max_manifest_nodes: int = DEFAULT_MAX_MANIFEST_NODES
    max_frames: int = DEFAULT_MAX_FRAMES
    max_palette_variants: int = DEFAULT_MAX_PALETTE_VARIANTS
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES

    def __post_init__(self) -> None:
        for field, safe_maximum in _SAFE_MAXIMA.items():
            value = getattr(self, field)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise LayeredSpriteError(f"resource limit {field} must be a positive integer")
            if value > safe_maximum:
                raise LayeredSpriteError(f"resource limit {field} exceeds its safe maximum")


_DEFAULT_LIMITS = LayeredSpriteLimits()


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


def normalize_nes_ppu_tile_ids(
    ppu_tile_ids: Sequence[int],
    *,
    pattern_base: int,
    pattern_byte_length: int,
) -> tuple[int, ...]:
    """Translate NES PPU tile IDs to raw indexes in one transferred pattern block.

    Descriptor tables name PPU tile IDs, while an extracted pattern block is a
    zero-based byte stream.  Keeping this conversion here prevents callers from
    silently treating one address space as the other.
    """
    if isinstance(pattern_base, bool) or not isinstance(pattern_base, int) or not 0 <= pattern_base <= 0xFF:
        raise LayeredSpriteError("pattern_base must be an 8-bit PPU tile ID")
    if isinstance(pattern_byte_length, bool) or not isinstance(pattern_byte_length, int) or pattern_byte_length <= 0:
        raise LayeredSpriteError("pattern_byte_length must be a positive integer")
    if pattern_byte_length % NES_TILE_BYTES:
        raise LayeredSpriteError("pattern_byte_length must be a multiple of 16")
    tile_count = pattern_byte_length // NES_TILE_BYTES
    if pattern_base + tile_count > 0x100:
        raise LayeredSpriteError("pattern block exceeds the NES PPU tile range")
    normalized: list[int] = []
    for index, tile_id in enumerate(ppu_tile_ids):
        if isinstance(tile_id, bool) or not isinstance(tile_id, int) or not 0 <= tile_id <= 0xFF:
            raise LayeredSpriteError(f"ppu_tile_ids[{index}] must be an 8-bit PPU tile ID")
        raw_index = tile_id - pattern_base
        if not 0 <= raw_index < tile_count:
            raise LayeredSpriteError(f"ppu_tile_ids[{index}] is outside the transferred pattern block")
        normalized.append(raw_index)
    return tuple(normalized)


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
        raise LayeredSpriteError(f"{field} mismatch")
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
        raise LayeredSpriteError(f"{field} contains unsupported field(s)")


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
        except ValueError:
            raise LayeredSpriteError(f"{field} must be an integer address") from None
    raise LayeredSpriteError(f"{field} must be an integer address")


def _integer_list(value: Any, length: int, field: str) -> list[int]:
    if not isinstance(value, list) or len(value) != length:
        raise LayeredSpriteError(f"{field} must contain exactly {length} integers")
    if any(isinstance(item, bool) or not isinstance(item, int) for item in value):
        raise LayeredSpriteError(f"{field} must contain exactly {length} integers")
    return list(value)


def _positive_integer(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise LayeredSpriteError(f"{field} must be a positive integer")
    return value


def _read_bounded_file(path: Path, maximum_bytes: int, kind: str) -> bytes:
    """Read at most maximum_bytes without exposing paths or file content in errors."""
    try:
        with path.open("rb") as handle:
            data = handle.read(maximum_bytes + 1)
    except OSError:
        raise LayeredSpriteError(f"Unable to read {kind} file") from None
    if len(data) > maximum_bytes:
        raise LayeredSpriteError(f"{kind} file exceeds the configured byte limit")
    return data


def _validate_manifest_resource_shape(value: Any, limits: LayeredSpriteLimits) -> None:
    """Bound parsed/direct manifest structure before schema-specific traversal."""
    nodes = 0
    active: set[int] = set()

    def visit(item: Any, depth: int) -> None:
        nonlocal nodes
        nodes += 1
        if nodes > limits.max_manifest_nodes:
            raise LayeredSpriteError("manifest exceeds the configured node limit")
        if depth > limits.max_manifest_depth:
            raise LayeredSpriteError("manifest exceeds the configured nesting-depth limit")
        if isinstance(item, str):
            if len(item) > limits.max_string_chars:
                raise LayeredSpriteError("manifest contains a string above the configured limit")
            return
        if isinstance(item, Mapping):
            if len(item) > limits.max_collection_items:
                raise LayeredSpriteError("manifest contains a mapping above the configured limit")
            identity = id(item)
            if identity in active:
                raise LayeredSpriteError("manifest cannot contain cyclic collections")
            active.add(identity)
            try:
                for key, child in item.items():
                    visit(key, depth + 1)
                    visit(child, depth + 1)
            finally:
                active.remove(identity)
            return
        if isinstance(item, (list, tuple)):
            if len(item) > limits.max_collection_items:
                raise LayeredSpriteError("manifest contains a sequence above the configured limit")
            identity = id(item)
            if identity in active:
                raise LayeredSpriteError("manifest cannot contain cyclic collections")
            active.add(identity)
            try:
                for child in item:
                    visit(child, depth + 1)
            finally:
                active.remove(identity)

    visit(value, 1)


def decode_nes_2bpp_tile(tile_data: bytes | bytearray | Sequence[int]) -> tuple[int, ...]:
    """Decode one NES tile: low plane, high plane, bit 7 at the left edge."""
    data = bytes(tile_data)
    if len(data) != NES_TILE_BYTES:
        raise LayeredSpriteError(f"NES 2bpp tile must contain {NES_TILE_BYTES} bytes")

    pixels: list[int] = []
    for y in range(NES_TILE_HEIGHT):
        low = data[y]
        high = data[NES_TILE_HEIGHT + y]
        for x in range(NES_TILE_WIDTH):
            shift = 7 - x
            pixels.append(((low >> shift) & 1) | (((high >> shift) & 1) << 1))
    return tuple(pixels)


def decode_nes_2bpp_tiles(
    source_data: bytes,
    *,
    max_tile_count: int = DEFAULT_MAX_TILE_COUNT,
) -> tuple[tuple[int, ...], ...]:
    """Decode a non-empty, whole-tile NES 2bpp extract."""
    if not source_data:
        raise LayeredSpriteError("NES 2bpp source cannot be empty")
    if len(source_data) % NES_TILE_BYTES:
        raise LayeredSpriteError(
            f"NES 2bpp source length must be a multiple of {NES_TILE_BYTES} bytes"
        )
    tile_count = len(source_data) // NES_TILE_BYTES
    if tile_count > max_tile_count:
        raise LayeredSpriteError("NES 2bpp source exceeds the configured tile-count limit")
    return tuple(
        decode_nes_2bpp_tile(source_data[offset:offset + NES_TILE_BYTES])
        for offset in range(0, len(source_data), NES_TILE_BYTES)
    )


def assemble_16x16_frame(
    decoded_tiles: Sequence[Sequence[int]],
    tile_indices: Sequence[int],
    *,
    flip_horizontal: bool = False,
    max_tile_index: int = DEFAULT_MAX_TILE_INDEX,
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
        if tile_index > max_tile_index:
            raise LayeredSpriteError("Frame tile index exceeds the configured index limit")
        if tile_index < 0 or tile_index >= len(decoded_tiles):
            raise LayeredSpriteError("Frame tile index is outside the decoded tile range")
        tile = decoded_tiles[tile_index]
        if len(tile) != NES_TILE_WIDTH * NES_TILE_HEIGHT:
            raise LayeredSpriteError("Decoded tile is not 8x8")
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


def assemble_nes_frame(
    decoded_tiles: Sequence[Sequence[int]],
    tile_indices: Sequence[int],
    *,
    frame_height: int,
    flip_horizontal: bool = False,
    max_tile_index: int = DEFAULT_MAX_TILE_INDEX,
) -> tuple[int, ...]:
    """Assemble an exact 16x8 or 16x16 NES frame without resampling it."""
    if frame_height not in (8, FRAME_HEIGHT):
        raise LayeredSpriteError("frame_height must be 8 or 16")
    expected_tiles = (frame_height // NES_TILE_HEIGHT) * 2
    if len(tile_indices) != expected_tiles:
        raise LayeredSpriteError(f"A 16x{frame_height} frame requires exactly {expected_tiles} tile indices")
    if frame_height == FRAME_HEIGHT:
        return assemble_16x16_frame(
            decoded_tiles, tile_indices, flip_horizontal=flip_horizontal, max_tile_index=max_tile_index
        )
    if not isinstance(flip_horizontal, bool):
        raise LayeredSpriteError("flip_horizontal must be true or false")
    frame = [0] * (FRAME_WIDTH * frame_height)
    for quadrant, tile_index in enumerate(tile_indices):
        if isinstance(tile_index, bool) or not isinstance(tile_index, int):
            raise LayeredSpriteError("Frame tile indices must be integers")
        if tile_index > max_tile_index:
            raise LayeredSpriteError("Frame tile index exceeds the configured index limit")
        if tile_index < 0 or tile_index >= len(decoded_tiles):
            raise LayeredSpriteError("Frame tile index is outside the decoded tile range")
        tile = decoded_tiles[tile_index]
        if len(tile) != NES_TILE_WIDTH * NES_TILE_HEIGHT:
            raise LayeredSpriteError("Decoded tile is not 8x8")
        origin_x = quadrant * NES_TILE_WIDTH
        for y in range(NES_TILE_HEIGHT):
            for x in range(NES_TILE_WIDTH):
                frame[y * FRAME_WIDTH + origin_x + x] = int(tile[y * NES_TILE_WIDTH + x])
    if flip_horizontal:
        frame = [
            frame[y * FRAME_WIDTH + (FRAME_WIDTH - 1 - x)]
            for y in range(frame_height)
            for x in range(FRAME_WIDTH)
        ]
    return tuple(frame)


def assemble_nes_8x16_oam_records(
    decoded_tiles: Sequence[Sequence[int]],
    top_tile_indices: Sequence[int],
    *,
    record_flip_horizontal: Sequence[bool] | None = None,
    record_flip_vertical: Sequence[bool] | None = None,
    flip_horizontal: bool = False,
    flip_vertical: bool = False,
    max_tile_index: int = DEFAULT_MAX_TILE_INDEX,
) -> tuple[int, ...]:
    """Assemble one or two normalized NES 8x16 OAM records into 16x16 pixels.

    Each record names its top 8x8 tile; the following tile supplies its lower
    half, matching NES 8x16 sprite semantics after callers normalize the PPU
    tile IDs into one extracted pattern block. Per-record flips model OAM
    attributes before optional whole-object flips model a renderer that swaps
    and flips a sprite pair. A single record is left-aligned and the unused
    right half remains transparent.
    """
    record_count = len(top_tile_indices)
    if record_count not in (1, 2):
        raise LayeredSpriteError("An NES 8x16 OAM frame requires one or two top tile indices")
    if not isinstance(flip_horizontal, bool) or not isinstance(flip_vertical, bool):
        raise LayeredSpriteError("whole-object flips must be true or false")

    def normalize_flips(values: Sequence[bool] | None, field: str) -> tuple[bool, ...]:
        if values is None:
            return (False,) * record_count
        if len(values) != record_count or any(not isinstance(value, bool) for value in values):
            raise LayeredSpriteError(f"{field} must contain one boolean per OAM record")
        return tuple(values)

    record_hflips = normalize_flips(record_flip_horizontal, "record_flip_horizontal")
    record_vflips = normalize_flips(record_flip_vertical, "record_flip_vertical")
    frame = [0] * (FRAME_WIDTH * FRAME_HEIGHT)
    for record_index, top_tile_index in enumerate(top_tile_indices):
        if isinstance(top_tile_index, bool) or not isinstance(top_tile_index, int):
            raise LayeredSpriteError("OAM top tile indices must be integers")
        if top_tile_index < 0 or top_tile_index + 1 > max_tile_index:
            raise LayeredSpriteError("OAM 8x16 tile pair exceeds the configured index limit")
        if top_tile_index + 1 >= len(decoded_tiles):
            raise LayeredSpriteError("OAM 8x16 tile pair is outside the decoded tile range")
        for destination_y in range(FRAME_HEIGHT):
            source_y = FRAME_HEIGHT - 1 - destination_y if record_vflips[record_index] else destination_y
            tile = decoded_tiles[top_tile_index + (source_y // NES_TILE_HEIGHT)]
            if len(tile) != NES_TILE_WIDTH * NES_TILE_HEIGHT:
                raise LayeredSpriteError("Decoded tile is not 8x8")
            tile_y = source_y % NES_TILE_HEIGHT
            for destination_x in range(NES_TILE_WIDTH):
                source_x = NES_TILE_WIDTH - 1 - destination_x if record_hflips[record_index] else destination_x
                frame[destination_y * FRAME_WIDTH + record_index * NES_TILE_WIDTH + destination_x] = int(
                    tile[tile_y * NES_TILE_WIDTH + source_x]
                )

    if flip_horizontal:
        frame = [
            frame[y * FRAME_WIDTH + (FRAME_WIDTH - 1 - x)]
            for y in range(FRAME_HEIGHT)
            for x in range(FRAME_WIDTH)
        ]
    if flip_vertical:
        frame = [
            frame[(FRAME_HEIGHT - 1 - y) * FRAME_WIDTH + x]
            for y in range(FRAME_HEIGHT)
            for x in range(FRAME_WIDTH)
        ]
    return tuple(frame)


def split_indexed_frame(
    indexed_pixels: Sequence[int],
    transparent_index: int,
    opaque_indices: Sequence[int],
    *,
    frame_width: int = FRAME_WIDTH,
    frame_height: int = FRAME_HEIGHT,
) -> tuple[tuple[int, ...], ...]:
    """Split an exact 8/16-wide indexed frame into one to three hires masks."""
    if frame_width not in (NES_TILE_WIDTH, FRAME_WIDTH):
        raise LayeredSpriteError("frame_width must be 8 or 16")
    if frame_height not in (8, FRAME_HEIGHT):
        raise LayeredSpriteError("frame_height must be 8 or 16")
    if len(indexed_pixels) != frame_width * frame_height:
        raise LayeredSpriteError(
            f"Indexed frame must contain exactly {frame_width}x{frame_height} pixels"
        )
    if not 1 <= len(opaque_indices) <= OPAQUE_LAYER_COUNT:
        raise LayeredSpriteError("One to three opaque indices are required")
    if len(set(opaque_indices)) != len(opaque_indices):
        raise LayeredSpriteError("Opaque indices must be distinct")
    if transparent_index in opaque_indices:
        raise LayeredSpriteError("Transparent index cannot also be an opaque index")

    allowed = {transparent_index, *opaque_indices}
    actual = set(indexed_pixels)
    if actual - allowed:
        raise LayeredSpriteError("Indexed frame contains undeclared source indices")
    actual_opaque = actual - {transparent_index}
    if actual_opaque != set(opaque_indices):
        raise LayeredSpriteError("Indexed frame must use exactly the declared opaque indices")

    masks = [[0] * (C64_SPRITE_WIDTH * C64_SPRITE_HEIGHT) for _ in opaque_indices]
    layer_for_index = {source_index: layer for layer, source_index in enumerate(opaque_indices)}
    for y in range(frame_height):
        for x in range(frame_width):
            source_index = int(indexed_pixels[y * frame_width + x])
            if source_index != transparent_index:
                masks[layer_for_index[source_index]][y * C64_SPRITE_WIDTH + x] = 1
    return tuple(tuple(mask) for mask in masks)


def reconstruct_indexed_frame(
    blocks: Sequence[bytes],
    transparent_index: int,
    opaque_indices: Sequence[int],
    *,
    frame_width: int = FRAME_WIDTH,
    frame_height: int = FRAME_HEIGHT,
) -> tuple[int, ...]:
    """Reconstruct an 8/16-wide indexed frame and reject nonzero target padding."""
    if frame_width not in (NES_TILE_WIDTH, FRAME_WIDTH):
        raise LayeredSpriteError("frame_width must be 8 or 16")
    if frame_height not in (8, FRAME_HEIGHT):
        raise LayeredSpriteError("frame_height must be 8 or 16")
    if not 1 <= len(blocks) <= OPAQUE_LAYER_COUNT or len(blocks) != len(opaque_indices):
        raise LayeredSpriteError("Reconstruction requires one to three matching layer blocks and indices")
    decoded = [decode_hires_sprite(block) for block in blocks]
    reconstructed: list[int] = []
    for y in range(C64_SPRITE_HEIGHT):
        for x in range(C64_SPRITE_WIDTH):
            offset = y * C64_SPRITE_WIDTH + x
            occupied_layers = [layer for layer, pixels in enumerate(decoded) if pixels[offset]]
            if len(occupied_layers) > 1:
                raise LayeredSpriteError("Layer planes overlap in the target sprite")
            if x >= frame_width or y >= frame_height:
                if occupied_layers:
                    raise LayeredSpriteError("Target padding must be transparent")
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
        raise LayeredSpriteError("Sprite address is not 64-byte aligned")
    offset = address - vic_bank_start
    if offset < 0 or offset + C64_SPRITE_BLOCK_BYTES > 0x4000:
        raise LayeredSpriteError("Sprite block is outside VIC bank")
    return offset // C64_SPRITE_BLOCK_BYTES


class _DuplicateKeyError(ValueError):
    """Internal sentinel for recursive duplicate-key rejection."""


class _YamlAliasError(ValueError):
    """Internal sentinel for disabled YAML alias expansion."""

    def __init__(self, mark: Any):
        super().__init__("YAML aliases are disabled")
        self.mark = mark


def _location_message(prefix: str, mark: Any) -> str:
    if mark is None:
        return prefix
    line = getattr(mark, "line", None)
    column = getattr(mark, "column", None)
    if isinstance(line, int) and isinstance(column, int):
        return f"{prefix} at line {line + 1}, column {column + 1}"
    return prefix


def _parse_manifest_bytes(
    manifest_data: bytes,
    suffix: str,
    *,
    limits: LayeredSpriteLimits = _DEFAULT_LIMITS,
) -> Mapping[str, Any]:
    try:
        text = manifest_data.decode("utf-8")
    except UnicodeDecodeError:
        raise LayeredSpriteError("Manifest must be UTF-8 text") from None

    if suffix.lower() in (".yaml", ".yml"):
        try:
            import yaml
        except ImportError:
            raise LayeredSpriteError(
                "PyYAML is required for YAML manifests; install requirements-ai.txt"
            ) from None

        class StrictSafeLoader(yaml.SafeLoader):
            def compose_node(self, parent: Any, index: Any) -> Any:
                if self.check_event(yaml.AliasEvent):
                    raise _YamlAliasError(self.peek_event().start_mark)
                return super().compose_node(parent, index)

        def construct_unique_mapping(loader: Any, node: Any, deep: bool = False) -> dict[Any, Any]:
            mapping: dict[Any, Any] = {}
            for key_node, value_node in node.value:
                key = loader.construct_object(key_node, deep=deep)
                try:
                    duplicate = key in mapping
                except TypeError:
                    raise yaml.constructor.ConstructorError(
                        None, None, "unhashable mapping key", key_node.start_mark
                    ) from None
                if duplicate:
                    error = _DuplicateKeyError("Invalid YAML manifest: duplicate object key")
                    error.mark = key_node.start_mark  # type: ignore[attr-defined]
                    raise error
                mapping[key] = loader.construct_object(value_node, deep=deep)
            return mapping

        StrictSafeLoader.add_constructor(
            yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
            construct_unique_mapping,
        )
        loader = StrictSafeLoader(text)
        try:
            parsed = loader.get_single_data()
        except _DuplicateKeyError as exc:
            raise LayeredSpriteError(
                _location_message("Invalid YAML manifest: duplicate object key", getattr(exc, "mark", None))
            ) from None
        except _YamlAliasError as exc:
            raise LayeredSpriteError(
                _location_message("Invalid YAML manifest: aliases are not allowed", exc.mark)
            ) from None
        except yaml.YAMLError as exc:
            mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
            raise LayeredSpriteError(_location_message("Invalid YAML manifest", mark)) from None
        except (RecursionError, MemoryError):
            raise LayeredSpriteError("Invalid YAML manifest: resource limit exceeded") from None
        finally:
            loader.dispose()
    elif suffix.lower() == ".json":
        def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            result: dict[str, Any] = {}
            for key, value in pairs:
                if key in result:
                    raise _DuplicateKeyError("Invalid JSON manifest: duplicate object key")
                result[key] = value
            return result

        try:
            parsed = json.loads(text, object_pairs_hook=unique_object)
        except _DuplicateKeyError:
            raise LayeredSpriteError("Invalid JSON manifest: duplicate object key") from None
        except json.JSONDecodeError as exc:
            raise LayeredSpriteError(
                f"Invalid JSON manifest at line {exc.lineno}, column {exc.colno}"
            ) from None
        except (RecursionError, MemoryError):
            raise LayeredSpriteError("Invalid JSON manifest: resource limit exceeded") from None
    else:
        raise LayeredSpriteError("Manifest filename must end in .json, .yaml, or .yml")
    manifest = _mapping(parsed, "manifest")
    _validate_manifest_resource_shape(manifest, limits)
    return manifest


def load_pinned_manifest(
    path: Path,
    expected_sha256: str,
    *,
    limits: LayeredSpriteLimits = _DEFAULT_LIMITS,
) -> tuple[Mapping[str, Any], str]:
    """Read and hash-verify a JSON/YAML manifest before parsing it."""
    data = _read_bounded_file(path, limits.max_manifest_bytes, "manifest")
    manifest_hash = _verify_sha256(data, expected_sha256, "manifest SHA-256")
    return _parse_manifest_bytes(data, path.suffix, limits=limits), manifest_hash


def _validate_conversion_policy(
    conversion: Mapping[str, Any], *, manifest_schema: str
) -> tuple[int, tuple[int, int, int], int]:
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
    frame_height = conversion["frame_height"]
    permitted_heights = (FRAME_HEIGHT,) if manifest_schema == MANIFEST_SCHEMA else (8, FRAME_HEIGHT)
    if frame_height not in permitted_heights:
        raise LayeredSpriteError(f"conversion.frame_height must be one of {permitted_heights!r}")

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
    return transparent_index, tuple(opaque), frame_height


def _validate_palette(
    palette: Mapping[str, Any],
    opaque_indices: Sequence[int],
    limits: LayeredSpriteLimits,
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
    if len(variants) > limits.max_palette_variants:
        raise LayeredSpriteError("palette.variants exceeds the configured variant-count limit")
    converter = PaletteConverter()
    validated: dict[str, tuple[int, int, int]] = {}
    normalized_names: set[str] = set()
    for variant_index, variant_name in enumerate(sorted(variants)):
        field = f"palette.variants[{variant_index}]"
        _identifier(variant_name, f"{field} name")
        normalized_name = variant_name.casefold()
        if normalized_name in normalized_names:
            raise LayeredSpriteError("palette variant names collide case-insensitively")
        normalized_names.add(normalized_name)
        variant = _mapping(variants[variant_name], field)
        _exact_keys(variant, {"source_values", "target_values"}, field)
        source_values = _integer_list(
            variant["source_values"], len(opaque_indices),
            f"{field}.source_values",
        )
        target_values = _integer_list(
            variant["target_values"], len(opaque_indices),
            f"{field}.target_values",
        )
        if any(value < 0 or value > 0x3F for value in source_values):
            raise LayeredSpriteError(f"{field}.source_values must be NES indices 0-63")
        if any(value < 0 or value > 0x0F for value in target_values):
            raise LayeredSpriteError(f"{field}.target_values must be C64 indices 0-15")
        calculated = converter.convert_raw(
            source_values, PaletteFormat.NES_6BIT, PaletteFormat.C64_4BIT
        )
        if calculated != target_values:
            raise LayeredSpriteError(f"{field} does not match the declared ARDK conversion")
        if len(set(target_values)) != OPAQUE_LAYER_COUNT:
            raise LayeredSpriteError(
                f"{field} merges opaque layer colors; three distinct C64 indices are required"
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
        raise LayeredSpriteError("target.allocation_end is inconsistent with the exact block count")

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


def _validate_ca65_symbol_namespace(
    asset_name: str,
    frame_names: Sequence[str],
    palette_names: Sequence[str],
) -> None:
    """Reject collisions after the exact normalization used by ca65 emission."""
    symbols = [f"sprite_{asset_name}_data"]
    constant_prefix = f"SPRITE_{asset_name.upper()}"
    for frame_name in frame_names:
        symbols.extend(
            f"sprite_{asset_name}_{frame_name}_layer_{layer}"
            for layer in range(OPAQUE_LAYER_COUNT)
        )
        frame_prefix = f"{constant_prefix}_{frame_name.upper()}"
        symbols.extend(
            f"{frame_prefix}_LAYER_{layer}_POINTER"
            for layer in range(OPAQUE_LAYER_COUNT)
        )
    for variant_name in palette_names:
        variant_prefix = f"{constant_prefix}_{variant_name.upper()}"
        symbols.extend(
            f"{variant_prefix}_LAYER_{layer}_COLOR"
            for layer in range(OPAQUE_LAYER_COUNT)
        )

    normalized: set[str] = set()
    for symbol in symbols:
        folded = symbol.casefold()
        if folded in normalized:
            raise LayeredSpriteError("manifest names collide in the generated ca65 symbol namespace")
        normalized.add(folded)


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
    limits: LayeredSpriteLimits = _DEFAULT_LIMITS,
) -> LayeredSpriteBundle:
    """Convert data according to an already hash-verified strict manifest."""
    if len(source_data) > limits.max_source_bytes:
        raise LayeredSpriteError("source file exceeds the configured byte limit")
    _validate_manifest_resource_shape(manifest, limits)
    _exact_keys(
        manifest,
        {
            "schema", "asset", "source", "requirements", "conversion", "frames",
            "palette", "target",
        },
        "manifest",
    )
    manifest_schema = manifest["schema"]
    if manifest_schema not in (MANIFEST_SCHEMA, MANIFEST_SCHEMA_V3):
        raise LayeredSpriteError(
            f"manifest.schema must be {MANIFEST_SCHEMA!r} or {MANIFEST_SCHEMA_V3!r}"
        )
    asset_name = _identifier(manifest["asset"], "manifest.asset")
    normalized_manifest_hash = _normalize_sha256(manifest_sha256, "manifest SHA-256")

    source = _mapping(manifest["source"], "source")
    _exact_keys(source, {"format", "sha256"}, "source")
    if source["format"] != "nes-2bpp":
        raise LayeredSpriteError("source.format must be 'nes-2bpp'")
    source_hash = _verify_sha256(source_data, source["sha256"], "source SHA-256")
    decoded_tiles = decode_nes_2bpp_tiles(source_data, max_tile_count=limits.max_tile_count)

    requirements = _mapping(manifest["requirements"], "requirements")
    _exact_keys(requirements, {"exact_frame_count"}, "requirements")
    exact_frame_count = _positive_integer(
        requirements["exact_frame_count"], "requirements.exact_frame_count"
    )
    if exact_frame_count > limits.max_frames:
        raise LayeredSpriteError("requirements.exact_frame_count exceeds the configured frame limit")

    conversion = _mapping(manifest["conversion"], "conversion")
    transparent_index, opaque_indices, frame_height = _validate_conversion_policy(
        conversion, manifest_schema=manifest_schema
    )
    palette_variants = _validate_palette(
        _mapping(manifest["palette"], "palette"), opaque_indices, limits
    )

    frame_definitions = manifest["frames"]
    if not isinstance(frame_definitions, list):
        raise LayeredSpriteError("frames must be a list")
    if len(frame_definitions) != exact_frame_count:
        raise LayeredSpriteError("frames must match requirements.exact_frame_count exactly")
    if len(frame_definitions) > limits.max_frames:
        raise LayeredSpriteError("frames exceeds the configured frame-count limit")
    seen_names: set[str] = set()
    validated_frame_definitions: list[tuple[str, list[int], bool, str]] = []
    for frame_index, frame_value in enumerate(frame_definitions):
        frame = _mapping(frame_value, f"frames[{frame_index}]")
        _exact_keys(
            frame,
            {"name", "tiles", "flip_horizontal", "indexed_sha256"},
            f"frames[{frame_index}]",
        )
        name = _identifier(frame["name"], f"frames[{frame_index}].name")
        normalized_name = name.casefold()
        if normalized_name in seen_names:
            raise LayeredSpriteError("Frame names collide case-insensitively")
        seen_names.add(normalized_name)
        tile_indices = _integer_list(
            frame["tiles"], (frame_height // NES_TILE_HEIGHT) * 2, f"frames[{frame_index}].tiles"
        )
        if any(tile_index > limits.max_tile_index for tile_index in tile_indices):
            raise LayeredSpriteError("Frame tile index exceeds the configured index limit")
        flip_horizontal = frame["flip_horizontal"]
        if not isinstance(flip_horizontal, bool):
            raise LayeredSpriteError(f"frames[{frame_index}].flip_horizontal must be true or false")
        reference_hash = _normalize_sha256(
            frame["indexed_sha256"], f"frames[{frame_index}].indexed_sha256"
        )
        validated_frame_definitions.append((name, tile_indices, flip_horizontal, reference_hash))

    _validate_ca65_symbol_namespace(
        asset_name,
        [definition[0] for definition in validated_frame_definitions],
        list(palette_variants),
    )

    block_count = len(validated_frame_definitions) * OPAQUE_LAYER_COUNT
    output_bytes = block_count * C64_SPRITE_BLOCK_BYTES
    if output_bytes > limits.max_output_bytes:
        raise LayeredSpriteError("sprite binary exceeds the configured output-size limit")
    target = _validate_target(_mapping(manifest["target"], "target"), block_count)
    addresses = target["addresses"]
    pointers = target["pointers"]

    frames: list[LayeredFrame] = []
    verified_reference_hashes: list[str] = []
    for frame_index, (name, tile_indices, flip_horizontal, reference_hash) in enumerate(
        validated_frame_definitions
    ):
        indexed = assemble_nes_frame(
            decoded_tiles,
            tile_indices,
            frame_height=frame_height,
            flip_horizontal=flip_horizontal,
            max_tile_index=limits.max_tile_index,
        )
        assembled_hash = _verify_sha256(
            bytes(indexed), reference_hash, f"frames[{frame_index}].indexed_sha256"
        )
        verified_reference_hashes.append(assembled_hash)
        masks = split_indexed_frame(
            indexed, transparent_index, opaque_indices, frame_height=frame_height
        )
        blocks = tuple(encode_hires_sprite(mask) for mask in masks)
        reconstructed = reconstruct_indexed_frame(
            blocks, transparent_index, opaque_indices, frame_height=frame_height
        )
        reconstruction_hash = _verify_sha256(
            bytes(reconstructed), reference_hash,
            f"frames[{frame_index}] reconstructed indexed SHA-256",
        )
        if reconstructed != indexed or reconstruction_hash != assembled_hash:
            raise LayeredSpriteError("Frame failed exact indexed reconstruction verification")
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
        "manifest_schema": manifest_schema,
        "manifest_sha256": normalized_manifest_hash,
        "source_format": "nes-2bpp",
        "source_sha256": source_hash,
        "exact_frame_count": exact_frame_count,
        "independent_reference": "per-frame-indexed-sha256",
    }
    provenance_hash = sha256_bytes(_canonical_json_bytes(provenance))
    metadata = {
        "schema": "ardk.c64-layered-hires-metadata.v2",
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
            "frame_height": frame_height,
            "transparent_index": transparent_index,
            "opaque_indices": list(opaque_indices),
        },
        "verification": {
            "exact_frame_count": exact_frame_count,
            "independent_indexed_references_required": True,
            "independent_indexed_references_verified": len(verified_reference_hashes),
            "verified_before_plane_split": True,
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
                "reference_indexed_sha256": verified_reference_hashes[frame_index],
                "assembled_indexed_sha256": sha256_bytes(bytes(frame.indexed_pixels)),
                "reconstructed_indexed_sha256": sha256_bytes(bytes(reconstruct_indexed_frame(
                    frame.blocks, transparent_index, opaque_indices, frame_height=frame_height
                ))),
                "independent_reference_verified": True,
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
            for frame_index, frame in enumerate(frames)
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
        "independent_indexed_references_verified": len(verified_reference_hashes),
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
    *,
    limits: LayeredSpriteLimits = _DEFAULT_LIMITS,
) -> LayeredSpriteBundle:
    """Hash-verify and convert source and manifest files without logging raw bytes."""
    manifest, manifest_hash = load_pinned_manifest(
        manifest_path, expected_manifest_sha256, limits=limits
    )
    source_data = _read_bounded_file(source_path, limits.max_source_bytes, "source")
    return convert_nes_to_c64_layered(
        source_data, manifest, manifest_sha256=manifest_hash, limits=limits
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
    "MANIFEST_SCHEMA_V3",
    "GENERATOR_VERSION",
    "NES_TILE_BYTES",
    "NES_TILE_WIDTH",
    "NES_TILE_HEIGHT",
    "FRAME_WIDTH",
    "FRAME_HEIGHT",
    "OPAQUE_LAYER_COUNT",
    "C64_LAYERED_SPRITE_RESERVATION_START",
    "C64_LAYERED_SPRITE_RESERVATION_END",
    "DEFAULT_MAX_MANIFEST_BYTES",
    "DEFAULT_MAX_SOURCE_BYTES",
    "DEFAULT_MAX_TILE_COUNT",
    "DEFAULT_MAX_TILE_INDEX",
    "DEFAULT_MAX_MANIFEST_DEPTH",
    "DEFAULT_MAX_COLLECTION_ITEMS",
    "DEFAULT_MAX_STRING_CHARS",
    "DEFAULT_MAX_MANIFEST_NODES",
    "DEFAULT_MAX_FRAMES",
    "DEFAULT_MAX_PALETTE_VARIANTS",
    "DEFAULT_MAX_OUTPUT_BYTES",
    "LayeredSpriteError",
    "LayeredSpriteLimits",
    "LayeredFrame",
    "LayeredSpriteBundle",
    "sha256_bytes",
    "decode_nes_2bpp_tile",
    "decode_nes_2bpp_tiles",
    "assemble_16x16_frame",
    "assemble_nes_frame",
    "assemble_nes_8x16_oam_records",
    "split_indexed_frame",
    "reconstruct_indexed_frame",
    "c64_sprite_pointer",
    "load_pinned_manifest",
    "convert_nes_to_c64_layered",
    "convert_pinned_files",
    "write_bundle",
]
