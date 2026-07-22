"""Compact one proved palette-preview assignment into a Genesis plane-map fragment.

The input is already-target-native ARDK data: 32-byte packed Genesis tiles from
one :class:`~pipeline.palette_preview.PalettePreviewProof` assignment.  This
module verifies that binding, keeps the first row-major spelling of each tile,
and reuses exact, horizontal, vertical, then H+V matches in that deterministic
order. The resulting tile payload and tightly packed rectangular map require a
row-stride-aware VDP upload when the hardware plane is wider than the fragment;
metadata is deliberately free of timestamps and filesystem paths.

Reference/reuse record
----------------------
This is an internal direct reuse of ARDK's MIT-licensed Genesis helpers:
``genesis_export.find_tile_match`` (including its packed-tile flip functions)
and ``snes_genesis_scene.genesis_name_word``.  No external source is copied.
Plane geometries and rectangular row/stride behavior were checked facts-only
against MIT-licensed SGDK commit
``9c26b394f100744814863e44ecf8ec065aafb279`` in ``inc/vdp.h``,
``src/vdp.c``, ``inc/vdp_tile.h``, and ``src/vdp_tile.c``. The preview proof
records ARDK's other pinned SGDK and SuperFamiconv pattern-only references.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Mapping

if __package__.startswith("tools."):
    from ..configs.console_registry import (
        ConsoleRegistryError,
        PlaneMapCapabilities,
        get_plane_map_capabilities,
    )
else:
    from configs.console_registry import (
        ConsoleRegistryError,
        PlaneMapCapabilities,
        get_plane_map_capabilities,
    )

from .genesis_export import find_tile_match, flip_tile_h, flip_tile_v
from .palette_preview import PalettePreviewBundle, PalettePreviewError, PalettePreviewProof
from .snes_genesis_scene import GENESIS_TILE_BYTES, decode_genesis_tile, genesis_name_word


GENESIS_PLANE_COMPACTION_SCHEMA = "ardk.genesis-plane-compaction.v1"
GENESIS_PLANE_COMPACTOR_VERSION = "1.0.0"
GENESIS_PLANE_COMPACTION_ALGORITHM = "genesis-vdp-first-seen-exact-h-v-hv-v1"

GENESIS_PLANE_TILES_SUFFIX = ".plane-tiles.bin"
GENESIS_PLANE_MAP_SUFFIX = ".plane-map.bin"
GENESIS_PLANE_METADATA_SUFFIX = ".plane-compaction.json"

_MAX_VDP_TILE_INDEX = 0x7FF


GenesisPlaneError = PalettePreviewError


def _genesis_plane_map_capabilities() -> PlaneMapCapabilities:
    try:
        return get_plane_map_capabilities("genesis", "genesis.vdp")
    except ConsoleRegistryError as error:
        raise GenesisPlaneError(
            f"canonical Genesis plane-map capabilities are invalid: {error}"
        ) from None


def _sha256_bytes(data: bytes) -> str:
    return sha256(data).hexdigest()


def _integer(value: Any, field: str, minimum: int, maximum: int) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or value < minimum
        or value > maximum
    ):
        raise GenesisPlaneError(
            f"{field} must be an integer from {minimum} through {maximum}"
        )
    return value


def _boolean(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise GenesisPlaneError(f"{field} must be a Boolean")
    return value


def _digest(value: Any, field: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise GenesisPlaneError(f"{field} must be a lowercase SHA-256 digest")
    return value


@dataclass(frozen=True)
class GenesisPlaneCompactionStats:
    """Deterministic match counts for one row-major assignment."""

    total_tiles: int
    unique_tiles: int
    exact_matches: int
    h_flip_matches: int
    v_flip_matches: int
    hv_flip_matches: int

    def __post_init__(self) -> None:
        max_plane_cells = _genesis_plane_map_capabilities().max_cells
        _integer(self.total_tiles, "stats.total_tiles", 0, max_plane_cells)
        _integer(
            self.unique_tiles,
            "stats.unique_tiles",
            0,
            _MAX_VDP_TILE_INDEX + 1,
        )
        for field in (
            "exact_matches",
            "h_flip_matches",
            "v_flip_matches",
            "hv_flip_matches",
        ):
            _integer(getattr(self, field), f"stats.{field}", 0, max_plane_cells)
        if self.total_tiles <= 0 or self.unique_tiles <= 0:
            raise GenesisPlaneError("plane compaction must contain at least one tile")
        matches = (
            self.exact_matches
            + self.h_flip_matches
            + self.v_flip_matches
            + self.hv_flip_matches
        )
        if self.unique_tiles + matches != self.total_tiles:
            raise GenesisPlaneError("plane compaction statistics are inconsistent")

    def to_dict(self) -> dict[str, int]:
        return {
            "total_tiles": self.total_tiles,
            "unique_tiles": self.unique_tiles,
            "exact_matches": self.exact_matches,
            "h_flip_matches": self.h_flip_matches,
            "v_flip_matches": self.v_flip_matches,
            "hv_flip_matches": self.hv_flip_matches,
            "saved_tiles": self.total_tiles - self.unique_tiles,
        }


@dataclass(frozen=True)
class GenesisPlaneCompaction:
    """Pure target bytes plus a deterministic proof-derived manifest."""

    proof_sha256: str
    assignment_id: str
    assignment_cropped_indices_sha256: str
    source_tiled_indices_sha256: str
    source_tiled_indices_bytes: int
    width: int
    height: int
    tile_columns: int
    tile_rows: int
    source_palette_bank: int
    palette_bank: int
    base_tile: int
    priority: bool
    tile_data: bytes
    name_table: bytes
    stats: GenesisPlaneCompactionStats

    def __post_init__(self) -> None:
        plane_capabilities = _genesis_plane_map_capabilities()
        _digest(self.proof_sha256, "proof_sha256")
        _digest(
            self.assignment_cropped_indices_sha256,
            "assignment_cropped_indices_sha256",
        )
        _digest(self.source_tiled_indices_sha256, "source_tiled_indices_sha256")
        if not isinstance(self.assignment_id, str) or not self.assignment_id:
            raise GenesisPlaneError("assignment_id must be a non-empty string")
        _integer(self.width, "width", 1, 1 << 20)
        _integer(self.height, "height", 1, 1 << 20)
        _integer(
            self.tile_columns,
            "tile_columns",
            1,
            max(columns for columns, _rows in plane_capabilities.legal_cell_geometries),
        )
        _integer(
            self.tile_rows,
            "tile_rows",
            1,
            max(rows for _columns, rows in plane_capabilities.legal_cell_geometries),
        )
        try:
            plane_capabilities.fragment_layout(self.tile_columns, self.tile_rows)
        except ConsoleRegistryError as error:
            raise GenesisPlaneError(str(error)) from None
        _integer(
            self.source_tiled_indices_bytes,
            "source_tiled_indices_bytes",
            GENESIS_TILE_BYTES,
            64 * 1024 * 1024,
        )
        _integer(self.source_palette_bank, "source_palette_bank", 0, 3)
        _integer(self.palette_bank, "palette_bank", 0, 3)
        _integer(self.base_tile, "base_tile", 0, _MAX_VDP_TILE_INDEX)
        _boolean(self.priority, "priority")
        if not isinstance(self.tile_data, bytes) or not isinstance(self.name_table, bytes):
            raise GenesisPlaneError("plane artifacts must be immutable bytes")
        if self.tile_columns != (self.width + 7) // 8:
            raise GenesisPlaneError("tile_columns does not match width")
        if self.tile_rows != (self.height + 7) // 8:
            raise GenesisPlaneError("tile_rows does not match height")
        if self.stats.total_tiles != self.tile_columns * self.tile_rows:
            raise GenesisPlaneError("tile statistics do not match plane geometry")
        if self.source_tiled_indices_bytes != self.stats.total_tiles * GENESIS_TILE_BYTES:
            raise GenesisPlaneError("source tile payload length is inconsistent")
        if len(self.tile_data) != self.stats.unique_tiles * GENESIS_TILE_BYTES:
            raise GenesisPlaneError("unique tile payload length is inconsistent")
        if len(self.name_table) != (
            self.stats.total_tiles * plane_capabilities.name_word_bytes
        ):
            raise GenesisPlaneError("name-table payload length is inconsistent")
        if self.base_tile + self.stats.unique_tiles - 1 > _MAX_VDP_TILE_INDEX:
            raise GenesisPlaneError("unique tiles exceed the Genesis VDP tile-index range")
        tiles = [
            self.tile_data[offset:offset + GENESIS_TILE_BYTES]
            for offset in range(0, len(self.tile_data), GENESIS_TILE_BYTES)
        ]
        reconstructed = bytearray(self.width * self.height)
        reconstructed_tiled = bytearray()
        word_bytes = plane_capabilities.name_word_bytes
        for offset in range(0, len(self.name_table), word_bytes):
            word = int.from_bytes(
                self.name_table[offset:offset + word_bytes],
                plane_capabilities.name_word_byte_order,
            )
            if bool(word & 0x8000) != self.priority:
                raise GenesisPlaneError("name-table priority differs from placement metadata")
            if ((word >> 13) & 3) != self.palette_bank:
                raise GenesisPlaneError("name-table palette differs from placement metadata")
            tile_index = word & _MAX_VDP_TILE_INDEX
            if not self.base_tile <= tile_index < self.base_tile + self.stats.unique_tiles:
                raise GenesisPlaneError("name-table tile index is outside the compacted bank")
            tile = tiles[tile_index - self.base_tile]
            cell = offset // 2
            tile_x = cell % self.tile_columns
            tile_y = cell // self.tile_columns
            h_flip = bool(word & 0x0800)
            v_flip = bool(word & 0x1000)
            if h_flip:
                tile = flip_tile_h(tile)
            if v_flip:
                tile = flip_tile_v(tile)
            reconstructed_tiled.extend(tile)
            pattern = decode_genesis_tile(tile)
            for y in range(8):
                target_y = tile_y * 8 + y
                if target_y >= self.height:
                    continue
                for x in range(8):
                    target_x = tile_x * 8 + x
                    if target_x >= self.width:
                        continue
                    reconstructed[target_y * self.width + target_x] = pattern[y * 8 + x]
        if _sha256_bytes(bytes(reconstructed)) != self.assignment_cropped_indices_sha256:
            raise GenesisPlaneError(
                "compacted plane does not reconstruct the proved assignment indices"
            )
        if _sha256_bytes(bytes(reconstructed_tiled)) != self.source_tiled_indices_sha256:
            raise GenesisPlaneError(
                "compacted plane does not reconstruct the proved tiled indices"
            )

    @property
    def metadata(self) -> Mapping[str, Any]:
        """Return canonical, path-free metadata for the two target artifacts."""

        plane_capabilities = _genesis_plane_map_capabilities()
        layout = plane_capabilities.fragment_layout(self.tile_columns, self.tile_rows)
        byte_order_abbreviation = (
            "be" if plane_capabilities.name_word_byte_order == "big" else "le"
        )
        name_table_format = (
            "genesis-plane-name-word-"
            f"{byte_order_abbreviation}{plane_capabilities.name_word_bits}"
            "-row-major-fragment"
        )
        return {
            "schema": GENESIS_PLANE_COMPACTION_SCHEMA,
            "generator": {
                "name": "ardk",
                "component": "genesis-plane-compactor",
                "version": GENESIS_PLANE_COMPACTOR_VERSION,
                "algorithm": GENESIS_PLANE_COMPACTION_ALGORITHM,
                "reference_reuse": "internal-direct-reuse",
            },
            "binding": {
                "preview_proof_sha256": self.proof_sha256,
                "assignment_id": self.assignment_id,
                "assignment_cropped_indices_sha256": (
                    self.assignment_cropped_indices_sha256
                ),
                "source_tiled_indices_sha256": self.source_tiled_indices_sha256,
                "source_tiled_indices_bytes": self.source_tiled_indices_bytes,
            },
            "target": {
                "display_domain_id": "genesis.vdp",
                "tile_format": "genesis-4bpp-packed-8x8-row-major",
                "name_table_format": name_table_format,
                "name_word_encoding": plane_capabilities.name_word_encoding,
                "name_word_bits": plane_capabilities.name_word_bits,
                "name_word_byte_order": plane_capabilities.name_word_byte_order,
                "tile_width": 8,
                "tile_height": 8,
                "bytes_per_tile": GENESIS_TILE_BYTES,
                "storage": plane_capabilities.fragment_storage,
                "upload_contract": plane_capabilities.fragment_upload_contract,
                "legal_plane_cell_geometries": [
                    list(geometry)
                    for geometry in plane_capabilities.legal_cell_geometries
                ],
                "max_plane_cells": plane_capabilities.max_cells,
            },
            "geometry": {
                "width": self.width,
                "height": self.height,
                "tile_columns": self.tile_columns,
                "tile_rows": self.tile_rows,
                "selected_plane_columns": layout.plane_columns,
                "selected_plane_rows": layout.plane_rows,
                "source_row_stride_bytes": layout.source_row_stride_bytes,
                "destination_row_stride_bytes": layout.destination_row_stride_bytes,
                "row_copy_bytes": layout.row_copy_bytes,
                "requires_row_stride_copy": layout.requires_row_stride_copy,
            },
            "placement": {
                "source_palette_bank": self.source_palette_bank,
                "palette_bank": self.palette_bank,
                "base_tile": self.base_tile,
                "priority": self.priority,
            },
            "stats": self.stats.to_dict(),
            "artifacts": {
                "tiles": {
                    "format": "genesis-4bpp-packed-8x8-row-major",
                    "bytes": len(self.tile_data),
                    "sha256": _sha256_bytes(self.tile_data),
                },
                "name_table": {
                    "format": name_table_format,
                    "bytes": len(self.name_table),
                    "sha256": _sha256_bytes(self.name_table),
                },
            },
        }

    def to_json(self) -> str:
        """Return deterministic ASCII JSON with one trailing newline."""

        return json.dumps(
            self.metadata,
            ensure_ascii=True,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ) + "\n"


def _verified_assignment_tiles(
    proof: PalettePreviewProof,
    tiled_indices: bytes,
) -> tuple[Mapping[str, Any], list[bytes]]:
    if not isinstance(proof, PalettePreviewProof):
        raise GenesisPlaneError("proof must be a PalettePreviewProof")
    if not isinstance(tiled_indices, bytes):
        raise GenesisPlaneError("tiled indices must be immutable bytes")
    artifact = proof.body["artifacts"]["indices"]
    if (
        len(tiled_indices) != artifact["bytes"]
        or _sha256_bytes(tiled_indices) != artifact["sha256"]
    ):
        raise GenesisPlaneError("preview indices artifact digest mismatch")
    assignments = proof.body["assignments"]
    if len(assignments) != 1:
        raise GenesisPlaneError("Genesis plane compaction requires exactly one assignment")
    assignment = assignments[0]
    offset = int(assignment["indices_offset"])
    length = int(assignment["indices_bytes"])
    payload = tiled_indices[offset:offset + length]
    columns = int(assignment["tile_columns"])
    rows = int(assignment["tile_rows"])
    if len(payload) != length or length != columns * rows * GENESIS_TILE_BYTES:
        raise GenesisPlaneError("assignment tile payload length is inconsistent")

    width = int(assignment["width"])
    height = int(assignment["height"])
    cropped = bytearray(width * height)
    histogram = [0] * 16
    tiles: list[bytes] = []
    tile_offset = 0
    for tile_y in range(rows):
        for tile_x in range(columns):
            tile = payload[tile_offset:tile_offset + GENESIS_TILE_BYTES]
            tile_offset += GENESIS_TILE_BYTES
            pixels = decode_genesis_tile(tile)
            tiles.append(tile)
            for y in range(8):
                source_y = tile_y * 8 + y
                for x in range(8):
                    source_x = tile_x * 8 + x
                    index = int(pixels[y * 8 + x])
                    if source_x < width and source_y < height:
                        cropped[source_y * width + source_x] = index
                        histogram[index] += 1
                    elif index != 0:
                        raise GenesisPlaneError("assignment has nonzero pixels in tile padding")
    if tile_offset != len(payload):
        raise GenesisPlaneError("assignment tile payload has trailing bytes")
    if _sha256_bytes(bytes(cropped)) != assignment["cropped_indices_sha256"]:
        raise GenesisPlaneError("assignment cropped-index digest mismatch")
    expected_histogram = [int(item["pixels"]) for item in assignment["index_histogram"]]
    if histogram != expected_histogram:
        raise GenesisPlaneError("assignment index histogram mismatch")
    return assignment, tiles


def compact_palette_preview_assignment(
    proof: PalettePreviewProof,
    tiled_indices: bytes,
    *,
    base_tile: int = 0,
    palette_bank: int | None = None,
    priority: bool = False,
) -> GenesisPlaneCompaction:
    """Verify and compact the sole assignment in ``proof``.

    ``palette_bank`` defaults to the assignment's proved CRAM bank.  An
    explicit different bank is allowed for workflows that copy that 16-color
    bank to another CRAM slot; the remap is recorded in metadata.
    """

    base_tile = _integer(base_tile, "base_tile", 0, _MAX_VDP_TILE_INDEX)
    priority = _boolean(priority, "priority")
    assignment, tiles = _verified_assignment_tiles(proof, tiled_indices)
    source_palette_bank = _integer(
        assignment["bank_index"], "assignment bank_index", 0, 3
    )
    output_palette_bank = (
        source_palette_bank
        if palette_bank is None
        else _integer(palette_bank, "palette_bank", 0, 3)
    )

    unique_tiles: list[bytes] = []
    tile_lookup: dict[bytes, int] = {}
    name_words: list[int] = []
    exact_matches = 0
    h_flip_matches = 0
    v_flip_matches = 0
    hv_flip_matches = 0

    for tile in tiles:
        match = find_tile_match(
            tile,
            unique_tiles,
            tile_lookup=tile_lookup,
            check_mirrors=True,
        )
        if match is None:
            local_index = len(unique_tiles)
            if base_tile + local_index > _MAX_VDP_TILE_INDEX:
                raise GenesisPlaneError(
                    "unique tiles exceed the Genesis VDP tile-index range"
                )
            unique_tiles.append(tile)
            tile_lookup[tile] = local_index
            h_flip = False
            v_flip = False
        else:
            local_index = match.index
            h_flip = match.h_flip
            v_flip = match.v_flip
            if h_flip and v_flip:
                hv_flip_matches += 1
            elif h_flip:
                h_flip_matches += 1
            elif v_flip:
                v_flip_matches += 1
            else:
                exact_matches += 1
        name_words.append(
            genesis_name_word(
                base_tile + local_index,
                palette=output_palette_bank,
                priority=priority,
                h_flip=h_flip,
                v_flip=v_flip,
            )
        )

    stats = GenesisPlaneCompactionStats(
        total_tiles=len(tiles),
        unique_tiles=len(unique_tiles),
        exact_matches=exact_matches,
        h_flip_matches=h_flip_matches,
        v_flip_matches=v_flip_matches,
        hv_flip_matches=hv_flip_matches,
    )
    payload = tiled_indices[
        int(assignment["indices_offset"]):
        int(assignment["indices_offset"]) + int(assignment["indices_bytes"])
    ]
    plane_capabilities = _genesis_plane_map_capabilities()
    return GenesisPlaneCompaction(
        proof_sha256=proof.digest,
        assignment_id=str(assignment["assignment_id"]),
        assignment_cropped_indices_sha256=str(
            assignment["cropped_indices_sha256"]
        ),
        source_tiled_indices_sha256=_sha256_bytes(payload),
        source_tiled_indices_bytes=len(payload),
        width=int(assignment["width"]),
        height=int(assignment["height"]),
        tile_columns=int(assignment["tile_columns"]),
        tile_rows=int(assignment["tile_rows"]),
        source_palette_bank=source_palette_bank,
        palette_bank=output_palette_bank,
        base_tile=base_tile,
        priority=priority,
        tile_data=b"".join(unique_tiles),
        name_table=b"".join(
            word.to_bytes(
                plane_capabilities.name_word_bytes,
                plane_capabilities.name_word_byte_order,
            )
            for word in name_words
        ),
        stats=stats,
    )


def compact_palette_preview_bundle(
    bundle: PalettePreviewBundle,
    *,
    base_tile: int = 0,
    palette_bank: int | None = None,
    priority: bool = False,
) -> GenesisPlaneCompaction:
    """Verify the complete preview bundle, then compact its sole assignment."""

    if not isinstance(bundle, PalettePreviewBundle):
        raise GenesisPlaneError("bundle must be a PalettePreviewBundle")
    bundle.verify()
    return compact_palette_preview_assignment(
        bundle.proof,
        bundle.indices_data,
        base_tile=base_tile,
        palette_bank=palette_bank,
        priority=priority,
    )


def _output_paths(output_prefix: str | Path) -> dict[str, Path]:
    prefix = Path(output_prefix)
    if not prefix.name:
        raise GenesisPlaneError("plane output prefix must have a filename")
    return {
        "tiles": Path(f"{prefix}{GENESIS_PLANE_TILES_SUFFIX}"),
        "name_table": Path(f"{prefix}{GENESIS_PLANE_MAP_SUFFIX}"),
        "metadata": Path(f"{prefix}{GENESIS_PLANE_METADATA_SUFFIX}"),
    }


def write_genesis_plane_compaction(
    result: GenesisPlaneCompaction,
    output_prefix: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Path]:
    """Atomically stage deterministic artifacts and refuse overwrite by default."""

    if not isinstance(result, GenesisPlaneCompaction):
        raise GenesisPlaneError("result must be a GenesisPlaneCompaction")
    # Re-run immutable result validation before creating output directories.
    result.__post_init__()
    paths = _output_paths(output_prefix)
    if len(set(paths.values())) != len(paths):
        raise GenesisPlaneError("plane output paths must be unique")
    if any(path.is_dir() for path in paths.values()):
        raise GenesisPlaneError("plane output path cannot be a directory")
    if not overwrite and any(path.exists() or path.is_symlink() for path in paths.values()):
        raise GenesisPlaneError(
            "plane output already exists; pass an explicit overwrite option"
        )
    parents = {path.parent for path in paths.values()}
    if len(parents) != 1:
        raise GenesisPlaneError("plane artifacts must share one directory")
    parent = next(iter(parents))
    payloads = {
        "tiles": result.tile_data,
        "name_table": result.name_table,
        "metadata": result.to_json().encode("ascii"),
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
            for name in ("tiles", "name_table", "metadata"):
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
        for name in ("tiles", "name_table", "metadata"):
            if overwrite:
                os.replace(temporary[name], paths[name])
            else:
                try:
                    os.link(temporary[name], paths[name])
                except FileExistsError:
                    raise GenesisPlaneError(
                        "plane output appeared during bundle write"
                    ) from None
                temporary[name].unlink(missing_ok=True)
            installed.append(paths[name])
            del temporary[name]
        completed = True
    except GenesisPlaneError:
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
        raise GenesisPlaneError("unable to write plane compaction") from None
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


__all__ = [
    "GENESIS_PLANE_COMPACTION_SCHEMA",
    "GENESIS_PLANE_COMPACTOR_VERSION",
    "GENESIS_PLANE_COMPACTION_ALGORITHM",
    "GENESIS_PLANE_TILES_SUFFIX",
    "GENESIS_PLANE_MAP_SUFFIX",
    "GENESIS_PLANE_METADATA_SUFFIX",
    "GenesisPlaneError",
    "GenesisPlaneCompactionStats",
    "GenesisPlaneCompaction",
    "compact_palette_preview_assignment",
    "compact_palette_preview_bundle",
    "write_genesis_plane_compaction",
]
