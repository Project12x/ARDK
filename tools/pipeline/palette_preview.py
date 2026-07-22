"""Digest-bound indexed preview proofs for immutable :mod:`palette_plan` data.

The preview path is deliberately separate from approval and source mutation.
It converts the current plan assignments into exact Genesis CRAM and packed
4bpp tile bytes, then reconstructs a deterministic RGBA contact sheet only by
decoding those emitted target payloads.

Reference implementation notes
------------------------------
The Genesis byte layout/index-zero rules and the broader indexed-palette
handoff were checked pattern-only against:

* Stephane-D/SGDK at ``9c26b394f100744814863e44ecf8ec065aafb279``
  (MIT), principally ``ImageUtil.java``, ``Tile.java``, ``Tileset.java``,
  ``Palette.java``, and ``inc/pal.h``.
* Optiroc/SuperFamiconv at
  ``d903daf1b74c9ec6db7949fe62af2f0b58bdc23b`` (MIT), principally
  ``Image.cpp``, ``Palette.cpp``, ``Palette.h``, and ``Tiles.cpp``.  Its
  indexed-palette architecture is a reference, not a Genesis byte oracle;
  ARDK does not adopt its MD nibble or native-palette byte ordering.

ARDK reuses its own exact Genesis pack/decode primitives from
``snes_genesis_scene.py``.  No upstream source is copied here.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any, ClassVar, Mapping, Sequence


if __name__ == "pipeline.palette_preview":
    sys.modules.setdefault("tools.pipeline.palette_preview", sys.modules[__name__])
elif __name__ == "tools.pipeline.palette_preview":
    sys.modules.setdefault("pipeline.palette_preview", sys.modules[__name__])

from .palette_plan import (
    PALETTE_PLAN_SCHEMA,
    PalettePlan,
    PalettePlanApproval,
    PalettePlanError,
    SourceFingerprint,
    _array,
    _canonical_json,
    _exact_keys,
    _freeze_json,
    _integer,
    _json_digest,
    _mapping,
    _nonempty_string,
    _plan_palette_scene_with_inputs,
    _same_file_or_path,
    _sha256_value,
    _strict_json_loads,
    _thaw_json,
    require_approved_plan,
)
from .palettes.genesis_palettes import rgb_to_genesis_vdp, snap_to_genesis_color
from .snes_genesis_scene import (
    GENESIS_CRAM_BYTES,
    GENESIS_TILE_BYTES,
    decode_genesis_cram_word,
    decode_genesis_tile,
    pack_genesis_tile,
)

try:
    from PIL import Image
    HAS_PILLOW = True
except ImportError:
    Image = None
    HAS_PILLOW = False

try:
    import yaml
    HAS_YAML = True
except ImportError:
    yaml = None
    HAS_YAML = False


PALETTE_PREVIEW_PROOF_SCHEMA = "ardk.palette-preview-proof.v1"
PALETTE_PREVIEW_GENERATOR_VERSION = "1.0.0"
PALETTE_PREVIEW_ALGORITHM = "genesis-vdp-packed-contact-sheet-v1"
PALETTE_PREVIEW_REFERENCE_REUSE = "pattern-only"

CRAM_SUFFIX = ".palette.cram.bin"
INDICES_SUFFIX = ".indices.bin"
PREVIEW_SUFFIX = ".contact-sheet.png"
PROOF_SUFFIX = ".preview-proof.json"

_GENESIS_PALETTE_BANKS = 4
_GENESIS_COLORS_PER_BANK = 16
_TRANSPARENT_INDEX = 0
_GUTTER_PIXELS = 1

_PROOF_BODY_KEYS = {
    "generator",
    "bindings",
    "target",
    "palette_indices",
    "assignments",
    "contact_sheet",
    "artifacts",
    "application",
}

_REFERENCE_RECORDS = (
    {
        "repository": "https://github.com/Stephane-D/SGDK",
        "commit": "9c26b394f100744814863e44ecf8ec065aafb279",
        "license": "MIT",
        "files": [
            "tools/commons/src/sgdk/tool/ImageUtil.java",
            "tools/rescomp/src/sgdk/rescomp/type/Tile.java",
            "tools/rescomp/src/sgdk/rescomp/resource/Tileset.java",
            "tools/rescomp/src/sgdk/rescomp/resource/Palette.java",
            "inc/pal.h",
        ],
        "reuse_mode": "pattern-only",
    },
    {
        "repository": "https://github.com/Optiroc/SuperFamiconv",
        "commit": "d903daf1b74c9ec6db7949fe62af2f0b58bdc23b",
        "license": "MIT",
        "files": [
            "src/Image.cpp",
            "src/Palette.cpp",
            "src/Palette.h",
            "src/Tiles.cpp",
        ],
        "reuse_mode": "pattern-only",
    },
)


PalettePreviewError = PalettePlanError
RGB = tuple[int, int, int]


@dataclass(frozen=True)
class PalettePreviewLimits:
    """Resource ceilings for source decode and proof reconstruction."""

    max_assignments: int = 1024
    max_source_bytes: int = 64 * 1024 * 1024
    max_source_pixels: int = 16 * 1024 * 1024
    max_total_source_pixels: int = 64 * 1024 * 1024
    max_total_source_bytes: int = 256 * 1024 * 1024
    max_indices_bytes: int = 64 * 1024 * 1024
    max_preview_png_bytes: int = 64 * 1024 * 1024
    max_proof_bytes: int = 16 * 1024 * 1024
    max_contact_pixels: int = 64 * 1024 * 1024

    def __post_init__(self) -> None:
        hard_maxima = {
            "max_assignments": 1024,
            "max_source_bytes": 64 * 1024 * 1024,
            "max_source_pixels": 16 * 1024 * 1024,
            "max_total_source_pixels": 64 * 1024 * 1024,
            "max_total_source_bytes": 256 * 1024 * 1024,
            "max_indices_bytes": 64 * 1024 * 1024,
            "max_preview_png_bytes": 64 * 1024 * 1024,
            "max_proof_bytes": 16 * 1024 * 1024,
            "max_contact_pixels": 64 * 1024 * 1024,
        }
        for name, value in self.__dict__.items():
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise PalettePreviewError(f"preview limit {name} must be positive")
            if value > hard_maxima[name]:
                raise PalettePreviewError(
                    f"preview limit {name} exceeds the fixed safety maximum"
                )


_DEFAULT_LIMITS = PalettePreviewLimits()


def _sha256_bytes(data: bytes) -> str:
    return sha256(data).hexdigest()


def _read_bounded_file(path: Path, maximum: int, field: str) -> bytes:
    """Read at most ``maximum`` bytes without allocating an oversized file."""

    try:
        with path.open("rb") as handle:
            data = handle.read(maximum + 1)
    except OSError:
        raise PalettePreviewError(f"unable to read {field}") from None
    if len(data) > maximum:
        raise PalettePreviewError(f"{field} exceeds the byte limit")
    return data


def _rgb(value: Any, field: str) -> RGB:
    channels = _array(value, field)
    if len(channels) != 3 or any(
        isinstance(channel, bool)
        or not isinstance(channel, int)
        or not 0 <= channel <= 255
        for channel in channels
    ):
        raise PalettePreviewError(f"{field} must be an RGB triplet")
    return (int(channels[0]), int(channels[1]), int(channels[2]))


def _boolean(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise PalettePreviewError(f"{field} must be a Boolean")
    return value


def _rgba(value: Any, field: str) -> tuple[int, int, int, int]:
    channels = _array(value, field)
    if len(channels) != 4 or any(
        isinstance(channel, bool)
        or not isinstance(channel, int)
        or not 0 <= channel <= 255
        for channel in channels
    ):
        raise PalettePreviewError(f"{field} must be an RGBA tuple")
    return tuple(int(channel) for channel in channels)  # type: ignore[return-value]


def _system_transparency_from_bytes(
    plan: PalettePlan, data: bytes
) -> RGB:
    """Parse the exact fingerprinted system profile used by the plan."""

    fingerprint = SourceFingerprint.from_dict(plan.body["inputs"]["system_profile"])
    if len(data) != fingerprint.bytes or _sha256_bytes(data) != fingerprint.sha256:
        raise PalettePreviewError(
            "system profile bytes do not match the palette plan fingerprint"
        )
    try:
        text = data.decode("utf-8")
    except UnicodeError:
        raise PalettePreviewError("system profile must be UTF-8") from None
    suffix = Path(fingerprint.locator).suffix.lower()
    if suffix in {".yaml", ".yml"}:
        if not HAS_YAML:
            raise ImportError("PyYAML is required for YAML system profiles")
        try:
            parsed = yaml.safe_load(text)
        except yaml.YAMLError:
            raise PalettePreviewError("system profile cannot be parsed") from None
    else:
        try:
            parsed = json.loads(text)
        except (json.JSONDecodeError, ValueError, TypeError):
            raise PalettePreviewError("system profile cannot be parsed") from None
    if not isinstance(parsed, Mapping):
        raise PalettePreviewError("system profile must contain an object")
    palettes = parsed.get("palettes", {})
    if not isinstance(palettes, Mapping):
        raise PalettePreviewError("system profile palettes must contain an object")
    return _rgb(
        palettes.get("conventional_transparency_rgb", [255, 0, 255]),
        "system profile conventional transparency",
    )


def _all_plan_sources(plan: PalettePlan) -> tuple[SourceFingerprint, ...]:
    inputs = plan.body["inputs"]
    controls = tuple(
        SourceFingerprint.from_dict(inputs[name])
        for name in ("system_profile", "art_direction_profile", "scene_manifest")
    )
    assets = tuple(
        SourceFingerprint.from_dict(item) for item in inputs["asset_sources"]
    )
    return (*controls, *assets)


def _asset_plan_sources(plan: PalettePlan) -> tuple[SourceFingerprint, ...]:
    return tuple(
        SourceFingerprint.from_dict(item)
        for item in plan.body["inputs"]["asset_sources"]
    )


def _selected_access_groups(plan: PalettePlan) -> list[dict[str, Any]]:
    groups = plan.body["capability"]["selected_context"][
        "palette_access_groups"
    ]
    selected: list[dict[str, Any]] = []
    for group in groups:
        selected.append(
            {
                "id": str(group["id"]),
                "roles": list(group["roles"]),
                "bank_indices": list(group["bank_indices"]),
                "transparent_index": int(group["transparent_index"]),
                "index_zero_behavior": str(group["index_zero_behavior"]),
            }
        )
    return selected


def _palette_index_records(plan: PalettePlan) -> list[dict[str, Any]]:
    """Return four canonical banks, preserving visible black above index zero."""

    format_id = str(plan.body["capability"]["palette_format_id"])
    result: list[dict[str, Any]] = []
    for slot in sorted(plan.body["slots"], key=lambda item: int(item["bank_index"])):
        proposed = sorted(
            (
                (
                    int(record["native"]["value"]),
                    tuple(int(channel) for channel in record["rgb"]),
                )
                for record in slot["proposed_colors"]
            ),
            key=lambda item: (item[0], item[1]),
        )
        if len(proposed) > _GENESIS_COLORS_PER_BANK - 1:
            raise PalettePreviewError("proposed palette does not fit indices 1..15")
        entries: list[dict[str, Any]] = []
        for index in range(_GENESIS_COLORS_PER_BANK):
            if index == _TRANSPARENT_INDEX:
                state = "reserved-index-zero"
                native, color = 0, (0, 0, 0)
            elif index <= len(proposed):
                state = "proposed-color"
                native, color = proposed[index - 1]
            else:
                state = "unused"
                native, color = 0, (0, 0, 0)
            entries.append(
                {
                    "index": index,
                    "state": state,
                    "rgb": list(color),
                    "native": {"format_id": format_id, "value": native},
                }
            )
        result.append(
            {
                "slot_id": str(slot["slot_id"]),
                "bank_index": int(slot["bank_index"]),
                "entries": entries,
            }
        )
    return result


def _palette_lookup(
    palette_indices: Sequence[Mapping[str, Any]],
) -> dict[str, dict[RGB, int]]:
    lookups: dict[str, dict[RGB, int]] = {}
    for bank in palette_indices:
        lookup: dict[RGB, int] = {}
        for entry in bank["entries"]:
            if entry["state"] == "proposed-color":
                color = tuple(int(channel) for channel in entry["rgb"])
                lookup[color] = int(entry["index"])
        lookups[str(bank["slot_id"])] = lookup
    return lookups


def _cram_bytes(
    palette_indices: Sequence[Mapping[str, Any]],
) -> bytes:
    words: list[int] = []
    for bank in palette_indices:
        words.extend(int(entry["native"]["value"]) for entry in bank["entries"])
    data = b"".join(word.to_bytes(2, "big") for word in words)
    if len(data) != GENESIS_CRAM_BYTES:
        raise PalettePreviewError("preview CRAM payload must contain exactly 128 bytes")
    return data


def _merge_map(plan: PalettePlan) -> dict[str, tuple[tuple[RGB, RGB], ...]]:
    result: dict[str, tuple[tuple[RGB, RGB], ...]] = {
        str(slot["slot_id"]): () for slot in plan.body["slots"]
    }
    for proposal in plan.body["reduction_proposals"]:
        result[str(proposal["slot_id"])] = tuple(
            (
                _rgb(merge["source_rgb"], "merge.source_rgb"),
                _rgb(merge["target_rgb"], "merge.target_rgb"),
            )
            for merge in proposal["merges"]
        )
    return result


def _apply_merges(color: RGB, merges: Sequence[tuple[RGB, RGB]]) -> RGB:
    current = color
    for source, target in merges:
        if current == source:
            current = target
    return current


def _pack_tiled_indices(
    indices: Sequence[int], width: int, height: int
) -> tuple[bytes, int, int]:
    columns = (width + 7) // 8
    rows = (height + 7) // 8
    output = bytearray()
    for tile_y in range(rows):
        for tile_x in range(columns):
            tile: list[int] = []
            for y in range(8):
                source_y = tile_y * 8 + y
                for x in range(8):
                    source_x = tile_x * 8 + x
                    if source_x < width and source_y < height:
                        tile.append(int(indices[source_y * width + source_x]))
                    else:
                        tile.append(0)
            output.extend(pack_genesis_tile(tile))
    return bytes(output), columns, rows


def _decode_assignment_indices(
    data: bytes, record: Mapping[str, Any]
) -> bytes:
    width = int(record["width"])
    height = int(record["height"])
    columns = int(record["tile_columns"])
    rows = int(record["tile_rows"])
    offset = int(record["indices_offset"])
    length = int(record["indices_bytes"])
    payload = data[offset:offset + length]
    if len(payload) != length or length != columns * rows * GENESIS_TILE_BYTES:
        raise PalettePreviewError("assignment index payload length is inconsistent")
    cropped = bytearray(width * height)
    tile_offset = 0
    for tile_y in range(rows):
        for tile_x in range(columns):
            tile = decode_genesis_tile(
                payload[tile_offset:tile_offset + GENESIS_TILE_BYTES]
            )
            tile_offset += GENESIS_TILE_BYTES
            for y in range(8):
                target_y = tile_y * 8 + y
                if target_y >= height:
                    continue
                for x in range(8):
                    target_x = tile_x * 8 + x
                    if target_x < width:
                        cropped[target_y * width + target_x] = tile[y * 8 + x]
    return bytes(cropped)


def _decode_cram(data: bytes) -> tuple[RGB, ...]:
    if len(data) != GENESIS_CRAM_BYTES:
        raise PalettePreviewError("CRAM artifact must contain exactly 128 bytes")
    return tuple(
        decode_genesis_cram_word(int.from_bytes(data[offset:offset + 2], "big"))
        for offset in range(0, len(data), 2)
    )


def _render_contact_rgba(
    assignments: Sequence[Mapping[str, Any]],
    indices_data: bytes,
    cram_data: bytes,
    width: int,
    height: int,
) -> bytes:
    palette = _decode_cram(cram_data)
    rgba = bytearray(width * height * 4)
    for record in assignments:
        pixels = _decode_assignment_indices(indices_data, record)
        bank = int(record["bank_index"])
        source_width = int(record["width"])
        source_height = int(record["height"])
        contact_x = int(record["contact_x"])
        contact_y = int(record["contact_y"])
        for y in range(source_height):
            for x in range(source_width):
                index = pixels[y * source_width + x]
                if index == _TRANSPARENT_INDEX:
                    continue
                color = palette[bank * _GENESIS_COLORS_PER_BANK + index]
                target = ((contact_y + y) * width + contact_x + x) * 4
                rgba[target:target + 4] = bytes((*color, 255))
    return bytes(rgba)


def _png_from_rgba(rgba: bytes, width: int, height: int) -> bytes:
    if not HAS_PILLOW:
        raise ImportError("Pillow is required for palette preview proofs")
    image = Image.frombytes("RGBA", (width, height), rgba)
    output = BytesIO()
    image.save(output, format="PNG", optimize=False, compress_level=9)
    return output.getvalue()


def _rgba_from_png(data: bytes) -> tuple[int, int, bytes]:
    if not HAS_PILLOW:
        raise ImportError("Pillow is required for palette preview proofs")
    try:
        with Image.open(BytesIO(data)) as image:
            if (
                image.format != "PNG"
                or image.mode != "RGBA"
                or getattr(image, "n_frames", 1) != 1
            ):
                raise PalettePreviewError(
                    "preview artifact must be one non-animated RGBA PNG"
                )
            if image.width * image.height > _DEFAULT_LIMITS.max_contact_pixels:
                raise PalettePreviewError("preview PNG exceeds the pixel limit")
            image.load()
            rgba = image.convert("RGBA")
            return rgba.width, rgba.height, rgba.tobytes()
    except PalettePreviewError:
        raise
    except (OSError, ValueError, Image.DecompressionBombError):
        raise PalettePreviewError("preview artifact is not a valid PNG") from None


def _artifact_record(
    *, suffix: str, format_id: str, data: bytes
) -> dict[str, Any]:
    return {
        "file_suffix": suffix,
        "format": format_id,
        "bytes": len(data),
        "sha256": _sha256_bytes(data),
    }


def _validate_artifact_record(
    value: Any,
    field: str,
    *,
    suffix: str,
    format_id: str,
) -> None:
    record = _mapping(value, field)
    _exact_keys(record, {"file_suffix", "format", "bytes", "sha256"}, field)
    if record["file_suffix"] != suffix or record["format"] != format_id:
        raise PalettePreviewError(f"{field} format contract is unsupported")
    _integer(record["bytes"], f"{field}.bytes")
    _sha256_value(record["sha256"], f"{field}.sha256")


def _validate_proof_body(body: Mapping[str, Any]) -> None:
    body = _mapping(body, "preview proof")
    _exact_keys(body, _PROOF_BODY_KEYS, "preview proof")

    generator = _mapping(body["generator"], "preview proof.generator")
    _exact_keys(
        generator,
        {
            "name",
            "component",
            "version",
            "algorithm",
            "reference_reuse",
            "references",
        },
        "preview proof.generator",
    )
    if (
        generator["name"] != "ardk"
        or generator["component"] != "palette-preview-proof"
        or generator["version"] != PALETTE_PREVIEW_GENERATOR_VERSION
        or generator["algorithm"] != PALETTE_PREVIEW_ALGORITHM
        or generator["reference_reuse"] != PALETTE_PREVIEW_REFERENCE_REUSE
        or _thaw_json(generator["references"]) != list(_REFERENCE_RECORDS)
    ):
        raise PalettePreviewError("preview proof generator is unsupported")

    bindings = _mapping(body["bindings"], "preview proof.bindings")
    _exact_keys(
        bindings,
        {"plan_schema", "plan_sha256", "selected_context_sha256", "sources"},
        "preview proof.bindings",
    )
    if bindings["plan_schema"] != PALETTE_PLAN_SCHEMA:
        raise PalettePreviewError("preview proof plan schema is unsupported")
    _sha256_value(bindings["plan_sha256"], "preview proof plan digest")
    _sha256_value(
        bindings["selected_context_sha256"],
        "preview proof selected-context digest",
    )
    sources = [
        SourceFingerprint.from_dict(item)
        for item in _array(bindings["sources"], "preview proof sources")
    ]
    if len({item.source_id for item in sources}) != len(sources):
        raise PalettePreviewError("preview proof source IDs must be unique")

    target = _mapping(body["target"], "preview proof.target")
    _exact_keys(
        target,
        {
            "target_id",
            "display_domain_id",
            "mode_id",
            "palette_format_id",
            "tile_format",
            "tile_width",
            "tile_height",
            "bytes_per_tile",
            "palette_banks",
            "colors_per_bank",
            "cram_bytes",
            "transparent_index",
            "palette_access_groups",
        },
        "preview proof.target",
    )
    for name in ("target_id", "display_domain_id", "mode_id", "palette_format_id"):
        _nonempty_string(target[name], f"preview proof.target.{name}")
    expected_target = {
        "display_domain_id": "genesis.vdp",
        "palette_format_id": "genesis_cram_word",
        "tile_format": "genesis_4bpp_packed",
        "tile_width": 8,
        "tile_height": 8,
        "bytes_per_tile": GENESIS_TILE_BYTES,
        "palette_banks": _GENESIS_PALETTE_BANKS,
        "colors_per_bank": _GENESIS_COLORS_PER_BANK,
        "cram_bytes": GENESIS_CRAM_BYTES,
        "transparent_index": _TRANSPARENT_INDEX,
    }
    for key, value in expected_target.items():
        actual = target.get(key)
        if isinstance(value, int):
            actual = _integer(actual, f"preview proof.target.{key}")
        if actual != value:
            raise PalettePreviewError("preview proof target is not the Genesis VDP")
    group_ids: set[str] = set()
    group_banks: dict[str, tuple[int, ...]] = {}
    for index, raw in enumerate(
        _array(target["palette_access_groups"], "preview proof access groups")
    ):
        group = _mapping(raw, f"preview proof access groups[{index}]")
        _exact_keys(
            group,
            {"id", "roles", "bank_indices", "transparent_index", "index_zero_behavior"},
            f"preview proof access groups[{index}]",
        )
        group_id = _nonempty_string(group["id"], "preview proof access group id")
        if group_id in group_ids:
            raise PalettePreviewError("preview proof access group IDs must be unique")
        group_ids.add(group_id)
        roles = _array(group["roles"], "preview proof access group roles")
        if not roles or any(not isinstance(role, str) or not role for role in roles):
            raise PalettePreviewError("preview proof access-group roles are invalid")
        banks = tuple(
            _integer(bank, "preview proof access-group bank")
            for bank in _array(
                group["bank_indices"], "preview proof access-group banks"
            )
        )
        if (
            not banks
            or len(set(banks)) != len(banks)
            or any(bank >= 4 for bank in banks)
        ):
            raise PalettePreviewError("preview proof access-group banks are invalid")
        group_banks[group_id] = banks
        if _integer(
            group["transparent_index"], "preview proof access-group transparent index"
        ) != 0:
            raise PalettePreviewError("preview proof access-group index zero is invalid")
        _nonempty_string(
            group["index_zero_behavior"], "preview proof index-zero behavior"
        )

    palette_indices = _array(
        body["palette_indices"], "preview proof.palette_indices"
    )
    if len(palette_indices) != _GENESIS_PALETTE_BANKS:
        raise PalettePreviewError("preview proof must contain four palette banks")
    slot_ids: set[str] = set()
    slot_banks: dict[str, int] = {}
    slot_max_proposed_index: dict[str, int] = {}
    for bank_index, raw_bank in enumerate(palette_indices):
        bank = _mapping(raw_bank, f"preview proof palette bank {bank_index}")
        _exact_keys(bank, {"slot_id", "bank_index", "entries"}, "palette bank")
        slot_id = _nonempty_string(bank["slot_id"], "preview proof slot ID")
        declared_bank = _integer(bank["bank_index"], "preview proof bank index")
        if (
            slot_id in slot_ids
            or declared_bank != bank_index
            or slot_id != f"genesis.vdp:bank:{bank_index}"
        ):
            raise PalettePreviewError("preview proof palette banks are not canonical")
        slot_ids.add(slot_id)
        slot_banks[slot_id] = bank_index
        entries = _array(bank["entries"], "preview proof palette entries")
        if len(entries) != _GENESIS_COLORS_PER_BANK:
            raise PalettePreviewError("preview proof palette bank must contain 16 entries")
        seen_unused = False
        proposed_order: list[tuple[int, RGB]] = []
        for entry_index, raw_entry in enumerate(entries):
            entry = _mapping(raw_entry, "preview proof palette entry")
            _exact_keys(entry, {"index", "state", "rgb", "native"}, "palette entry")
            if _integer(entry["index"], "preview proof palette index") != entry_index:
                raise PalettePreviewError("preview proof palette indices are not canonical")
            color = _rgb(entry["rgb"], "preview proof palette RGB")
            native = _mapping(entry["native"], "preview proof native color")
            _exact_keys(native, {"format_id", "value"}, "preview proof native color")
            if native["format_id"] != "genesis_cram_word":
                raise PalettePreviewError("preview proof native palette format is invalid")
            value = _integer(native["value"], "preview proof native color")
            if value > 0x0EEE or value & 0xF111:
                raise PalettePreviewError("preview proof contains an invalid CRAM word")
            if snap_to_genesis_color(*color) != color or rgb_to_genesis_vdp(*color) != value:
                raise PalettePreviewError("preview proof RGB/native color mismatch")
            state = entry["state"]
            if entry_index == 0:
                if (
                    state != "reserved-index-zero"
                    or value != 0
                    or color != (0, 0, 0)
                ):
                    raise PalettePreviewError("preview proof index zero is not reserved")
            elif state == "proposed-color":
                if seen_unused:
                    raise PalettePreviewError("preview proof proposed colors must be contiguous")
                proposed_order.append((value, color))
            elif state == "unused":
                seen_unused = True
                if value != 0 or color != (0, 0, 0):
                    raise PalettePreviewError("unused palette entries must be zero-filled")
            else:
                raise PalettePreviewError("preview proof palette entry state is invalid")
        if proposed_order != sorted(proposed_order, key=lambda item: (item[0], item[1])):
            raise PalettePreviewError("preview proof proposed colors are not canonical")
        if len(set(proposed_order)) != len(proposed_order):
            raise PalettePreviewError("preview proof proposed colors must be unique")
        slot_max_proposed_index[slot_id] = len(proposed_order)

    assignments = _array(body["assignments"], "preview proof.assignments")
    if len(assignments) > _DEFAULT_LIMITS.max_assignments:
        raise PalettePreviewError("preview proof exceeds the assignment limit")
    source_ids = {item.source_id for item in sources if item.kind == "scene-asset"}
    assignment_ids: set[str] = set()
    next_offset = 0
    expected_y = 0
    widths: list[int] = []
    heights: list[int] = []
    for scene_index, raw_record in enumerate(assignments):
        record = _mapping(raw_record, f"preview proof assignment {scene_index}")
        _exact_keys(
            record,
            {
                "assignment_id",
                "source_id",
                "scene_index",
                "slot_id",
                "bank_index",
                "palette_access_group_id",
                "width",
                "height",
                "padded_width",
                "padded_height",
                "tile_columns",
                "tile_rows",
                "indices_offset",
                "indices_bytes",
                "cropped_indices_sha256",
                "index_histogram",
                "contact_x",
                "contact_y",
            },
            f"preview proof assignment {scene_index}",
        )
        assignment_id = _nonempty_string(record["assignment_id"], "assignment ID")
        if assignment_id in assignment_ids:
            raise PalettePreviewError("preview proof assignment IDs must be unique")
        assignment_ids.add(assignment_id)
        if record["source_id"] not in source_ids:
            raise PalettePreviewError("preview proof assignment source is unknown")
        if _integer(record["scene_index"], "assignment scene index") != scene_index:
            raise PalettePreviewError("preview proof assignments must follow scene order")
        if record["slot_id"] not in slot_ids:
            raise PalettePreviewError("preview proof assignment slot is unknown")
        bank_index = _integer(record["bank_index"], "assignment bank index")
        if bank_index >= 4 or slot_banks[str(record["slot_id"])] != bank_index:
            raise PalettePreviewError("preview proof assignment bank is out of range")
        group_id = record["palette_access_group_id"]
        if group_id not in group_ids:
            raise PalettePreviewError("preview proof assignment access group is unknown")
        if bank_index not in group_banks[str(group_id)]:
            raise PalettePreviewError("preview proof assignment bank violates its access group")
        width = _integer(record["width"], "assignment width", 1)
        height = _integer(record["height"], "assignment height", 1)
        columns = _integer(record["tile_columns"], "assignment tile columns", 1)
        rows = _integer(record["tile_rows"], "assignment tile rows", 1)
        if columns != (width + 7) // 8 or rows != (height + 7) // 8:
            raise PalettePreviewError("preview proof assignment tile geometry is invalid")
        padded_width = _integer(record["padded_width"], "assignment padded width", 1)
        padded_height = _integer(record["padded_height"], "assignment padded height", 1)
        if padded_width != columns * 8 or padded_height != rows * 8:
            raise PalettePreviewError("preview proof assignment padding is invalid")
        length = columns * rows * GENESIS_TILE_BYTES
        indices_offset = _integer(record["indices_offset"], "assignment index offset")
        indices_bytes = _integer(record["indices_bytes"], "assignment index bytes")
        if indices_offset != next_offset or indices_bytes != length:
            raise PalettePreviewError("preview proof assignment byte ranges are not canonical")
        next_offset += length
        _sha256_value(record["cropped_indices_sha256"], "cropped index digest")
        histogram = _array(record["index_histogram"], "assignment index histogram")
        if len(histogram) != 16:
            raise PalettePreviewError("assignment index histogram must contain 16 entries")
        pixel_total = 0
        histogram_counts: list[int] = []
        for color_index, raw_count in enumerate(histogram):
            count = _mapping(raw_count, "assignment index histogram entry")
            _exact_keys(count, {"index", "pixels"}, "assignment index histogram entry")
            if _integer(count["index"], "assignment histogram index") != color_index:
                raise PalettePreviewError("assignment index histogram is not canonical")
            pixels = _integer(count["pixels"], "assignment index pixels")
            histogram_counts.append(pixels)
            pixel_total += pixels
        if pixel_total != width * height:
            raise PalettePreviewError("assignment index histogram pixel count is invalid")
        if any(
            histogram_counts[index]
            for index in range(
                slot_max_proposed_index[str(record["slot_id"])] + 1,
                _GENESIS_COLORS_PER_BANK,
            )
        ):
            raise PalettePreviewError("assignment uses an unused palette index")
        contact_x = _integer(record["contact_x"], "assignment contact x")
        contact_y = _integer(record["contact_y"], "assignment contact y")
        if contact_x != 0 or contact_y != expected_y:
            raise PalettePreviewError("preview proof contact placements are not canonical")
        expected_y += height + _GUTTER_PIXELS
        widths.append(width)
        heights.append(height)

    contact = _mapping(body["contact_sheet"], "preview proof.contact_sheet")
    _exact_keys(
        contact,
        {
            "layout",
            "width",
            "height",
            "gutter_pixels",
            "pixel_format",
            "index_zero_rgba",
            "raw_rgba_bytes",
            "raw_rgba_sha256",
        },
        "preview proof.contact_sheet",
    )
    expected_width = max(widths, default=1)
    expected_height = sum(heights) + max(0, len(heights) - 1) * _GUTTER_PIXELS
    expected_height = max(1, expected_height)
    if expected_width * expected_height > _DEFAULT_LIMITS.max_contact_pixels:
        raise PalettePreviewError("preview proof contact sheet exceeds the pixel limit")
    contact_width = _integer(contact["width"], "preview contact width", 1)
    contact_height = _integer(contact["height"], "preview contact height", 1)
    gutter = _integer(contact["gutter_pixels"], "preview contact gutter")
    index_zero_rgba = _rgba(contact["index_zero_rgba"], "preview index-zero RGBA")
    raw_rgba_bytes = _integer(contact["raw_rgba_bytes"], "preview raw RGBA bytes")
    if (
        contact["layout"] != "vertical-scene-order-v1"
        or contact_width != expected_width
        or contact_height != expected_height
        or gutter != _GUTTER_PIXELS
        or contact["pixel_format"] != "rgba8888"
        or index_zero_rgba != (0, 0, 0, 0)
    ):
        raise PalettePreviewError("preview proof contact-sheet contract is invalid")
    if raw_rgba_bytes != expected_width * expected_height * 4:
        raise PalettePreviewError("preview proof raw RGBA length is invalid")
    _sha256_value(contact["raw_rgba_sha256"], "preview proof raw RGBA digest")

    artifacts = _mapping(body["artifacts"], "preview proof.artifacts")
    _exact_keys(artifacts, {"cram", "indices", "preview"}, "preview proof.artifacts")
    _validate_artifact_record(
        artifacts["cram"],
        "preview proof artifacts.cram",
        suffix=CRAM_SUFFIX,
        format_id="genesis-cram-be16-4x16",
    )
    _validate_artifact_record(
        artifacts["indices"],
        "preview proof artifacts.indices",
        suffix=INDICES_SUFFIX,
        format_id="genesis-4bpp-8x8-row-major-padded",
    )
    _validate_artifact_record(
        artifacts["preview"],
        "preview proof artifacts.preview",
        suffix=PREVIEW_SUFFIX,
        format_id="png-rgba8",
    )
    if artifacts["cram"]["bytes"] != GENESIS_CRAM_BYTES:
        raise PalettePreviewError("preview proof CRAM artifact length is invalid")
    if artifacts["indices"]["bytes"] != next_offset:
        raise PalettePreviewError("preview proof index artifact length is invalid")
    if artifacts["indices"]["bytes"] > _DEFAULT_LIMITS.max_indices_bytes:
        raise PalettePreviewError("preview proof index artifact exceeds the byte limit")
    if artifacts["preview"]["bytes"] <= 0:
        raise PalettePreviewError("preview proof PNG artifact is empty")
    if artifacts["preview"]["bytes"] > _DEFAULT_LIMITS.max_preview_png_bytes:
        raise PalettePreviewError("preview proof PNG artifact exceeds the byte limit")

    application = _mapping(body["application"], "preview proof.application")
    _exact_keys(
        application,
        {
            "state",
            "source_art_mutated",
            "approval_required_for_generation",
            "approval_included",
            "move_candidates_applied",
        },
        "preview proof.application",
    )
    for field in (
        "source_art_mutated",
        "approval_required_for_generation",
        "approval_included",
        "move_candidates_applied",
    ):
        _boolean(application[field], f"preview proof.application.{field}")
    if application != {
        "state": "proof-only",
        "source_art_mutated": False,
        "approval_required_for_generation": False,
        "approval_included": False,
        "move_candidates_applied": False,
    }:
        raise PalettePreviewError("preview proof application boundary is invalid")


@dataclass(frozen=True)
class PalettePreviewProof:
    """Deep-immutable canonical evidence bound to one PalettePlan digest."""

    body: Mapping[str, Any]
    schema: ClassVar[str] = PALETTE_PREVIEW_PROOF_SCHEMA

    def __post_init__(self) -> None:
        frozen = _freeze_json(self.body, "preview proof")
        object.__setattr__(self, "body", frozen)
        _validate_proof_body(frozen)

    @property
    def digest(self) -> str:
        return _json_digest(self.body)

    def __hash__(self) -> int:
        return int(self.digest[:16], 16) & ((1 << 63) - 1)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "digest": {"algorithm": "sha256", "value": self.digest},
            "proof": _thaw_json(self.body),
        }

    def to_json(self) -> str:
        return _canonical_json(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PalettePreviewProof":
        data = _mapping(data, "palette preview proof")
        _exact_keys(data, {"schema", "digest", "proof"}, "palette preview proof")
        if data["schema"] != cls.schema:
            raise PalettePreviewError(f"schema must be {cls.schema!r}")
        digest = _mapping(data["digest"], "palette preview proof digest")
        _exact_keys(digest, {"algorithm", "value"}, "palette preview proof digest")
        if digest["algorithm"] != "sha256":
            raise PalettePreviewError("palette preview proof digest must use sha256")
        expected = _sha256_value(digest["value"], "palette preview proof digest")
        result = cls(_mapping(data["proof"], "preview proof"))
        if result.digest != expected:
            raise PalettePreviewError("palette preview proof digest mismatch")
        return result

    @classmethod
    def from_json(cls, text: str) -> "PalettePreviewProof":
        return cls.from_dict(_strict_json_loads(text, "palette preview proof"))

    @classmethod
    def load(cls, path: str | Path) -> "PalettePreviewProof":
        data = _read_bounded_file(
            Path(path), _DEFAULT_LIMITS.max_proof_bytes, "palette preview proof"
        )
        try:
            text = data.decode("utf-8")
        except UnicodeError:
            raise PalettePreviewError("palette preview proof must be UTF-8") from None
        return cls.from_json(text)

    def binds_to(self, plan: PalettePlan) -> bool:
        """Return whether metadata binds to ``plan``; this is not source replay."""
        try:
            _require_proof_plan_binding(plan, self)
        except PalettePreviewError:
            return False
        return True

    def format_human(self) -> str:
        target = self.body["target"]
        contact = self.body["contact_sheet"]
        return "\n".join(
            (
                "ARDK PalettePreviewProof v1",
                f"Plan SHA-256: {self.body['bindings']['plan_sha256']}",
                (
                    "Target: "
                    f"{target['target_id']} / {target['display_domain_id']} / "
                    f"{target['mode_id']}"
                ),
                f"Assignments: {len(self.body['assignments'])}",
                f"Contact sheet: {contact['width']}x{contact['height']} RGBA",
                "Application: proof only; no source mutation or approval included",
                f"Proof SHA-256: {self.digest}",
            )
        )


@dataclass(frozen=True)
class PalettePreviewBundle:
    """A proof and the exact three artifacts it authenticates."""

    proof: PalettePreviewProof
    cram_data: bytes
    indices_data: bytes
    preview_png: bytes

    def __post_init__(self) -> None:
        for name in ("cram_data", "indices_data", "preview_png"):
            value = getattr(self, name)
            if not isinstance(value, bytes):
                raise PalettePreviewError(f"{name} must be immutable bytes")
        self.verify()

    def verify(self) -> None:
        body = self.proof.body
        artifact_data = {
            "cram": self.cram_data,
            "indices": self.indices_data,
            "preview": self.preview_png,
        }
        for name, data in artifact_data.items():
            record = body["artifacts"][name]
            if record["bytes"] != len(data) or record["sha256"] != _sha256_bytes(data):
                raise PalettePreviewError(f"preview {name} artifact digest mismatch")

        palette_indices = body["palette_indices"]
        expected_cram = _cram_bytes(palette_indices)
        if self.cram_data != expected_cram:
            raise PalettePreviewError("CRAM bytes do not match proof palette indices")

        assignments = body["assignments"]
        for record in assignments:
            cropped = _decode_assignment_indices(self.indices_data, record)
            if _sha256_bytes(cropped) != record["cropped_indices_sha256"]:
                raise PalettePreviewError("assignment cropped-index digest mismatch")
            canonical_payload, _columns, _rows = _pack_tiled_indices(
                cropped,
                int(record["width"]),
                int(record["height"]),
            )
            offset = int(record["indices_offset"])
            length = int(record["indices_bytes"])
            if self.indices_data[offset:offset + length] != canonical_payload:
                raise PalettePreviewError(
                    "assignment tile payload is noncanonical or has nonzero padding"
                )
            histogram = [0] * 16
            for index in cropped:
                histogram[index] += 1
            if histogram != [item["pixels"] for item in record["index_histogram"]]:
                raise PalettePreviewError("assignment index histogram mismatch")

        contact = body["contact_sheet"]
        rendered = _render_contact_rgba(
            assignments,
            self.indices_data,
            self.cram_data,
            int(contact["width"]),
            int(contact["height"]),
        )
        if (
            len(rendered) != contact["raw_rgba_bytes"]
            or _sha256_bytes(rendered) != contact["raw_rgba_sha256"]
        ):
            raise PalettePreviewError("decoded target bytes do not match raw RGBA proof")
        png_width, png_height, png_rgba = _rgba_from_png(self.preview_png)
        if (
            png_width != contact["width"]
            or png_height != contact["height"]
            or png_rgba != rendered
        ):
            raise PalettePreviewError("PNG does not reconstruct the proved raw RGBA bytes")


def _require_proof_plan_binding(plan: PalettePlan, proof: PalettePreviewProof) -> None:
    body = proof.body
    bindings = body["bindings"]
    if bindings["plan_schema"] != plan.schema or bindings["plan_sha256"] != plan.digest:
        raise PalettePreviewError("palette preview proof does not match the plan digest")
    capability = plan.body["capability"]
    if bindings["selected_context_sha256"] != capability["selected_context_sha256"]:
        raise PalettePreviewError("palette preview proof capability digest mismatch")
    expected_sources = [item.to_dict() for item in _all_plan_sources(plan)]
    if list(bindings["sources"]) != expected_sources:
        raise PalettePreviewError("palette preview proof source bindings differ from the plan")
    target = body["target"]
    expected_target = {
        "target_id": capability["target_id"],
        "display_domain_id": capability["display_domain_id"],
        "mode_id": capability["mode_id"],
        "palette_format_id": capability["palette_format_id"],
    }
    if any(target[key] != value for key, value in expected_target.items()):
        raise PalettePreviewError("palette preview proof target differs from the plan")
    if _thaw_json(target["palette_access_groups"]) != _selected_access_groups(plan):
        raise PalettePreviewError("palette preview proof access groups differ from the plan")
    if _thaw_json(body["palette_indices"]) != _palette_index_records(plan):
        raise PalettePreviewError("palette preview proof colors differ from the plan")

    plan_assignments = plan.body["assignments"]
    analyses = plan.body["analyses"]["assets"]
    if len(body["assignments"]) != len(plan_assignments):
        raise PalettePreviewError("palette preview proof assignment count differs from plan")
    for proof_record, assignment, analysis in zip(
        body["assignments"], plan_assignments, analyses
    ):
        expected = {
            "assignment_id": assignment["assignment_id"],
            "source_id": assignment["source_id"],
            "scene_index": assignment["scene_index"],
            "slot_id": assignment["assigned_slot_id"],
            "palette_access_group_id": assignment["palette_access_group_id"],
            "width": analysis["width"],
            "height": analysis["height"],
        }
        slot = next(
            item
            for item in plan.body["slots"]
            if item["slot_id"] == assignment["assigned_slot_id"]
        )
        expected["bank_index"] = slot["bank_index"]
        if any(proof_record[key] != value for key, value in expected.items()):
            raise PalettePreviewError("palette preview assignment differs from the plan")
        expected_zero = (
            int(analysis["color"]["transparent_pixels"])
            + int(analysis["color"]["conventional_transparency_pixels"])
        )
        if proof_record["index_histogram"][0]["pixels"] != expected_zero:
            raise PalettePreviewError(
                "palette preview index-zero count differs from the plan analysis"
            )


def build_palette_preview_bundle(
    plan: PalettePlan,
    source_images: Mapping[str, bytes],
    *,
    limits: PalettePreviewLimits = _DEFAULT_LIMITS,
) -> PalettePreviewBundle:
    """Build a proof from exact system-profile and source-image byte bindings."""

    if not HAS_PILLOW:
        raise ImportError("Pillow is required for palette preview proofs")
    if plan.solver_status == "blocked":
        raise PalettePreviewError("a blocked palette plan cannot produce a preview proof")
    if plan.body["application"] != {
        "state": "not-applied",
        "approval_required": True,
        "indexed_preview_required": True,
    }:
        raise PalettePreviewError("palette plan application boundary is unsupported")
    assignments = plan.body["assignments"]
    if len(assignments) > limits.max_assignments:
        raise PalettePreviewError("palette preview exceeds the assignment limit")

    asset_sources = _asset_plan_sources(plan)
    expected_ids = {"system-profile", *(item.source_id for item in asset_sources)}
    if not isinstance(source_images, Mapping) or any(
        not isinstance(source_id, str) for source_id in source_images
    ):
        raise PalettePreviewError("source image binding IDs must be strings")
    if set(source_images) != expected_ids:
        missing = sorted(expected_ids - set(source_images))
        extra = sorted(set(source_images) - expected_ids)
        details = []
        if missing:
            details.append("missing: " + ", ".join(missing))
        if extra:
            details.append("extra: " + ", ".join(extra))
        raise PalettePreviewError(
            "source image bindings must exactly match the plan (" + "; ".join(details) + ")"
        )

    system_profile_data = source_images["system-profile"]
    if not isinstance(system_profile_data, bytes):
        raise PalettePreviewError("system profile binding must contain immutable bytes")
    transparent_rgb = _system_transparency_from_bytes(plan, system_profile_data)

    total_source_bytes = len(system_profile_data)
    if (
        len(system_profile_data) > limits.max_source_bytes
        or total_source_bytes > limits.max_total_source_bytes
    ):
        raise PalettePreviewError("system profile exceeds the preview byte limit")
    source_bytes: dict[str, bytes] = {}
    for fingerprint in asset_sources:
        data = source_images[fingerprint.source_id]
        if not isinstance(data, bytes):
            raise PalettePreviewError("source image bindings must contain immutable bytes")
        total_source_bytes += len(data)
        if len(data) > limits.max_source_bytes or total_source_bytes > limits.max_total_source_bytes:
            raise PalettePreviewError("source images exceed the preview byte limit")
        if len(data) != fingerprint.bytes or _sha256_bytes(data) != fingerprint.sha256:
            raise PalettePreviewError(
                f"source image {fingerprint.source_id!r} does not match its plan fingerprint"
            )
        source_bytes[fingerprint.source_id] = data

    dimensions: dict[str, tuple[int, int]] = {}
    total_source_pixels = 0
    for source_id, data in source_bytes.items():
        try:
            with Image.open(BytesIO(data)) as image:
                width, height = image.size
                if width <= 0 or height <= 0 or width * height > limits.max_source_pixels:
                    raise PalettePreviewError("source image exceeds the preview pixel limit")
        except PalettePreviewError:
            raise
        except (OSError, ValueError, Image.DecompressionBombError):
            raise PalettePreviewError(f"source image {source_id!r} cannot be decoded") from None
        total_source_pixels += width * height
        if total_source_pixels > limits.max_total_source_pixels:
            raise PalettePreviewError("source images exceed the total preview pixel limit")
        dimensions[source_id] = (width, height)

    analyses = {
        str(item["assignment_id"]): item for item in plan.body["analyses"]["assets"]
    }
    predicted_indices_bytes = 0
    contact_width = 1
    contact_height = 0
    for assignment in assignments:
        assignment_id = str(assignment["assignment_id"])
        source_id = str(assignment["source_id"])
        width, height = dimensions[source_id]
        analysis = analyses[assignment_id]
        if width != analysis["width"] or height != analysis["height"]:
            raise PalettePreviewError("source dimensions differ from the palette plan")
        predicted_indices_bytes += ((width + 7) // 8) * ((height + 7) // 8) * 32
        contact_width = max(contact_width, width)
        contact_height += height
    contact_height += max(0, len(assignments) - 1) * _GUTTER_PIXELS
    contact_height = max(1, contact_height)
    if predicted_indices_bytes > limits.max_indices_bytes:
        raise PalettePreviewError("packed preview indices exceed the byte limit")
    if contact_width * contact_height > limits.max_contact_pixels:
        raise PalettePreviewError("contact sheet exceeds the preview pixel limit")

    decoded: dict[str, tuple[int, int, bytes]] = {}
    for source_id, data in source_bytes.items():
        width, height = dimensions[source_id]
        try:
            with Image.open(BytesIO(data)) as image:
                image.load()
                rgba = image.convert("RGBA").tobytes()
        except (OSError, ValueError, Image.DecompressionBombError):
            raise PalettePreviewError(f"source image {source_id!r} cannot be decoded") from None
        decoded[source_id] = (width, height, rgba)

    palette_indices = _palette_index_records(plan)
    palette_lookup = _palette_lookup(palette_indices)
    cram_data = _cram_bytes(palette_indices)
    merges_by_slot = _merge_map(plan)
    slots = {str(item["slot_id"]): item for item in plan.body["slots"]}

    indices_output = bytearray()
    proof_assignments: list[dict[str, Any]] = []
    contact_y = 0
    for assignment in assignments:
        assignment_id = str(assignment["assignment_id"])
        source_id = str(assignment["source_id"])
        slot_id = str(assignment["assigned_slot_id"])
        width, height, rgba = decoded[source_id]
        analysis = analyses[assignment_id]
        if width != analysis["width"] or height != analysis["height"]:
            raise PalettePreviewError("source dimensions differ from the palette plan")
        lookup = palette_lookup[slot_id]
        merges = merges_by_slot[slot_id]
        cropped = bytearray(width * height)
        histogram = [0] * 16
        alpha_transparent = 0
        conventional_transparent = 0
        visible = 0
        for pixel_index in range(width * height):
            offset = pixel_index * 4
            red, green, blue, alpha = rgba[offset:offset + 4]
            color = (red, green, blue)
            if alpha < 128:
                index = 0
                alpha_transparent += 1
            elif color == transparent_rgb:
                index = 0
                conventional_transparent += 1
            else:
                snapped = snap_to_genesis_color(*color)
                proposed = _apply_merges(snapped, merges)
                try:
                    index = lookup[proposed]
                except KeyError:
                    raise PalettePreviewError(
                        f"assignment {assignment_id!r} maps to a color absent from its proposed palette"
                    ) from None
                visible += 1
            cropped[pixel_index] = index
            histogram[index] += 1
        color_stats = analysis["color"]
        if (
            alpha_transparent != color_stats["transparent_pixels"]
            or conventional_transparent
            != color_stats["conventional_transparency_pixels"]
            or visible != color_stats["visible_pixels"]
        ):
            raise PalettePreviewError("source transparency counts differ from the palette plan")

        packed, columns, rows = _pack_tiled_indices(cropped, width, height)
        offset = len(indices_output)
        indices_output.extend(packed)
        slot = slots[slot_id]
        proof_assignments.append(
            {
                "assignment_id": assignment_id,
                "source_id": source_id,
                "scene_index": int(assignment["scene_index"]),
                "slot_id": slot_id,
                "bank_index": int(slot["bank_index"]),
                "palette_access_group_id": str(
                    assignment["palette_access_group_id"]
                ),
                "width": width,
                "height": height,
                "padded_width": columns * 8,
                "padded_height": rows * 8,
                "tile_columns": columns,
                "tile_rows": rows,
                "indices_offset": offset,
                "indices_bytes": len(packed),
                "cropped_indices_sha256": _sha256_bytes(bytes(cropped)),
                "index_histogram": [
                    {"index": index, "pixels": count}
                    for index, count in enumerate(histogram)
                ],
                "contact_x": 0,
                "contact_y": contact_y,
            }
        )
        contact_y += height + _GUTTER_PIXELS

    indices_data = bytes(indices_output)
    if len(indices_data) > limits.max_indices_bytes:
        raise PalettePreviewError("packed preview indices exceed the byte limit")
    if len(indices_data) != predicted_indices_bytes:
        raise PalettePreviewError("packed preview index preflight changed during generation")
    raw_rgba = _render_contact_rgba(
        proof_assignments,
        indices_data,
        cram_data,
        contact_width,
        contact_height,
    )
    preview_png = _png_from_rgba(raw_rgba, contact_width, contact_height)
    if len(preview_png) > limits.max_preview_png_bytes:
        raise PalettePreviewError("contact-sheet PNG exceeds the preview byte limit")

    capability = plan.body["capability"]
    body = {
        "generator": {
            "name": "ardk",
            "component": "palette-preview-proof",
            "version": PALETTE_PREVIEW_GENERATOR_VERSION,
            "algorithm": PALETTE_PREVIEW_ALGORITHM,
            "reference_reuse": PALETTE_PREVIEW_REFERENCE_REUSE,
            "references": [dict(item) for item in _REFERENCE_RECORDS],
        },
        "bindings": {
            "plan_schema": plan.schema,
            "plan_sha256": plan.digest,
            "selected_context_sha256": capability["selected_context_sha256"],
            "sources": [item.to_dict() for item in _all_plan_sources(plan)],
        },
        "target": {
            "target_id": capability["target_id"],
            "display_domain_id": capability["display_domain_id"],
            "mode_id": capability["mode_id"],
            "palette_format_id": capability["palette_format_id"],
            "tile_format": "genesis_4bpp_packed",
            "tile_width": 8,
            "tile_height": 8,
            "bytes_per_tile": GENESIS_TILE_BYTES,
            "palette_banks": _GENESIS_PALETTE_BANKS,
            "colors_per_bank": _GENESIS_COLORS_PER_BANK,
            "cram_bytes": GENESIS_CRAM_BYTES,
            "transparent_index": _TRANSPARENT_INDEX,
            "palette_access_groups": _selected_access_groups(plan),
        },
        "palette_indices": palette_indices,
        "assignments": proof_assignments,
        "contact_sheet": {
            "layout": "vertical-scene-order-v1",
            "width": contact_width,
            "height": contact_height,
            "gutter_pixels": _GUTTER_PIXELS,
            "pixel_format": "rgba8888",
            "index_zero_rgba": [0, 0, 0, 0],
            "raw_rgba_bytes": len(raw_rgba),
            "raw_rgba_sha256": _sha256_bytes(raw_rgba),
        },
        "artifacts": {
            "cram": _artifact_record(
                suffix=CRAM_SUFFIX,
                format_id="genesis-cram-be16-4x16",
                data=cram_data,
            ),
            "indices": _artifact_record(
                suffix=INDICES_SUFFIX,
                format_id="genesis-4bpp-8x8-row-major-padded",
                data=indices_data,
            ),
            "preview": _artifact_record(
                suffix=PREVIEW_SUFFIX,
                format_id="png-rgba8",
                data=preview_png,
            ),
        },
        "application": {
            "state": "proof-only",
            "source_art_mutated": False,
            "approval_required_for_generation": False,
            "approval_included": False,
            "move_candidates_applied": False,
        },
    }
    proof = PalettePreviewProof(body)
    bundle = PalettePreviewBundle(proof, cram_data, indices_data, preview_png)
    _require_proof_plan_binding(plan, proof)
    return bundle


def _fingerprint_matches(path: Path, expected: Mapping[str, Any]) -> bool:
    try:
        data = path.read_bytes()
    except OSError:
        return False
    return len(data) == expected["bytes"] and _sha256_bytes(data) == expected["sha256"]


def _preview_palette_scene_with_inputs(
    plan: PalettePlan,
    system_profile_path: str | Path,
    art_direction_path: str | Path,
    scene_manifest_path: str | Path,
    *,
    project_root: str | Path | None = None,
    limits: PalettePreviewLimits = _DEFAULT_LIMITS,
) -> tuple[PalettePreviewBundle, tuple[Path, ...]]:
    """Rebuild the plan and retain protected paths for the CLI writer."""

    from .art_optimizer import ArtSceneManifest

    system_path = Path(system_profile_path).resolve()
    art_path = Path(art_direction_path).resolve()
    scene_path = Path(scene_manifest_path).resolve()
    rebuilt, protected_paths = _plan_palette_scene_with_inputs(
        system_path,
        art_path,
        scene_path,
        project_root=project_root,
    )
    if rebuilt.digest != plan.digest or rebuilt != plan:
        raise PalettePreviewError(
            "palette plan is stale for the supplied system, art, scene, or source inputs"
        )
    scene = ArtSceneManifest.load(scene_path)
    controls = plan.body["inputs"]
    if not all(
        _fingerprint_matches(path, controls[name])
        for path, name in (
            (system_path, "system_profile"),
            (art_path, "art_direction_profile"),
            (scene_path, "scene_manifest"),
        )
    ):
        raise PalettePreviewError("a palette preview control input changed after replanning")
    visible_assets = scene.visible_assets
    if len(visible_assets) != len(plan.body["assignments"]):
        raise PalettePreviewError("scene visible assets differ from the palette plan")
    source_paths: dict[str, Path] = {}
    for assignment, asset in zip(plan.body["assignments"], visible_assets):
        source_id = str(assignment["source_id"])
        path = Path(asset.path).resolve()
        existing = source_paths.get(source_id)
        if existing is not None and not _same_file_or_path(existing, path):
            raise PalettePreviewError("one plan source ID resolves to multiple files")
        source_paths[source_id] = path
    system_fingerprint = SourceFingerprint.from_dict(controls["system_profile"])
    asset_fingerprints = _asset_plan_sources(plan)
    expected_input_bytes = system_fingerprint.bytes + sum(
        item.bytes for item in asset_fingerprints
    )
    if (
        expected_input_bytes > limits.max_total_source_bytes
        or system_fingerprint.bytes > limits.max_source_bytes
        or any(item.bytes > limits.max_source_bytes for item in asset_fingerprints)
    ):
        raise PalettePreviewError("palette preview inputs exceed the byte limit")
    if set(source_paths) != {item.source_id for item in asset_fingerprints}:
        raise PalettePreviewError("scene sources differ from the palette plan")

    total_read = 0

    def read_fingerprinted(
        path: Path,
        fingerprint: SourceFingerprint,
        field: str,
    ) -> bytes:
        nonlocal total_read
        data = _read_bounded_file(path, fingerprint.bytes, field)
        total_read += len(data)
        if total_read > limits.max_total_source_bytes:
            raise PalettePreviewError("palette preview inputs exceed the byte limit")
        if len(data) != fingerprint.bytes or _sha256_bytes(data) != fingerprint.sha256:
            raise PalettePreviewError(
                f"{field} changed after the palette plan was rebuilt"
            )
        return data

    source_images = {
        "system-profile": read_fingerprinted(
            system_path,
            system_fingerprint,
            "system profile",
        )
    }
    for fingerprint in asset_fingerprints:
        source_images[fingerprint.source_id] = read_fingerprinted(
            source_paths[fingerprint.source_id],
            fingerprint,
            "palette preview source image",
        )
    bundle = build_palette_preview_bundle(
        plan,
        source_images,
        limits=limits,
    )
    return bundle, (*protected_paths, *source_paths.values())


def preview_palette_scene(
    plan: PalettePlan,
    system_profile_path: str | Path,
    art_direction_path: str | Path,
    scene_manifest_path: str | Path,
    *,
    project_root: str | Path | None = None,
    limits: PalettePreviewLimits = _DEFAULT_LIMITS,
) -> PalettePreviewBundle:
    """Rebuild a plan from its original inputs and generate its proof bundle."""

    bundle, _protected = _preview_palette_scene_with_inputs(
        plan,
        system_profile_path,
        art_direction_path,
        scene_manifest_path,
        project_root=project_root,
        limits=limits,
    )
    return bundle


def _bundle_paths(output_prefix: str | Path) -> dict[str, Path]:
    prefix = Path(output_prefix)
    if not prefix.name:
        raise PalettePreviewError("palette preview output prefix must have a filename")
    return {
        "proof": Path(f"{prefix}{PROOF_SUFFIX}"),
        "cram": Path(f"{prefix}{CRAM_SUFFIX}"),
        "indices": Path(f"{prefix}{INDICES_SUFFIX}"),
        "preview": Path(f"{prefix}{PREVIEW_SUFFIX}"),
    }


def write_palette_preview_bundle(
    bundle: PalettePreviewBundle,
    output_prefix: str | Path,
    *,
    overwrite: bool = False,
    protected_paths: Sequence[str | Path] = (),
) -> dict[str, Path]:
    """Preflight and install four artifacts with best-effort rollback."""

    bundle.verify()
    paths = _bundle_paths(output_prefix)
    protected = tuple(Path(item) for item in protected_paths)
    if len(set(paths.values())) != len(paths):
        raise PalettePreviewError("palette preview output paths must be unique")
    for output in paths.values():
        if any(_same_file_or_path(output, item) for item in protected):
            raise PalettePreviewError("palette preview output must not replace a plan input")
    if any(path.is_dir() for path in paths.values()):
        raise PalettePreviewError("palette preview output path cannot be a directory")
    collisions = [
        path for path in paths.values() if path.exists() or path.is_symlink()
    ]
    if collisions and not overwrite:
        raise PalettePreviewError(
            "palette preview output already exists; pass an explicit overwrite option"
        )
    parents = {path.parent for path in paths.values()}
    if len(parents) != 1:
        raise PalettePreviewError("palette preview artifacts must share one directory")
    parent = next(iter(parents))
    payloads = {
        "proof": bundle.proof.to_json().encode("ascii"),
        "cram": bundle.cram_data,
        "indices": bundle.indices_data,
        "preview": bundle.preview_png,
    }
    temporary: dict[str, Path] = {}
    backups: dict[Path, Path] = {}
    installed: list[Path] = []
    completed = False
    try:
        parent.mkdir(parents=True, exist_ok=True)
        for name, data in payloads.items():
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=parent,
                prefix=f".{paths[name].name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
                temporary[name] = Path(handle.name)
        if overwrite:
            for name in ("cram", "indices", "preview", "proof"):
                output = paths[name]
                if output.exists() or output.is_symlink():
                    with tempfile.NamedTemporaryFile(
                        mode="wb",
                        dir=parent,
                        prefix=f".{output.name}.",
                        suffix=".backup",
                        delete=False,
                    ) as handle:
                        backup = Path(handle.name)
                    os.replace(output, backup)
                    backups[output] = backup
        for name in ("cram", "indices", "preview", "proof"):
            if overwrite:
                os.replace(temporary[name], paths[name])
                installed.append(paths[name])
                del temporary[name]
            else:
                try:
                    os.link(temporary[name], paths[name])
                except FileExistsError:
                    raise PalettePreviewError(
                        "palette preview output appeared during bundle write"
                    ) from None
                installed.append(paths[name])
                temporary[name].unlink(missing_ok=True)
                del temporary[name]
        completed = True
    except PalettePreviewError:
        for path in installed:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        for output, backup in reversed(tuple(backups.items())):
            try:
                os.replace(backup, output)
                del backups[output]
            except OSError:
                pass
        raise
    except OSError:
        for path in installed:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        for output, backup in reversed(tuple(backups.items())):
            try:
                os.replace(backup, output)
                del backups[output]
            except OSError:
                pass
        raise PalettePreviewError("unable to write palette preview bundle") from None
    finally:
        for path in temporary.values():
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        if completed:
            for backup in backups.values():
                try:
                    backup.unlink(missing_ok=True)
                except OSError:
                    pass
    return paths


def load_palette_preview_proof(path: str | Path) -> PalettePreviewProof:
    return PalettePreviewProof.load(path)


def load_palette_preview_bundle(path: str | Path) -> PalettePreviewBundle:
    proof_path = Path(path)
    if not str(proof_path).endswith(PROOF_SUFFIX):
        raise PalettePreviewError(
            f"palette preview proof filename must end in {PROOF_SUFFIX}"
        )
    prefix = Path(str(proof_path)[: -len(PROOF_SUFFIX)])
    paths = _bundle_paths(prefix)
    proof = PalettePreviewProof.load(paths["proof"])
    cram_data = _read_bounded_file(
        paths["cram"], GENESIS_CRAM_BYTES, "palette preview CRAM artifact"
    )
    indices_data = _read_bounded_file(
        paths["indices"],
        _DEFAULT_LIMITS.max_indices_bytes,
        "palette preview index artifact",
    )
    preview_png = _read_bounded_file(
        paths["preview"],
        _DEFAULT_LIMITS.max_preview_png_bytes,
        "palette preview PNG artifact",
    )
    return PalettePreviewBundle(proof, cram_data, indices_data, preview_png)


def require_palette_preview_proof(
    plan: PalettePlan,
    bundle: PalettePreviewBundle | None,
    source_images: Mapping[str, bytes],
) -> None:
    """Require exact source replay plus an artifact bundle bound to the plan."""

    if bundle is None:
        raise PalettePreviewError("palette plan has no indexed preview proof")
    plan.capability.validate_active_registry()
    bundle.verify()
    _require_proof_plan_binding(plan, bundle.proof)
    expected = build_palette_preview_bundle(plan, source_images)
    if bundle != expected:
        raise PalettePreviewError(
            "palette preview bundle does not match deterministic source replay"
        )


def require_approved_palette_preview(
    plan: PalettePlan,
    approval: PalettePlanApproval | None,
    bundle: PalettePreviewBundle | None,
    source_images: Mapping[str, bytes],
) -> None:
    """Enforce approval plus a source-replayed, byte-verified preview proof."""

    require_approved_plan(plan, approval)
    require_palette_preview_proof(plan, bundle, source_images)


def require_approved_palette_preview_scene(
    plan: PalettePlan,
    approval: PalettePlanApproval | None,
    bundle: PalettePreviewBundle | None,
    system_profile_path: str | Path,
    art_direction_path: str | Path,
    scene_manifest_path: str | Path,
    *,
    project_root: str | Path | None = None,
    limits: PalettePreviewLimits = _DEFAULT_LIMITS,
) -> None:
    """Apply the strong gate while resolving the original scene inputs."""

    require_approved_plan(plan, approval)
    if bundle is None:
        raise PalettePreviewError("palette plan has no indexed preview proof")
    expected = preview_palette_scene(
        plan,
        system_profile_path,
        art_direction_path,
        scene_manifest_path,
        project_root=project_root,
        limits=limits,
    )
    if bundle != expected:
        raise PalettePreviewError(
            "palette preview bundle does not match deterministic scene replay"
        )


__all__ = [
    "PALETTE_PREVIEW_PROOF_SCHEMA",
    "PALETTE_PREVIEW_GENERATOR_VERSION",
    "PALETTE_PREVIEW_ALGORITHM",
    "PalettePreviewError",
    "PalettePreviewLimits",
    "PalettePreviewProof",
    "PalettePreviewBundle",
    "build_palette_preview_bundle",
    "preview_palette_scene",
    "write_palette_preview_bundle",
    "load_palette_preview_proof",
    "load_palette_preview_bundle",
    "require_palette_preview_proof",
    "require_approved_palette_preview",
    "require_approved_palette_preview_scene",
]
