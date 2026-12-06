"""Deterministic SNES planar graphics to Genesis scene conversion.

Callers extract and hash source blobs, then describe exact tile, palette, map,
and sprite composition in a strict manifest. Conversion is pure until
``write_scene_bundle`` is called. The preview is rendered back from the emitted
Genesis payloads, exercising the same byte contracts as target code.

Reference provenance is recorded in ``THIRD_PARTY_LICENSES.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import hashlib
import hmac
import json
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from .color_grid import channel_levels

MANIFEST_SCHEMA = "ardk.snes-genesis-scene.v1"
GENESIS_SCENE_DEPLOYMENT_SCHEMA = "ardk.genesis-scene-deployment.v1"
GENERATOR_VERSION = "1.0.0"
SNES_TILE_WIDTH = 8
SNES_TILE_HEIGHT = 8
GENESIS_TILE_BYTES = 32
GENESIS_CRAM_COLORS = 64
GENESIS_CRAM_BYTES = GENESIS_CRAM_COLORS * 2
GENESIS_MAX_TILES = 2048
GENESIS_MAX_SPRITES = 80
SOURCE_FORMATS = {
    "snes-planar-2bpp": 2,
    "snes-planar-3bpp": 3,
    "snes-planar-4bpp": 4,
}
SNES_INDEX_POLICIES = {
    "identity",
    "nonzero-high-bit",
}
PALETTE_SOURCE_FORMAT = "snes-cgram-le"
PALETTE_QUANTIZATION_POLICIES = {"nearest-5to3", "truncate-msb"}

DEFAULT_MAX_MANIFEST_BYTES = 256 * 1024
DEFAULT_MAX_SOURCE_BYTES = 4 * 1024 * 1024
DEFAULT_MAX_TOTAL_SOURCE_BYTES = 16 * 1024 * 1024
DEFAULT_MAX_TILES = GENESIS_MAX_TILES
DEFAULT_MAX_MAP_ENTRIES = 4096
DEFAULT_MAX_SPRITES = GENESIS_MAX_SPRITES
DEFAULT_MAX_PREVIEW_PIXELS = 320 * 240
DEFAULT_MAX_MANIFEST_DEPTH = 32
DEFAULT_MAX_COLLECTION_ITEMS = 8192
DEFAULT_MAX_STRING_CHARS = 4096
DEFAULT_MAX_MANIFEST_NODES = 32768
DEFAULT_MAX_OUTPUT_BYTES = 2 * 1024 * 1024

_SAFE_MAXIMA = {
    "max_manifest_bytes": 1024 * 1024,
    "max_source_bytes": 16 * 1024 * 1024,
    "max_total_source_bytes": 64 * 1024 * 1024,
    "max_tiles": GENESIS_MAX_TILES,
    "max_map_entries": 4096,
    "max_sprites": GENESIS_MAX_SPRITES,
    "max_preview_pixels": 320 * 240,
    "max_manifest_depth": 64,
    "max_collection_items": 32768,
    "max_string_chars": 32768,
    "max_manifest_nodes": 131072,
    "max_output_bytes": 8 * 1024 * 1024,
}
_SHA256_RE = re.compile(r"[0-9a-fA-F]{64}\Z")
_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}\Z")


class SnesGenesisSceneError(ValueError):
    """Raised when a scene cannot be converted exactly and safely."""


@dataclass(frozen=True)
class SnesGenesisSceneLimits:
    """Configurable conversion limits constrained by fixed safe maxima."""

    max_manifest_bytes: int = DEFAULT_MAX_MANIFEST_BYTES
    max_source_bytes: int = DEFAULT_MAX_SOURCE_BYTES
    max_total_source_bytes: int = DEFAULT_MAX_TOTAL_SOURCE_BYTES
    max_tiles: int = DEFAULT_MAX_TILES
    max_map_entries: int = DEFAULT_MAX_MAP_ENTRIES
    max_sprites: int = DEFAULT_MAX_SPRITES
    max_preview_pixels: int = DEFAULT_MAX_PREVIEW_PIXELS
    max_manifest_depth: int = DEFAULT_MAX_MANIFEST_DEPTH
    max_collection_items: int = DEFAULT_MAX_COLLECTION_ITEMS
    max_string_chars: int = DEFAULT_MAX_STRING_CHARS
    max_manifest_nodes: int = DEFAULT_MAX_MANIFEST_NODES
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES

    def __post_init__(self) -> None:
        for field, safe_maximum in _SAFE_MAXIMA.items():
            value = getattr(self, field)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise SnesGenesisSceneError(
                    f"resource limit {field} must be a positive integer"
                )
            if value > safe_maximum:
                raise SnesGenesisSceneError(
                    f"resource limit {field} exceeds its safe maximum"
                )


_DEFAULT_LIMITS = SnesGenesisSceneLimits()


@dataclass(frozen=True)
class SnesGenesisSceneBundle:
    """All deterministic artifacts produced by one verified conversion."""

    asset_name: str
    tiles_data: bytes
    cram_data: bytes
    map_data: bytes
    sat_data: bytes
    preview_png: bytes
    metadata_json: str
    report: Mapping[str, Any]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_json_bytes(value: Any) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _normalize_sha256(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
        raise SnesGenesisSceneError(
            f"{field} must be exactly 64 hexadecimal characters"
        )
    return value.lower()


def _verify_sha256(data: bytes, expected: Any, field: str) -> str:
    expected_hash = _normalize_sha256(expected, field)
    actual_hash = sha256_bytes(data)
    if not hmac.compare_digest(actual_hash, expected_hash):
        raise SnesGenesisSceneError(f"{field} mismatch")
    return actual_hash


def _mapping(value: Any, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise SnesGenesisSceneError(f"{field} must be an object")
    return value


def _list(value: Any, field: str) -> list[Any]:
    if not isinstance(value, list):
        raise SnesGenesisSceneError(f"{field} must be an array")
    return value


def _exact_keys(value: Mapping[str, Any], expected: set[str], field: str) -> None:
    actual = set(value)
    missing = sorted(expected - actual)
    unexpected = sorted(actual - expected)
    if missing:
        raise SnesGenesisSceneError(
            f"{field} is missing required field(s): {', '.join(missing)}"
        )
    if unexpected:
        raise SnesGenesisSceneError(
            f"{field} contains unsupported field(s): {', '.join(unexpected)}"
        )


def _integer(value: Any, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SnesGenesisSceneError(f"{field} must be an integer")
    if not minimum <= value <= maximum:
        raise SnesGenesisSceneError(
            f"{field} must be between {minimum} and {maximum}"
        )
    return value


def _boolean(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise SnesGenesisSceneError(f"{field} must be a boolean")
    return value


def _identifier(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER_RE.fullmatch(value):
        raise SnesGenesisSceneError(
            f"{field} must match {_IDENTIFIER_RE.pattern!r}"
        )
    return value


def _read_bounded_file(path: Path, maximum_bytes: int, kind: str) -> bytes:
    try:
        with path.open("rb") as handle:
            data = handle.read(maximum_bytes + 1)
    except OSError:
        raise SnesGenesisSceneError(f"Unable to read {kind} file") from None
    if len(data) > maximum_bytes:
        raise SnesGenesisSceneError(f"{kind} file exceeds the configured byte limit")
    return data


def _validate_manifest_resource_shape(
    value: Any, limits: SnesGenesisSceneLimits
) -> None:
    nodes = 0
    active: set[int] = set()

    def visit(item: Any, depth: int) -> None:
        nonlocal nodes
        nodes += 1
        if nodes > limits.max_manifest_nodes:
            raise SnesGenesisSceneError("manifest exceeds the configured node limit")
        if depth > limits.max_manifest_depth:
            raise SnesGenesisSceneError("manifest exceeds the configured depth limit")
        if isinstance(item, str):
            if len(item) > limits.max_string_chars:
                raise SnesGenesisSceneError("manifest string exceeds the configured limit")
            return
        if isinstance(item, Mapping):
            if len(item) > limits.max_collection_items:
                raise SnesGenesisSceneError("manifest object exceeds the configured item limit")
            identity = id(item)
            if identity in active:
                raise SnesGenesisSceneError("manifest contains a recursive structure")
            active.add(identity)
            for key, child in item.items():
                if not isinstance(key, str):
                    raise SnesGenesisSceneError("manifest object keys must be strings")
                visit(key, depth + 1)
                visit(child, depth + 1)
            active.remove(identity)
        elif isinstance(item, (list, tuple)):
            if len(item) > limits.max_collection_items:
                raise SnesGenesisSceneError("manifest array exceeds the configured item limit")
            identity = id(item)
            if identity in active:
                raise SnesGenesisSceneError("manifest contains a recursive structure")
            active.add(identity)
            for child in item:
                visit(child, depth + 1)
            active.remove(identity)
        elif item is not None and not isinstance(item, (bool, int, float)):
            raise SnesGenesisSceneError("manifest contains an unsupported value type")

    visit(value, 0)


class _DuplicateKeyError(ValueError):
    pass


class _YamlAliasError(ValueError):
    def __init__(self, mark: Any):
        super().__init__("YAML aliases are disabled")
        self.mark = mark


def _location_message(prefix: str, mark: Any) -> str:
    line = getattr(mark, "line", None)
    column = getattr(mark, "column", None)
    if isinstance(line, int) and isinstance(column, int):
        return f"{prefix} at line {line + 1}, column {column + 1}"
    return prefix


def _parse_manifest_bytes(
    manifest_data: bytes,
    suffix: str,
    *,
    limits: SnesGenesisSceneLimits = _DEFAULT_LIMITS,
) -> Mapping[str, Any]:
    try:
        text = manifest_data.decode("utf-8")
    except UnicodeDecodeError:
        raise SnesGenesisSceneError("Manifest must be UTF-8 text") from None

    if suffix.lower() in (".yaml", ".yml"):
        try:
            import yaml
        except ImportError:
            raise SnesGenesisSceneError(
                "PyYAML is required for YAML manifests; install requirements-ai.txt"
            ) from None

        class StrictSafeLoader(yaml.SafeLoader):
            def compose_node(self, parent: Any, index: Any) -> Any:
                if self.check_event(yaml.AliasEvent):
                    raise _YamlAliasError(self.peek_event().start_mark)
                return super().compose_node(parent, index)

        def construct_unique_mapping(
            loader: Any, node: Any, deep: bool = False
        ) -> dict[Any, Any]:
            result: dict[Any, Any] = {}
            for key_node, value_node in node.value:
                key = loader.construct_object(key_node, deep=deep)
                try:
                    duplicate = key in result
                except TypeError:
                    raise yaml.constructor.ConstructorError(
                        None, None, "unhashable mapping key", key_node.start_mark
                    ) from None
                if duplicate:
                    error = _DuplicateKeyError("duplicate object key")
                    error.mark = key_node.start_mark  # type: ignore[attr-defined]
                    raise error
                result[key] = loader.construct_object(value_node, deep=deep)
            return result

        StrictSafeLoader.add_constructor(
            yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
            construct_unique_mapping,
        )
        loader = StrictSafeLoader(text)
        try:
            parsed = loader.get_single_data()
        except _DuplicateKeyError as exc:
            raise SnesGenesisSceneError(
                _location_message(
                    "Invalid YAML manifest: duplicate object key",
                    getattr(exc, "mark", None),
                )
            ) from None
        except _YamlAliasError as exc:
            raise SnesGenesisSceneError(
                _location_message(
                    "Invalid YAML manifest: aliases are not allowed", exc.mark
                )
            ) from None
        except yaml.YAMLError as exc:
            mark = getattr(exc, "problem_mark", None) or getattr(
                exc, "context_mark", None
            )
            raise SnesGenesisSceneError(
                _location_message("Invalid YAML manifest", mark)
            ) from None
        except ValueError:
            raise SnesGenesisSceneError(
                "Invalid YAML manifest: numeric value exceeds parser limits"
            ) from None
        except (RecursionError, MemoryError):
            raise SnesGenesisSceneError(
                "Invalid YAML manifest: resource limit exceeded"
            ) from None
        finally:
            loader.dispose()
    elif suffix.lower() == ".json":
        def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            result: dict[str, Any] = {}
            for key, value in pairs:
                if key in result:
                    raise _DuplicateKeyError("duplicate object key")
                result[key] = value
            return result

        try:
            parsed = json.loads(text, object_pairs_hook=unique_object)
        except _DuplicateKeyError:
            raise SnesGenesisSceneError(
                "Invalid JSON manifest: duplicate object key"
            ) from None
        except json.JSONDecodeError as exc:
            raise SnesGenesisSceneError(
                f"Invalid JSON manifest at line {exc.lineno}, column {exc.colno}"
            ) from None
        except ValueError:
            raise SnesGenesisSceneError(
                "Invalid JSON manifest: numeric value exceeds parser limits"
            ) from None
        except (RecursionError, MemoryError):
            raise SnesGenesisSceneError(
                "Invalid JSON manifest: resource limit exceeded"
            ) from None
    else:
        raise SnesGenesisSceneError(
            "Manifest filename must end in .json, .yaml, or .yml"
        )
    manifest = _mapping(parsed, "manifest")
    _validate_manifest_resource_shape(manifest, limits)
    return manifest


def load_pinned_scene_manifest(
    path: Path,
    expected_sha256: str,
    *,
    limits: SnesGenesisSceneLimits = _DEFAULT_LIMITS,
) -> tuple[Mapping[str, Any], str]:
    """Read and hash-verify a strict JSON/YAML scene manifest."""

    data = _read_bounded_file(path, limits.max_manifest_bytes, "manifest")
    actual_hash = _verify_sha256(data, expected_sha256, "manifest SHA-256")
    return _parse_manifest_bytes(data, path.suffix, limits=limits), actual_hash


def decode_snes_planar_tile(data: bytes, bits_per_pixel: int) -> tuple[int, ...]:
    """Decode one SNES 2/3/4bpp 8x8 tile, with bit 7 at the left edge."""

    if bits_per_pixel not in (2, 3, 4):
        raise SnesGenesisSceneError("SNES tile depth must be 2, 3, or 4 bpp")
    expected = bits_per_pixel * 8
    if len(data) != expected:
        raise SnesGenesisSceneError(
            f"SNES {bits_per_pixel}bpp tile must contain exactly {expected} bytes"
        )
    pixels: list[int] = []
    for y in range(SNES_TILE_HEIGHT):
        for x in range(SNES_TILE_WIDTH):
            value = 0
            for plane in range(bits_per_pixel):
                if plane < 2:
                    offset = y * 2 + plane
                elif bits_per_pixel == 3:
                    offset = 16 + y
                else:
                    offset = 16 + y * 2 + (plane - 2)
                value |= ((data[offset] >> (7 - x)) & 1) << plane
            pixels.append(value)
    return tuple(pixels)


def decode_snes_planar_tiles(
    data: bytes, bits_per_pixel: int
) -> tuple[tuple[int, ...], ...]:
    """Decode a non-empty, whole-tile SNES planar blob."""

    if bits_per_pixel not in (2, 3, 4):
        raise SnesGenesisSceneError("SNES tile depth must be 2, 3, or 4 bpp")
    tile_bytes = bits_per_pixel * 8
    if not data:
        raise SnesGenesisSceneError("SNES planar source must not be empty")
    if len(data) % tile_bytes:
        raise SnesGenesisSceneError(
            f"SNES {bits_per_pixel}bpp source must be a multiple of {tile_bytes} bytes"
        )
    return tuple(
        decode_snes_planar_tile(data[offset:offset + tile_bytes], bits_per_pixel)
        for offset in range(0, len(data), tile_bytes)
    )


def pack_genesis_tile(indexed_pixels: Sequence[int]) -> bytes:
    """Pack 64 indices as Genesis 4bpp, left pixel in the high nibble."""

    if len(indexed_pixels) != 64:
        raise SnesGenesisSceneError("Genesis tile requires exactly 64 pixels")
    output = bytearray(GENESIS_TILE_BYTES)
    for pair in range(GENESIS_TILE_BYTES):
        left = indexed_pixels[pair * 2]
        right = indexed_pixels[pair * 2 + 1]
        for value in (left, right):
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not 0 <= value <= 15
            ):
                raise SnesGenesisSceneError(
                    "Genesis tile indices must be integers between 0 and 15"
                )
        output[pair] = (left << 4) | right
    return bytes(output)


def composite_genesis_4bpp(background: bytes, foreground: bytes) -> bytes:
    """Overlay equal-sized packed tile buffers. Foreground index zero reveals the background."""
    if not background or len(background) != len(foreground) or len(background) % GENESIS_TILE_BYTES:
        raise SnesGenesisSceneError("Genesis composition requires equal buffers of whole 4bpp tiles")
    return bytes(
        ((ink & 0xF0) or (under & 0xF0)) | ((ink & 0x0F) or (under & 0x0F))
        for under, ink in zip(background, foreground)
    )


def decode_genesis_tile(data: bytes) -> tuple[int, ...]:
    """Decode one high-nibble-left Genesis 4bpp tile."""

    if len(data) != GENESIS_TILE_BYTES:
        raise SnesGenesisSceneError("Genesis tile must contain exactly 32 bytes")
    pixels: list[int] = []
    for value in data:
        pixels.extend(((value >> 4) & 0x0F, value & 0x0F))
    return tuple(pixels)


def snes_bgr555_to_genesis_word(
    snes_word: int, *, quantization: str = "nearest-5to3"
) -> int:
    """Convert ``0BBBBBGGGGGRRRRR`` to ``0000BBB0GGG0RRR0``."""

    if isinstance(snes_word, bool) or not isinstance(snes_word, int):
        raise SnesGenesisSceneError("SNES color must be an integer")
    if not 0 <= snes_word <= 0x7FFF:
        raise SnesGenesisSceneError("SNES color must be a 15-bit BGR555 word")
    if quantization not in PALETTE_QUANTIZATION_POLICIES:
        raise SnesGenesisSceneError("Unsupported palette quantization policy")
    red5 = snes_word & 0x1F
    green5 = (snes_word >> 5) & 0x1F
    blue5 = (snes_word >> 10) & 0x1F

    def reduce(channel: int) -> int:
        if quantization == "truncate-msb":
            return channel >> 2
        return (channel * 7 + 15) // 31

    red3, green3, blue3 = map(reduce, (red5, green5, blue5))
    return (blue3 << 9) | (green3 << 5) | (red3 << 1)


def decode_genesis_cram_word(word: int) -> tuple[int, int, int]:
    """Expand one Genesis CRAM word to deterministic 8-bit preview RGB.

    Each 3-bit channel is re-expanded to 0-255 via
    :func:`pipeline.color_grid.channel_levels` (``round(index * 255 / 7)``).
    Floor division here would silently legalise a value one unit low on
    the bottom half of every step (e.g. index 6 as 218 instead of the
    true 219) -- the exact bug this function used to have.
    """

    if isinstance(word, bool) or not isinstance(word, int) or not 0 <= word <= 0x0EEE:
        raise SnesGenesisSceneError("Genesis CRAM word is out of range")
    if word & 0xF111:
        raise SnesGenesisSceneError("Genesis CRAM word contains unsupported bits")
    red3 = (word >> 1) & 7
    green3 = (word >> 5) & 7
    blue3 = (word >> 9) & 7
    levels = channel_levels(3)
    return tuple(levels[value] for value in (red3, green3, blue3))


def genesis_name_word(
    tile_index: int,
    *,
    palette: int = 0,
    priority: bool = False,
    h_flip: bool = False,
    v_flip: bool = False,
) -> int:
    """Pack one Genesis plane/SAT name word after strict range validation."""

    tile_index = _integer(tile_index, "tile_index", 0, 0x7FF)
    palette = _integer(palette, "palette", 0, 3)
    priority = _boolean(priority, "priority")
    h_flip = _boolean(h_flip, "h_flip")
    v_flip = _boolean(v_flip, "v_flip")
    return (
        (int(priority) << 15)
        | (palette << 13)
        | (int(v_flip) << 12)
        | (int(h_flip) << 11)
        | tile_index
    )


def pack_genesis_sat_entry(
    *,
    x: int,
    y: int,
    width_tiles: int,
    height_tiles: int,
    tile_index: int,
    palette: int,
    priority: bool,
    h_flip: bool,
    v_flip: bool,
    link: int,
) -> bytes:
    """Pack one 8-byte SAT entry from screen coordinates."""

    x = _integer(x, "sprite x", -128, 383)
    y = _integer(y, "sprite y", -128, 895)
    width_tiles = _integer(width_tiles, "sprite width_tiles", 1, 4)
    height_tiles = _integer(height_tiles, "sprite height_tiles", 1, 4)
    link = _integer(link, "sprite link", 0, 0x7F)
    name = genesis_name_word(
        tile_index,
        palette=palette,
        priority=priority,
        h_flip=h_flip,
        v_flip=v_flip,
    )
    size_link = ((width_tiles - 1) << 10) | ((height_tiles - 1) << 8) | link
    return (
        (y + 128).to_bytes(2, "big")
        + size_link.to_bytes(2, "big")
        + name.to_bytes(2, "big")
        + (x + 128).to_bytes(2, "big")
    )


def _validate_conversion_policy(value: Mapping[str, Any]) -> tuple[str, str]:
    _exact_keys(
        value,
        {
            "tile_width", "tile_height", "bit_order", "genesis_nibble_order",
            "palette_quantization", "snes_index_policy", "resize", "dither",
            "deduplicate",
        },
        "conversion",
    )
    fixed = {
        "tile_width": 8,
        "tile_height": 8,
        "bit_order": "msb-left",
        "genesis_nibble_order": "high-left",
        "resize": False,
        "dither": False,
        "deduplicate": False,
    }
    for key, expected in fixed.items():
        if value[key] != expected:
            raise SnesGenesisSceneError(f"conversion.{key} must be {expected!r}")
    quantization = value["palette_quantization"]
    if quantization not in PALETTE_QUANTIZATION_POLICIES:
        raise SnesGenesisSceneError(
            "conversion.palette_quantization must be 'nearest-5to3' or 'truncate-msb'"
        )
    index_policy = value["snes_index_policy"]
    if index_policy not in SNES_INDEX_POLICIES:
        raise SnesGenesisSceneError(
            "conversion.snes_index_policy must be 'identity' or 'nonzero-high-bit'"
        )
    return quantization, index_policy


def _apply_snes_index_policy(
    pixels: Sequence[int], *, bits_per_pixel: int, policy: str
) -> tuple[int, ...]:
    """Apply an explicit source-index policy before Genesis 4bpp packing.

    ``nonzero-high-bit`` is the common SNES 3bpp-to-4bpp high-bank convention:
    source zero remains transparent while source values 1..7 become 9..15.
    It is needed by source engines which use the target palette's upper eight
    entries without modifying the planar source itself.
    """

    if policy == "identity":
        return tuple(pixels)
    if policy != "nonzero-high-bit":
        raise SnesGenesisSceneError("Unsupported SNES index policy")
    if bits_per_pixel > 3:
        raise SnesGenesisSceneError(
            "conversion.snes_index_policy 'nonzero-high-bit' requires 2bpp or 3bpp tiles"
        )
    return tuple(value | 8 if value else 0 for value in pixels)


def apply_snes_index_remap(
    pixels: Sequence[int], remap: Sequence[int]
) -> tuple[int, ...]:
    """Rewrite 4bpp source indices into a baked target-palette index space.

    A Genesis CRAM line holds sixteen entries, and a tilemap or sprite entry
    selects one of four lines with two bits. When a scene references more SNES
    palette lines than the machine has lines -- which is the normal case, not an
    edge case -- several source lines must share one target line, and each is
    given its own positions within it.

    Those two palette bits choose *which* line; they cannot renumber indices
    *inside* one. So sharing only works if the tile pixels are rewritten into
    the shared space at build time. That is what this does: ``remap[i]`` is the
    position source index ``i`` takes.

    Index 0 must stay 0. It is the transparent entry on both machines, and
    moving it turns transparent pixels opaque.
    """

    table = tuple(remap)
    if len(table) != 16:
        raise SnesGenesisSceneError("An index remap needs sixteen entries")
    if table[0] != 0:
        raise SnesGenesisSceneError(
            "An index remap must keep source index 0 transparent"
        )
    if any(not 0 <= value < 16 for value in table):
        raise SnesGenesisSceneError("Index remap entries must be 4bpp indices")
    if any(not 0 <= value < 16 for value in pixels):
        raise SnesGenesisSceneError("An index remap requires 4bpp source pixels")
    return tuple(table[value] for value in pixels)


def _target_palette_color_offset(source_offset: int, policy: str) -> int | None:
    """Return the target CRAM entry for one source-palette color.

    The high-bank policy is an index-space transformation, not merely a tile
    packing tweak.  A 2bpp/3bpp source's visible colors 1..7 become pixels
    9..15, so their corresponding colors must move with them.  Source entries
    8..15 are deliberately not copied for this policy: a <=3bpp tile cannot
    address them, and leaving target entries 1..8 clear makes the output's
    high-bank ownership unambiguous.
    """
    if policy == "identity":
        return source_offset
    if policy == "nonzero-high-bit":
        if source_offset == 0:
            return 0
        if source_offset < 8:
            return source_offset + 8
        return None
    raise SnesGenesisSceneError("Unsupported SNES index policy")


def _decode_tiles_payload(data: bytes) -> tuple[tuple[int, ...], ...]:
    if len(data) % GENESIS_TILE_BYTES:
        raise SnesGenesisSceneError("generated tile payload is not tile-aligned")
    return tuple(
        decode_genesis_tile(data[offset:offset + GENESIS_TILE_BYTES])
        for offset in range(0, len(data), GENESIS_TILE_BYTES)
    )


def _decode_cram_payload(data: bytes) -> tuple[tuple[int, int, int], ...]:
    if len(data) != GENESIS_CRAM_BYTES:
        raise SnesGenesisSceneError("generated CRAM payload must contain 128 bytes")
    return tuple(
        decode_genesis_cram_word(int.from_bytes(data[offset:offset + 2], "big"))
        for offset in range(0, len(data), 2)
    )


def _render_target_rgb(
    *,
    tiles_data: bytes,
    cram_data: bytes,
    map_data: bytes,
    sat_data: bytes,
    map_width: int,
    map_height: int,
    vram_tile_base: int,
    preview_width: int,
    preview_height: int,
    backdrop_cram_index: int,
) -> bytes:
    """Render a scene solely by decoding the emitted Genesis payloads."""

    tiles = _decode_tiles_payload(tiles_data)
    palette = _decode_cram_payload(cram_data)
    if len(map_data) != map_width * map_height * 2:
        raise SnesGenesisSceneError("generated map payload has an invalid length")
    if len(sat_data) % 8:
        raise SnesGenesisSceneError("generated SAT payload has an invalid length")
    backdrop = palette[backdrop_cram_index]
    rgb = bytearray(backdrop * (preview_width * preview_height))
    plane_priority = bytearray(preview_width * preview_height)

    def write_pixel(x: int, y: int, color: tuple[int, int, int]) -> None:
        if 0 <= x < preview_width and 0 <= y < preview_height:
            offset = (y * preview_width + x) * 3
            rgb[offset:offset + 3] = bytes(color)

    for cell in range(map_width * map_height):
        word = int.from_bytes(map_data[cell * 2:cell * 2 + 2], "big")
        tile_local = (word & 0x7FF) - vram_tile_base
        if not 0 <= tile_local < len(tiles):
            raise SnesGenesisSceneError("map references a tile outside the generated payload")
        palette_slot = (word >> 13) & 3
        priority = bool(word & 0x8000)
        h_flip = bool(word & 0x0800)
        v_flip = bool(word & 0x1000)
        tile = tiles[tile_local]
        cell_x, cell_y = (cell % map_width) * 8, (cell // map_width) * 8
        for dy in range(8):
            source_y = 7 - dy if v_flip else dy
            for dx in range(8):
                source_x = 7 - dx if h_flip else dx
                color_index = tile[source_y * 8 + source_x]
                x, y = cell_x + dx, cell_y + dy
                # VDP color code zero is see-through for every scroll palette.
                if color_index == 0:
                    continue
                write_pixel(x, y, palette[palette_slot * 16 + color_index])
                if priority and 0 <= x < preview_width and 0 <= y < preview_height:
                    plane_priority[y * preview_width + x] = 1

    entries = [sat_data[offset:offset + 8] for offset in range(0, len(sat_data), 8)]
    # Lower SAT indices win sprite overlap, so draw the table in reverse.
    for entry in reversed(entries):
        y = (int.from_bytes(entry[0:2], "big") & 0x3FF) - 128
        size_link = int.from_bytes(entry[2:4], "big")
        width_tiles = ((size_link >> 10) & 3) + 1
        height_tiles = ((size_link >> 8) & 3) + 1
        name = int.from_bytes(entry[4:6], "big")
        x = (int.from_bytes(entry[6:8], "big") & 0x1FF) - 128
        tile_local_base = (name & 0x7FF) - vram_tile_base
        palette_slot = (name >> 13) & 3
        priority = bool(name & 0x8000)
        h_flip = bool(name & 0x0800)
        v_flip = bool(name & 0x1000)
        sprite_width, sprite_height = width_tiles * 8, height_tiles * 8
        for dy in range(sprite_height):
            source_y = sprite_height - 1 - dy if v_flip else dy
            tile_y, pixel_y = divmod(source_y, 8)
            for dx in range(sprite_width):
                source_x = sprite_width - 1 - dx if h_flip else dx
                tile_x, pixel_x = divmod(source_x, 8)
                tile_local = tile_local_base + tile_x * height_tiles + tile_y
                if not 0 <= tile_local < len(tiles):
                    raise SnesGenesisSceneError(
                        "SAT references a tile outside the generated payload"
                    )
                color_index = tiles[tile_local][pixel_y * 8 + pixel_x]
                if color_index == 0:
                    continue
                target_x, target_y = x + dx, y + dy
                if (
                    0 <= target_x < preview_width
                    and 0 <= target_y < preview_height
                    and (priority or not plane_priority[target_y * preview_width + target_x])
                ):
                    write_pixel(
                        target_x,
                        target_y,
                        palette[palette_slot * 16 + color_index],
                    )
    return bytes(rgb)


def _png_from_rgb(rgb: bytes, width: int, height: int) -> bytes:
    try:
        from PIL import Image
    except ImportError:
        raise SnesGenesisSceneError(
            "Pillow is required for target preview generation; install requirements-ai.txt"
        ) from None
    image = Image.frombytes("RGB", (width, height), rgb)
    output = BytesIO()
    image.save(output, format="PNG", optimize=False, compress_level=9)
    return output.getvalue()


def convert_snes_to_genesis_scene(
    sources: Mapping[str, bytes],
    manifest: Mapping[str, Any],
    *,
    manifest_sha256: str,
    limits: SnesGenesisSceneLimits = _DEFAULT_LIMITS,
) -> SnesGenesisSceneBundle:
    """Convert verified source blobs according to a strict, address-blind manifest."""

    manifest_hash = _normalize_sha256(manifest_sha256, "manifest SHA-256")
    _validate_manifest_resource_shape(manifest, limits)
    manifest = _mapping(manifest, "manifest")
    _exact_keys(
        manifest,
        {
            "schema", "asset", "sources", "requirements", "conversion",
            "tiles", "palettes", "map", "sprites", "target",
        },
        "manifest",
    )
    if manifest["schema"] != MANIFEST_SCHEMA:
        raise SnesGenesisSceneError(f"schema must be {MANIFEST_SCHEMA!r}")
    asset_name = _identifier(manifest["asset"], "asset")

    source_specs = _mapping(manifest["sources"], "sources")
    if not source_specs:
        raise SnesGenesisSceneError("sources must not be empty")
    if set(sources) != set(source_specs):
        raise SnesGenesisSceneError(
            "source bindings must exactly match the manifest source names"
        )
    total_source_bytes = 0
    source_formats: dict[str, str] = {}
    source_hashes: dict[str, str] = {}
    source_data: dict[str, bytes] = {}
    for raw_name, raw_spec in source_specs.items():
        name = _identifier(raw_name, "source name")
        spec = _mapping(raw_spec, f"sources.{name}")
        _exact_keys(spec, {"format", "sha256"}, f"sources.{name}")
        source_format = spec["format"]
        if source_format not in {*SOURCE_FORMATS, PALETTE_SOURCE_FORMAT}:
            raise SnesGenesisSceneError(f"sources.{name}.format is unsupported")
        data = sources[name]
        if not isinstance(data, bytes):
            raise SnesGenesisSceneError("source bindings must contain bytes")
        if len(data) > limits.max_source_bytes:
            raise SnesGenesisSceneError("source file exceeds the configured byte limit")
        total_source_bytes += len(data)
        if total_source_bytes > limits.max_total_source_bytes:
            raise SnesGenesisSceneError(
                "source files exceed the configured total byte limit"
            )
        source_formats[name] = source_format
        source_hashes[name] = _verify_sha256(
            data, spec["sha256"], f"source {name!r} SHA-256"
        )
        source_data[name] = data

    quantization, index_policy = _validate_conversion_policy(
        _mapping(manifest["conversion"], "conversion")
    )
    target = _mapping(manifest["target"], "target")
    _exact_keys(
        target,
        {
            "vram_tile_base", "horizontal_mode", "display_height",
            "preview_width", "preview_height", "backdrop_cram_index",
        },
        "target",
    )
    vram_tile_base = _integer(
        target["vram_tile_base"], "target.vram_tile_base", 0, 0x7FF
    )
    horizontal_mode = target["horizontal_mode"]
    mode_contracts = {
        "H32": {"width": 256, "sprites": 64, "line_sprites": 16, "line_pixels": 256},
        "H40": {"width": 320, "sprites": 80, "line_sprites": 20, "line_pixels": 320},
    }
    if horizontal_mode not in mode_contracts:
        raise SnesGenesisSceneError("target.horizontal_mode must be 'H32' or 'H40'")
    mode_contract = mode_contracts[horizontal_mode]
    display_height = target["display_height"]
    if display_height not in (224, 240):
        raise SnesGenesisSceneError("target.display_height must be 224 or 240")
    preview_width = _integer(
        target["preview_width"],
        "target.preview_width",
        1,
        mode_contract["width"],
    )
    preview_height = _integer(
        target["preview_height"], "target.preview_height", 1, display_height
    )
    if preview_width * preview_height > limits.max_preview_pixels:
        raise SnesGenesisSceneError("target preview exceeds the configured pixel limit")
    backdrop_cram_index = _integer(
        target["backdrop_cram_index"], "target.backdrop_cram_index", 0, 63
    )

    requirements = _mapping(manifest["requirements"], "requirements")
    _exact_keys(
        requirements,
        {"tile_count", "map_entries", "sprite_count", "target_preview_rgb_sha256"},
        "requirements",
    )
    required_tile_count = _integer(
        requirements["tile_count"], "requirements.tile_count", 1, limits.max_tiles
    )
    required_map_entries = _integer(
        requirements["map_entries"],
        "requirements.map_entries",
        1,
        limits.max_map_entries,
    )
    required_sprite_count = _integer(
        requirements["sprite_count"],
        "requirements.sprite_count",
        0,
        limits.max_sprites,
    )
    expected_preview_hash_raw = requirements["target_preview_rgb_sha256"]
    expected_preview_hash = None
    if expected_preview_hash_raw is not None:
        expected_preview_hash = _normalize_sha256(
            expected_preview_hash_raw, "requirements.target_preview_rgb_sha256"
        )

    tile_entries = _list(manifest["tiles"], "tiles")
    if len(tile_entries) != required_tile_count:
        raise SnesGenesisSceneError("requirements.tile_count does not match tiles")
    if len(tile_entries) > limits.max_tiles:
        raise SnesGenesisSceneError("tiles exceeds the configured count limit")
    if vram_tile_base + len(tile_entries) > GENESIS_MAX_TILES:
        raise SnesGenesisSceneError("generated tiles exceed Genesis VRAM tile indices")
    tile_source_counts: dict[str, int] = {}
    tiles_output = bytearray()
    used_sources: set[str] = set()
    for item_index, raw_entry in enumerate(tile_entries):
        entry = _mapping(raw_entry, f"tiles[{item_index}]")
        _exact_keys(entry, {"source", "index"}, f"tiles[{item_index}]")
        source_name = _identifier(entry["source"], f"tiles[{item_index}].source")
        if source_name not in source_data:
            raise SnesGenesisSceneError(f"tiles[{item_index}] references an unknown source")
        source_format = source_formats[source_name]
        if source_format not in SOURCE_FORMATS:
            raise SnesGenesisSceneError(f"tiles[{item_index}] source is not planar tile data")
        bits_per_pixel = SOURCE_FORMATS[source_format]
        tile_bytes = bits_per_pixel * 8
        if source_name not in tile_source_counts:
            source_length = len(source_data[source_name])
            if not source_length:
                raise SnesGenesisSceneError("SNES planar source must not be empty")
            if source_length % tile_bytes:
                raise SnesGenesisSceneError(
                    f"SNES {bits_per_pixel}bpp source must be a multiple of {tile_bytes} bytes"
                )
            tile_source_counts[source_name] = source_length // tile_bytes
        tile_index = _integer(
            entry["index"],
            f"tiles[{item_index}].index",
            0,
            tile_source_counts[source_name] - 1,
        )
        source_offset = tile_index * tile_bytes
        decoded_tile = decode_snes_planar_tile(
            source_data[source_name][source_offset:source_offset + tile_bytes],
            bits_per_pixel,
        )
        tiles_output.extend(
            pack_genesis_tile(
                _apply_snes_index_policy(
                    decoded_tile,
                    bits_per_pixel=bits_per_pixel,
                    policy=index_policy,
                )
            )
        )
        used_sources.add(source_name)
    tiles_data = bytes(tiles_output)

    palette_entries = _list(manifest["palettes"], "palettes")
    if not 1 <= len(palette_entries) <= 4:
        raise SnesGenesisSceneError("palettes must contain between one and four entries")
    cram_words = [0] * GENESIS_CRAM_COLORS
    populated_slots: set[int] = set()
    palette_names: set[str] = set()
    for item_index, raw_entry in enumerate(palette_entries):
        entry = _mapping(raw_entry, f"palettes[{item_index}]")
        _exact_keys(
            entry,
            {"name", "source", "first_color", "color_count", "target_slot"},
            f"palettes[{item_index}]",
        )
        palette_name = _identifier(entry["name"], f"palettes[{item_index}].name")
        if palette_name in palette_names:
            raise SnesGenesisSceneError("palette names must be unique")
        palette_names.add(palette_name)
        source_name = _identifier(entry["source"], f"palettes[{item_index}].source")
        if source_name not in source_data:
            raise SnesGenesisSceneError(f"palettes[{item_index}] references an unknown source")
        if source_formats[source_name] != PALETTE_SOURCE_FORMAT:
            raise SnesGenesisSceneError(f"palettes[{item_index}] source is not SNES CGRAM")
        data = source_data[source_name]
        if not data or len(data) % 2:
            raise SnesGenesisSceneError("SNES CGRAM source must contain whole 16-bit colors")
        if len(data) < 32:
            raise SnesGenesisSceneError("SNES CGRAM source must contain at least 16 colors")
        color_count = _integer(
            entry["color_count"], f"palettes[{item_index}].color_count", 16, 16
        )
        first_color = _integer(
            entry["first_color"],
            f"palettes[{item_index}].first_color",
            0,
            len(data) // 2 - color_count,
        )
        target_slot = _integer(
            entry["target_slot"], f"palettes[{item_index}].target_slot", 0, 3
        )
        if target_slot in populated_slots:
            raise SnesGenesisSceneError("target palette slots must be unique")
        populated_slots.add(target_slot)
        for color_offset in range(color_count):
            target_color_offset = _target_palette_color_offset(
                color_offset, index_policy
            )
            if target_color_offset is None:
                continue
            source_offset = (first_color + color_offset) * 2
            snes_word = int.from_bytes(data[source_offset:source_offset + 2], "little")
            if snes_word & 0x8000:
                raise SnesGenesisSceneError("SNES CGRAM color has its unused high bit set")
            cram_words[target_slot * 16 + target_color_offset] = snes_bgr555_to_genesis_word(
                snes_word, quantization=quantization
            )
        used_sources.add(source_name)
    cram_data = b"".join(word.to_bytes(2, "big") for word in cram_words)

    map_spec = _mapping(manifest["map"], "map")
    _exact_keys(map_spec, {"width", "height", "entries"}, "map")
    map_width = _integer(map_spec["width"], "map.width", 1, 128)
    map_height = _integer(map_spec["height"], "map.height", 1, 128)
    if map_width * map_height > limits.max_map_entries:
        raise SnesGenesisSceneError("map exceeds the configured entry limit")
    map_entries = _list(map_spec["entries"], "map.entries")
    if len(map_entries) != map_width * map_height:
        raise SnesGenesisSceneError("map.entries must exactly fill map.width by map.height")
    if len(map_entries) != required_map_entries:
        raise SnesGenesisSceneError("requirements.map_entries does not match map.entries")
    map_output = bytearray()
    for item_index, raw_entry in enumerate(map_entries):
        entry = _mapping(raw_entry, f"map.entries[{item_index}]")
        _exact_keys(
            entry,
            {"tile", "palette", "priority", "h_flip", "v_flip"},
            f"map.entries[{item_index}]",
        )
        local_tile = _integer(
            entry["tile"],
            f"map.entries[{item_index}].tile",
            0,
            len(tile_entries) - 1,
        )
        palette_slot = _integer(
            entry["palette"], f"map.entries[{item_index}].palette", 0, 3
        )
        if palette_slot not in populated_slots:
            raise SnesGenesisSceneError("map entry references an unpopulated palette slot")
        word = genesis_name_word(
            vram_tile_base + local_tile,
            palette=palette_slot,
            priority=_boolean(
                entry["priority"], f"map.entries[{item_index}].priority"
            ),
            h_flip=_boolean(entry["h_flip"], f"map.entries[{item_index}].h_flip"),
            v_flip=_boolean(entry["v_flip"], f"map.entries[{item_index}].v_flip"),
        )
        map_output.extend(word.to_bytes(2, "big"))
    map_data = bytes(map_output)

    sprite_entries = _list(manifest["sprites"], "sprites")
    if len(sprite_entries) != required_sprite_count:
        raise SnesGenesisSceneError("requirements.sprite_count does not match sprites")
    if len(sprite_entries) > min(
        limits.max_sprites, GENESIS_MAX_SPRITES, mode_contract["sprites"]
    ):
        raise SnesGenesisSceneError(
            f"sprites exceeds the {horizontal_mode} hardware count limit"
        )
    sat_output = bytearray()
    scanline_sprite_counts = [0] * display_height
    scanline_sprite_pixels = [0] * display_height
    for item_index, raw_entry in enumerate(sprite_entries):
        entry = _mapping(raw_entry, f"sprites[{item_index}]")
        _exact_keys(
            entry,
            {
                "x", "y", "width_tiles", "height_tiles", "tile", "palette",
                "priority", "h_flip", "v_flip",
            },
            f"sprites[{item_index}]",
        )
        width_tiles = _integer(
            entry["width_tiles"], f"sprites[{item_index}].width_tiles", 1, 4
        )
        height_tiles = _integer(
            entry["height_tiles"], f"sprites[{item_index}].height_tiles", 1, 4
        )
        sprite_x = _integer(entry["x"], f"sprites[{item_index}].x", -128, 383)
        sprite_y = _integer(entry["y"], f"sprites[{item_index}].y", -128, 895)
        first_line = max(sprite_y, 0)
        final_line = min(sprite_y + height_tiles * 8, display_height)
        for line in range(first_line, final_line):
            scanline_sprite_counts[line] += 1
            scanline_sprite_pixels[line] += width_tiles * 8
            if scanline_sprite_counts[line] > mode_contract["line_sprites"]:
                raise SnesGenesisSceneError(
                    f"sprites exceed the {horizontal_mode} per-scanline count limit"
                )
            if scanline_sprite_pixels[line] > mode_contract["line_pixels"]:
                raise SnesGenesisSceneError(
                    f"sprites exceed the {horizontal_mode} per-scanline pixel limit"
                )
        local_tile = _integer(
            entry["tile"], f"sprites[{item_index}].tile", 0, len(tile_entries) - 1
        )
        if local_tile + width_tiles * height_tiles > len(tile_entries):
            raise SnesGenesisSceneError("sprite tile span exceeds the generated payload")
        palette_slot = _integer(
            entry["palette"], f"sprites[{item_index}].palette", 0, 3
        )
        if palette_slot not in populated_slots:
            raise SnesGenesisSceneError("sprite references an unpopulated palette slot")
        link = item_index + 1 if item_index + 1 < len(sprite_entries) else 0
        sat_output.extend(
            pack_genesis_sat_entry(
                x=sprite_x,
                y=sprite_y,
                width_tiles=width_tiles,
                height_tiles=height_tiles,
                tile_index=vram_tile_base + local_tile,
                palette=palette_slot,
                priority=entry["priority"],
                h_flip=entry["h_flip"],
                v_flip=entry["v_flip"],
                link=link,
            )
        )
    if not sprite_entries:
        # A zero-byte upload cannot clear a previously populated hardware SAT.
        # Emit an offscreen entry 0 with link 0 (and raw X=0 sprite masking)
        # so the payload deterministically terminates an existing list.
        sat_output.extend(
            pack_genesis_sat_entry(
                x=-128,
                y=-128,
                width_tiles=1,
                height_tiles=1,
                tile_index=vram_tile_base,
                palette=min(populated_slots),
                priority=False,
                h_flip=False,
                v_flip=False,
                link=0,
            )
        )
    sat_data = bytes(sat_output)

    if set(source_specs) != used_sources:
        raise SnesGenesisSceneError("manifest declares source bindings that are not used")
    target_rgb = _render_target_rgb(
        tiles_data=tiles_data,
        cram_data=cram_data,
        map_data=map_data,
        sat_data=sat_data,
        map_width=map_width,
        map_height=map_height,
        vram_tile_base=vram_tile_base,
        preview_width=preview_width,
        preview_height=preview_height,
        backdrop_cram_index=backdrop_cram_index,
    )
    target_rgb_hash = sha256_bytes(target_rgb)
    if expected_preview_hash is not None and not hmac.compare_digest(
        target_rgb_hash, expected_preview_hash
    ):
        raise SnesGenesisSceneError("requirements.target_preview_rgb_sha256 mismatch")
    preview_png = _png_from_rgb(target_rgb, preview_width, preview_height)

    artifact_bytes = {
        "tiles": tiles_data,
        "cram": cram_data,
        "map": map_data,
        "sat": sat_data,
        "preview_png": preview_png,
    }
    output_total = sum(len(data) for data in artifact_bytes.values())
    if output_total > limits.max_output_bytes:
        raise SnesGenesisSceneError("generated artifacts exceed the configured output limit")
    # Imported lazily because palette_preview reuses this converter while the
    # analyzer shares its public validation error type.
    from .genesis_shadow_highlight import analyze_genesis_shadow_highlight

    metadata = {
        "schema": MANIFEST_SCHEMA,
        "generator": {
            "name": "ardk-snes-genesis-scene",
            "version": GENERATOR_VERSION,
        },
        "asset": asset_name,
        "manifest_sha256": manifest_hash,
        "sources": {
            name: {"format": source_formats[name], "sha256": source_hashes[name]}
            for name in sorted(source_specs)
        },
        "conversion": dict(manifest["conversion"]),
        "target": dict(target),
        "payload_layout": {
            "tiles": {
                "bytes_per_tile": GENESIS_TILE_BYTES,
                "order": "manifest-order",
                "nibble_order": "high-left",
            },
            "cram": {
                "colors": GENESIS_CRAM_COLORS,
                "word_endian": "big",
            },
            "map": {
                "width": map_width,
                "height": map_height,
                "order": "row-major",
                "word_endian": "big",
            },
            "sat": {
                "logical_entries": len(sprite_entries),
                "payload_records": len(sat_data) // 8,
                "record_bytes": 8,
                "index_base": 0,
                "word_endian": "big",
            },
        },
        "counts": {
            "tiles": len(tile_entries),
            "map_entries": len(map_entries),
            "sprites": len(sprite_entries),
            "populated_palette_slots": len(populated_slots),
        },
        "preview": {
            "rgb_sha256": target_rgb_hash,
            "expected_rgb_sha256": expected_preview_hash,
            "pin_verified": expected_preview_hash is not None,
        },
        "runtime_deployment": {
            "schema": GENESIS_SCENE_DEPLOYMENT_SCHEMA,
            "state": (
                "runtime-ready"
                if expected_preview_hash is not None
                else "proof-only-unapproved"
            ),
            "deployment_id": asset_name,
            "approval": {
                "method": "tracked-target-preview-rgb-sha256",
                "sha256": expected_preview_hash,
                "verified": expected_preview_hash is not None,
            },
            "target": {
                "display_domain_id": "genesis.vdp",
                "palette_format_id": "genesis_cram_word",
                "cram_word_byte_order": "big",
            },
            "residency": {
                "unit": "complete-cram-bank",
                "ranges": [
                    {
                        "bank_index": slot,
                        "cram_start": slot * 16,
                        "color_count": 16,
                        "source_offset_bytes": slot * 32,
                        "byte_length": 32,
                        "sha256": sha256_bytes(
                            cram_data[slot * 32:(slot + 1) * 32]
                        ),
                    }
                    for slot in sorted(populated_slots)
                ],
            },
            "color_effects": {
                "shadow_highlight": analyze_genesis_shadow_highlight(
                    cram_data, tuple(sorted(populated_slots))
                ),
            },
        },
        "artifacts": {
            key: {"bytes": len(data), "sha256": sha256_bytes(data)}
            for key, data in artifact_bytes.items()
        },
        "provenance": [
            {
                "repository": "https://github.com/snesrev/zelda3",
                "commit": "fbbb3f967a51fafe642e6140d0753979e73b4090",
                "license": "MIT",
                "reuse": "close-port of planar decode conventions",
            },
            {
                "repository": "https://github.com/Optiroc/SuperFamiconv",
                "commit": "d903daf1b74c9ec6db7949fe62af2f0b58bdc23b",
                "license": "MIT",
                "reuse": "pattern-only cross-check",
            },
            {
                "repository": "https://github.com/Stephane-D/SGDK",
                "commit": "9c26b394f100744814863e44ecf8ec065aafb279",
                "license": "MIT",
                "reuse": "close-port packing, sprite-order, and H32/H40 limit conventions",
            },
        ],
    }
    metadata_bytes = _canonical_json_bytes(metadata)
    if output_total + len(metadata_bytes) > limits.max_output_bytes:
        raise SnesGenesisSceneError("generated artifacts exceed the configured output limit")
    report = {
        "asset": asset_name,
        "schema": MANIFEST_SCHEMA,
        "manifest_sha256": manifest_hash,
        "source_sha256": dict(sorted(source_hashes.items())),
        "preview_rgb_sha256": target_rgb_hash,
        "preview_pin_verified": expected_preview_hash is not None,
        "artifacts": {
            **{
                key: {"bytes": len(data), "sha256": sha256_bytes(data)}
                for key, data in artifact_bytes.items()
            },
            "metadata": {
                "bytes": len(metadata_bytes),
                "sha256": sha256_bytes(metadata_bytes),
            },
        },
    }
    return SnesGenesisSceneBundle(
        asset_name=asset_name,
        tiles_data=tiles_data,
        cram_data=cram_data,
        map_data=map_data,
        sat_data=sat_data,
        preview_png=preview_png,
        metadata_json=metadata_bytes.decode("utf-8"),
        report=report,
    )


def convert_pinned_scene_files(
    source_paths: Mapping[str, Path],
    manifest_path: Path,
    manifest_sha256: str,
    *,
    limits: SnesGenesisSceneLimits = _DEFAULT_LIMITS,
) -> SnesGenesisSceneBundle:
    """Load bounded, hash-pinned files and convert one scene."""

    manifest, actual_manifest_hash = load_pinned_scene_manifest(
        manifest_path, manifest_sha256, limits=limits
    )
    declared_sources = _mapping(manifest.get("sources"), "sources")
    if set(source_paths) != set(declared_sources):
        raise SnesGenesisSceneError(
            "source bindings must exactly match the manifest source names"
        )
    loaded: dict[str, bytes] = {}
    total = 0
    for name in sorted(source_paths):
        _identifier(name, "source binding name")
        data = _read_bounded_file(
            Path(source_paths[name]), limits.max_source_bytes, "source"
        )
        total += len(data)
        if total > limits.max_total_source_bytes:
            raise SnesGenesisSceneError(
                "source files exceed the configured total byte limit"
            )
        loaded[name] = data
    return convert_snes_to_genesis_scene(
        loaded,
        manifest,
        manifest_sha256=actual_manifest_hash,
        limits=limits,
    )


def write_scene_bundle(
    bundle: SnesGenesisSceneBundle, output_directory: Path
) -> dict[str, Path]:
    """Write all six artifacts for a previously verified bundle."""

    asset_name = _identifier(bundle.asset_name, "bundle.asset_name")
    output_directory = Path(output_directory)
    output_directory.mkdir(parents=True, exist_ok=True)
    base = output_directory / asset_name
    paths = {
        "tiles": Path(f"{base}.tiles.bin"),
        "cram": Path(f"{base}.cram.bin"),
        "map": Path(f"{base}.map.bin"),
        "sat": Path(f"{base}.sat.bin"),
        "metadata": Path(f"{base}.metadata.json"),
        "preview": Path(f"{base}.preview.png"),
    }
    paths["tiles"].write_bytes(bundle.tiles_data)
    paths["cram"].write_bytes(bundle.cram_data)
    paths["map"].write_bytes(bundle.map_data)
    paths["sat"].write_bytes(bundle.sat_data)
    paths["metadata"].write_text(bundle.metadata_json, encoding="utf-8", newline="\n")
    paths["preview"].write_bytes(bundle.preview_png)
    return paths


__all__ = [
    "MANIFEST_SCHEMA",
    "GENESIS_SCENE_DEPLOYMENT_SCHEMA",
    "GENERATOR_VERSION",
    "SNES_TILE_WIDTH",
    "SNES_TILE_HEIGHT",
    "GENESIS_TILE_BYTES",
    "GENESIS_CRAM_COLORS",
    "GENESIS_CRAM_BYTES",
    "GENESIS_MAX_TILES",
    "GENESIS_MAX_SPRITES",
    "SOURCE_FORMATS",
    "PALETTE_SOURCE_FORMAT",
    "PALETTE_QUANTIZATION_POLICIES",
    "SnesGenesisSceneError",
    "SnesGenesisSceneLimits",
    "SnesGenesisSceneBundle",
    "sha256_bytes",
    "load_pinned_scene_manifest",
    "decode_snes_planar_tile",
    "decode_snes_planar_tiles",
    "pack_genesis_tile",
    "composite_genesis_4bpp",
    "decode_genesis_tile",
    "snes_bgr555_to_genesis_word",
    "decode_genesis_cram_word",
    "genesis_name_word",
    "pack_genesis_sat_entry",
    "convert_snes_to_genesis_scene",
    "convert_pinned_scene_files",
    "write_scene_bundle",
]
