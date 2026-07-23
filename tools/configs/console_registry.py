"""Versioned, workflow-neutral console capability registry.

Hardware envelopes live in ``profiles/capabilities/console_registry.v1.json``.
This module loads that data, validates identity/domain boundaries, and composes
base consoles with add-ons without flattening distinct display hardware.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re
import sys
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Sequence


SCHEMA_ID = "ardk.console-registry.v1"
TARGET_SCHEMA_ID = "ardk.console-target.v1"
DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parents[2]
    / "profiles"
    / "capabilities"
    / "console_registry.v1.json"
)
_ID_RE = re.compile(r"^[a-z0-9]+(?:[._+][a-z0-9]+)*$")
_SOURCE_ID_RE = re.compile(r"^[a-z0-9]+(?:[-._][a-z0-9]+)*$")
_TOKEN_SEPARATOR_RE = re.compile(r"[\s_-]+")


# ARDK historically supports both ``configs.*`` (when ``tools/`` is placed on
# sys.path) and ``tools.configs.*`` imports. Keep this stateful module singular
# so cached registries, target instances, exception classes, and isinstance()
# checks do not split by import spelling inside one process.
_THIS_MODULE = sys.modules[__name__]
if __name__ == "configs.console_registry":
    sys.modules.setdefault("tools.configs.console_registry", _THIS_MODULE)
elif __name__ == "tools.configs.console_registry":
    sys.modules.setdefault("configs.console_registry", _THIS_MODULE)


class ConsoleRegistryError(ValueError):
    """Base class for capability-registry errors."""

    code = "console_registry_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code or self.code


class UnknownConsoleError(ConsoleRegistryError):
    """Raised when a console identifier or alias is unknown."""

    code = "unknown_console"


class InvalidConsoleTargetError(ConsoleRegistryError):
    """Raised when components cannot form a supported target."""

    code = "invalid_console_target"


class AmbiguousDisplayDomainError(ConsoleRegistryError):
    """Raised when a composite target needs an explicit display selector."""

    code = "ambiguous_display_domain"


def normalize_console_token(value: str) -> str:
    """Normalize an identifier/alias without fuzzy matching it."""
    if not isinstance(value, str):
        raise TypeError("console token must be a string")
    return _TOKEN_SEPARATOR_RE.sub("_", value.strip().casefold()).strip("_")


def _freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({str(key): _freeze(item) for key, item in value.items()})
    if isinstance(value, list | tuple):
        return tuple(_freeze(item) for item in value)
    return value


def _thaw(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    return value


def canonical_json(value: Any) -> str:
    """Return stable, newline-terminated JSON for registry artifacts."""
    payload = value.to_dict() if hasattr(value, "to_dict") else _thaw(value)
    return json.dumps(
        payload,
        indent=2,
        sort_keys=True,
        ensure_ascii=True,
        allow_nan=False,
    ) + "\n"


def _validate_json_value(value: Any, path: str = "registry") -> None:
    """Reject values that cannot participate in deterministic standard JSON."""
    if value is None or isinstance(value, str | bool | int):
        return
    if isinstance(value, float):
        if not isfinite(value):
            raise ConsoleRegistryError(
                f"{path} contains a non-finite number",
                code="non_finite_json_number",
            )
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ConsoleRegistryError(
                    f"{path} contains a non-string object key",
                    code="invalid_json_object_key",
                )
            _validate_json_value(item, f"{path}.{key}")
        return
    if isinstance(value, Sequence) and not isinstance(value, str | bytes | bytearray):
        for index, item in enumerate(value):
            _validate_json_value(item, f"{path}[{index}]")
        return
    raise ConsoleRegistryError(
        f"{path} contains a non-JSON value",
        code="invalid_json_value",
    )


@dataclass(frozen=True)
class CapabilityDomain:
    """One namespaced resource, compute, or audio capability domain."""

    domain_id: str
    owner_id: str
    kind: str
    capabilities: Mapping[str, Any]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], owner_id: str) -> "CapabilityDomain":
        domain_id = data.get("id")
        if (
            not isinstance(domain_id, str)
            or not _ID_RE.fullmatch(domain_id)
            or "+" in domain_id
        ):
            raise ConsoleRegistryError(
                f"invalid domain id {domain_id!r}", code="invalid_domain_id"
            )
        if not domain_id.startswith(f"{owner_id}."):
            raise ConsoleRegistryError(
                f"domain {domain_id!r} must be namespaced by owner {owner_id!r}",
                code="domain_owner_mismatch",
            )
        kind = data.get("kind")
        if not isinstance(kind, str) or not kind:
            raise ConsoleRegistryError(
                f"domain {domain_id!r} requires a kind", code="missing_domain_kind"
            )
        capabilities = data.get("capabilities", {})
        if not isinstance(capabilities, Mapping):
            raise ConsoleRegistryError(
                f"domain {domain_id!r} capabilities must be a mapping",
                code="invalid_domain_capabilities",
            )
        for key in (
            "bytes",
            "entries",
            "banks",
            "word_bits",
            "color_bits",
            "channels",
            "tone_channels",
            "noise_channels",
        ):
            if key in capabilities:
                _validate_positive_int(capabilities[key], f"{domain_id}.{key}")
        return cls(
            domain_id=domain_id,
            owner_id=owner_id,
            kind=kind,
            capabilities=_freeze(capabilities),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.domain_id,
            "owner": self.owner_id,
            "kind": self.kind,
            "capabilities": _thaw(self.capabilities),
        }


@dataclass(frozen=True)
class DisplayDomain(CapabilityDomain):
    """A display producer whose limits must remain independent in composites."""

    composition_role: str = "base"

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], owner_id: str) -> "DisplayDomain":
        base = CapabilityDomain.from_dict(data, owner_id)
        if base.kind not in {"tilemap_vdp", "framebuffer_vdp"}:
            raise ConsoleRegistryError(
                f"display domain {base.domain_id!r} has unsupported kind "
                f"{base.kind!r}",
                code="invalid_display_domain_kind",
            )
        graphics = base.capabilities.get("graphics")
        if not isinstance(graphics, Mapping):
            raise ConsoleRegistryError(
                f"display domain {base.domain_id!r} is missing graphics capabilities",
                code="missing_graphics",
            )
        _validate_graphics(base.domain_id, base.kind, graphics)
        composition_role = data.get("composition_role", "base")
        if not isinstance(composition_role, str) or not composition_role:
            raise ConsoleRegistryError(
                f"display domain {base.domain_id!r} has invalid composition role",
                code="invalid_composition_role",
            )
        return cls(
            domain_id=base.domain_id,
            owner_id=owner_id,
            kind=base.kind,
            capabilities=base.capabilities,
            composition_role=composition_role,
        )

    def to_dict(self) -> dict[str, Any]:
        result = super().to_dict()
        result["composition_role"] = self.composition_role
        return result


@dataclass(frozen=True)
class PlaneMapFragmentLayout:
    """Derived byte/stride contract for one rectangular plane-map fragment."""

    fragment_columns: int
    fragment_rows: int
    plane_columns: int
    plane_rows: int
    name_word_bytes: int
    upload_contract: str

    @property
    def fragment_bytes(self) -> int:
        return self.fragment_columns * self.fragment_rows * self.name_word_bytes

    @property
    def plane_bytes(self) -> int:
        return self.plane_columns * self.plane_rows * self.name_word_bytes

    @property
    def source_row_stride_bytes(self) -> int:
        return self.fragment_columns * self.name_word_bytes

    @property
    def destination_row_stride_bytes(self) -> int:
        return self.plane_columns * self.name_word_bytes

    @property
    def row_copy_bytes(self) -> int:
        return self.source_row_stride_bytes

    @property
    def requires_row_stride_copy(self) -> bool:
        return self.fragment_rows > 1 and self.fragment_columns != self.plane_columns

    def to_dict(self) -> dict[str, Any]:
        return {
            "fragment_columns": self.fragment_columns,
            "fragment_rows": self.fragment_rows,
            "fragment_bytes": self.fragment_bytes,
            "plane_columns": self.plane_columns,
            "plane_rows": self.plane_rows,
            "plane_bytes": self.plane_bytes,
            "name_word_bytes": self.name_word_bytes,
            "source_row_stride_bytes": self.source_row_stride_bytes,
            "destination_row_stride_bytes": self.destination_row_stride_bytes,
            "row_copy_bytes": self.row_copy_bytes,
            "requires_row_stride_copy": self.requires_row_stride_copy,
            "upload_contract": self.upload_contract,
        }


@dataclass(frozen=True)
class PlaneMapCapabilities:
    """Validated, workflow-neutral plane-map limits for one display domain."""

    domain_id: str
    scrolling_planes: int
    window_planes: int
    plane_names: tuple[str, ...]
    legal_cell_geometries: tuple[tuple[int, int], ...]
    max_cells: int
    name_word_bits: int
    name_word_byte_order: str
    name_word_encoding: str
    storage_order: str
    fragment_storage: str
    fragment_upload_contract: str

    @classmethod
    def from_display_domain(cls, domain: DisplayDomain) -> "PlaneMapCapabilities":
        if not isinstance(domain, DisplayDomain):
            raise TypeError("domain must be a DisplayDomain")
        if domain.kind != "tilemap_vdp":
            raise InvalidConsoleTargetError(
                f"display domain {domain.domain_id!r} is {domain.kind!r}, not tilemap_vdp",
                code="incompatible_display_domain",
            )
        graphics = domain.capabilities["graphics"]
        planes = graphics.get("planes")
        if not isinstance(planes, Mapping) or not isinstance(planes.get("map"), Mapping):
            raise InvalidConsoleTargetError(
                f"display domain {domain.domain_id!r} has no plane-map contract",
                code="missing_plane_map_capabilities",
            )
        plane_map = planes["map"]
        name_word = plane_map["name_word"]
        fragments = plane_map["rectangular_fragments"]
        return cls(
            domain_id=domain.domain_id,
            scrolling_planes=int(planes["scrolling"]),
            window_planes=int(planes["window"]),
            plane_names=tuple(str(name) for name in planes["names"]),
            legal_cell_geometries=tuple(
                (int(geometry[0]), int(geometry[1]))
                for geometry in plane_map["legal_cell_geometries"]
            ),
            max_cells=int(plane_map["max_cells"]),
            name_word_bits=int(name_word["bits"]),
            name_word_byte_order=str(name_word["byte_order"]),
            name_word_encoding=str(name_word["encoding"]),
            storage_order=str(plane_map["storage_order"]),
            fragment_storage=str(fragments["storage"]),
            fragment_upload_contract=str(fragments["upload_contract"]),
        )

    @property
    def name_word_bytes(self) -> int:
        return self.name_word_bits // 8

    def supports_geometry(self, columns: int, rows: int) -> bool:
        """Return whether ``columns`` x ``rows`` is a legal complete plane."""
        return (
            not isinstance(columns, bool)
            and isinstance(columns, int)
            and not isinstance(rows, bool)
            and isinstance(rows, int)
            and (columns, rows) in self.legal_cell_geometries
        )

    def require_geometry(self, columns: int, rows: int) -> tuple[int, int]:
        """Return a legal complete-plane geometry or raise a registry error."""
        if not self.supports_geometry(columns, rows):
            choices = ", ".join(
                f"{width}x{height}" for width, height in self.legal_cell_geometries
            )
            raise InvalidConsoleTargetError(
                f"{columns!r}x{rows!r} is not a legal plane geometry for "
                f"{self.domain_id!r}; available: {choices}",
                code="invalid_plane_geometry",
            )
        return columns, rows

    def smallest_geometry_for(self, columns: int, rows: int) -> tuple[int, int]:
        """Choose the smallest legal complete plane containing a fragment."""
        columns = _validate_positive_int(columns, "plane fragment columns")
        rows = _validate_positive_int(rows, "plane fragment rows")
        candidates = [
            geometry
            for geometry in self.legal_cell_geometries
            if geometry[0] >= columns and geometry[1] >= rows
        ]
        if not candidates:
            raise InvalidConsoleTargetError(
                f"{columns}x{rows} fragment does not fit a legal plane geometry "
                f"for {self.domain_id!r}",
                code="plane_fragment_overflow",
            )
        return min(candidates, key=lambda geometry: (geometry[0] * geometry[1], *geometry))

    def fragment_layout(
        self,
        columns: int,
        rows: int,
        *,
        plane_geometry: tuple[int, int] | None = None,
    ) -> PlaneMapFragmentLayout:
        """Derive source/destination strides for a rectangular map fragment."""
        columns = _validate_positive_int(columns, "plane fragment columns")
        rows = _validate_positive_int(rows, "plane fragment rows")
        if plane_geometry is None:
            plane_columns, plane_rows = self.smallest_geometry_for(columns, rows)
        else:
            if (
                not isinstance(plane_geometry, tuple)
                or len(plane_geometry) != 2
            ):
                raise InvalidConsoleTargetError(
                    "plane_geometry must be a (columns, rows) tuple",
                    code="invalid_plane_geometry",
                )
            plane_columns, plane_rows = self.require_geometry(*plane_geometry)
            if columns > plane_columns or rows > plane_rows:
                raise InvalidConsoleTargetError(
                    f"{columns}x{rows} fragment exceeds selected "
                    f"{plane_columns}x{plane_rows} plane",
                    code="plane_fragment_overflow",
                )
        return PlaneMapFragmentLayout(
            fragment_columns=columns,
            fragment_rows=rows,
            plane_columns=plane_columns,
            plane_rows=plane_rows,
            name_word_bytes=self.name_word_bytes,
            upload_contract=self.fragment_upload_contract,
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the canonical profile/registry data shape without owner metadata."""
        return {
            "scrolling": self.scrolling_planes,
            "window": self.window_planes,
            "names": list(self.plane_names),
            "map": {
                "legal_cell_geometries": [
                    list(geometry) for geometry in self.legal_cell_geometries
                ],
                "max_cells": self.max_cells,
                "name_word": {
                    "bits": self.name_word_bits,
                    "byte_order": self.name_word_byte_order,
                    "encoding": self.name_word_encoding,
                },
                "storage_order": self.storage_order,
                "rectangular_fragments": {
                    "storage": self.fragment_storage,
                    "upload_contract": self.fragment_upload_contract,
                    "source_row_stride": "fragment_columns",
                    "destination_row_stride": "selected_plane_columns",
                },
            },
        }


@dataclass(frozen=True)
class LegacyTileGraphics:
    """Strict flat projection for old single-domain tile workflows."""

    target_id: str
    domain_id: str
    palette_access_group: str | None
    name: str
    native_width: int
    native_height: int
    alternate_resolutions: tuple[tuple[int, int], ...]
    tile_width: int
    tile_height: int
    bits_per_pixel: int
    bytes_per_tile: int
    max_unique_tiles: int
    colors_per_palette: int
    usable_colors_per_palette: int
    num_palettes: int
    total_palette_entries: int
    total_system_colors: int
    transparent_index: int | None
    color_format: str
    max_sprites: int
    max_sprites_per_scanline: int
    max_sprite_width: int
    max_sprite_height: int
    sprite_pixels_per_scanline: int | None
    vram_bytes: int
    supports_h_flip: bool
    supports_v_flip: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            key: _thaw(value)
            for key, value in self.__dict__.items()
        }


@dataclass(frozen=True)
class ConsoleComponent:
    """A base console or add-on that contributes independent domains."""

    component_id: str
    display_name: str
    kind: str
    family: str
    aliases: tuple[str, ...]
    compatible_bases: tuple[str, ...]
    display_domains: tuple[DisplayDomain, ...]
    resource_domains: tuple[CapabilityDomain, ...]
    compute_domains: tuple[CapabilityDomain, ...]
    audio_domains: tuple[CapabilityDomain, ...]
    format_contracts: Mapping[str, Any]
    policy_defaults: Mapping[str, Any]
    integrations: Mapping[str, Any]
    provenance: tuple[str, ...]


@dataclass(frozen=True)
class ConsoleTarget:
    """Resolved base-plus-add-on target with ordered, unflattened domains."""

    target_id: str
    registry_version: int
    display_name: str
    component_ids: tuple[str, ...]
    aliases: tuple[str, ...]
    composition_policy: str | None
    default_display_domain: str | None
    display_domains: tuple[DisplayDomain, ...]
    resource_domains: tuple[CapabilityDomain, ...]
    compute_domains: tuple[CapabilityDomain, ...]
    audio_domains: tuple[CapabilityDomain, ...]
    format_contracts: Mapping[str, Any]
    policy_defaults: Mapping[str, Any]
    policy_overrides: Mapping[str, Any]
    integrations: Mapping[str, Any]
    provenance: tuple[str, ...]

    @property
    def display_domain_ids(self) -> tuple[str, ...]:
        return tuple(domain.domain_id for domain in self.display_domains)

    @property
    def resource_domain_ids(self) -> tuple[str, ...]:
        return tuple(domain.domain_id for domain in self.resource_domains)

    def get_display_domain(self, domain_id: str | None = None) -> DisplayDomain:
        selected = domain_id or self.default_display_domain
        if selected is None:
            if len(self.display_domains) == 1:
                return self.display_domains[0]
            raise AmbiguousDisplayDomainError(
                f"target {self.target_id!r} has display domains "
                f"{', '.join(self.display_domain_ids)}; select one explicitly"
            )
        for domain in self.display_domains:
            if domain.domain_id == selected:
                return domain
        raise UnknownConsoleError(
            f"unknown display domain {selected!r} for {self.target_id!r}; "
            f"available: {', '.join(self.display_domain_ids)}",
            code="unknown_display_domain",
        )

    def plane_map_capabilities(
        self,
        domain_id: str | None = None,
    ) -> PlaneMapCapabilities:
        """Return validated plane-map limits for one tile display domain."""
        return PlaneMapCapabilities.from_display_domain(
            self.get_display_domain(domain_id)
        )

    def legacy_tile_graphics(
        self,
        domain_id: str | None = None,
        *,
        palette_access_group: str | None = None,
    ) -> LegacyTileGraphics:
        """Project one role-safe tile display domain for a legacy consumer."""
        domain = self.get_display_domain(domain_id)
        if domain.kind != "tilemap_vdp":
            raise InvalidConsoleTargetError(
                f"display domain {domain.domain_id!r} is {domain.kind!r}, not tilemap_vdp",
                code="incompatible_display_domain",
            )
        graphics = domain.capabilities["graphics"]
        resolution = graphics["resolution"]
        modes = tuple(resolution["modes"])
        default_mode_id = resolution["default_mode"]
        default_mode = next(mode for mode in modes if mode["id"] == default_mode_id)
        alternate = tuple(
            (int(mode["width"]), int(mode["height"]))
            for mode in modes
            if mode["id"] != default_mode_id
        )
        tiles = graphics["tiles"]
        palettes = graphics["palettes"]
        sprites = graphics["sprites"]
        sprite_mode = sprites["modes"].get(default_mode_id, sprites["default"])
        access_groups = tuple(palettes.get("access_groups", ()))

        def flip_projection(group: Mapping[str, Any]) -> tuple[bool, bool]:
            fallback = (
                bool(tiles["supports_h_flip"]),
                bool(tiles["supports_v_flip"]),
            )
            role_limits = tiles.get("flip_support")
            if not isinstance(role_limits, Mapping):
                return fallback
            projections: set[tuple[bool, bool]] = set()
            for role in group["roles"]:
                role_key = "sprites" if role == "sprite" else role
                value = role_limits.get(role_key)
                if isinstance(value, Mapping):
                    projections.add(
                        (
                            bool(value.get("horizontal", fallback[0])),
                            bool(value.get("vertical", fallback[1])),
                        )
                    )
                elif value is not None:
                    projections.add((bool(value), bool(value)))
            if not projections:
                return fallback
            if len(projections) != 1:
                raise InvalidConsoleTargetError(
                    f"palette access group {group['id']!r} spans incompatible tile roles",
                    code="ambiguous_palette_access_group",
                )
            return next(iter(projections))

        def flat_signature(group: Mapping[str, Any]) -> tuple[Any, ...]:
            return (
                tuple(group["bank_indices"]),
                int(group["colors_per_bank"]),
                int(group["usable_colors_per_bank"]),
                group.get("transparent_index"),
                *flip_projection(group),
            )

        selected_group: Mapping[str, Any] | None = None
        if palette_access_group is not None:
            selected_group = next(
                (group for group in access_groups if group["id"] == palette_access_group),
                None,
            )
            if selected_group is None:
                available = ", ".join(group["id"] for group in access_groups) or "none"
                raise InvalidConsoleTargetError(
                    f"unknown palette access group {palette_access_group!r} for "
                    f"{domain.domain_id!r}; available: {available}",
                    code="unknown_palette_access_group",
                )
        elif len(access_groups) == 1:
            selected_group = access_groups[0]
        elif len({flat_signature(group) for group in access_groups}) > 1:
            available = ", ".join(group["id"] for group in access_groups)
            raise InvalidConsoleTargetError(
                f"display domain {domain.domain_id!r} has role-specific palette/tile "
                f"limits; select one access group: {available}",
                code="ambiguous_palette_access_group",
            )

        if selected_group is None:
            selected_group_id = None
            colors_per_palette = int(palettes["colors_per_bank"])
            usable_colors = int(palettes["usable_colors_per_bank"])
            num_palettes = int(palettes["banks"])
            total_entries = int(palettes["entries"])
            transparent_index = palettes.get("transparent_index")
            supports_h_flip = bool(tiles["supports_h_flip"])
            supports_v_flip = bool(tiles["supports_v_flip"])
        else:
            selected_group_id = str(selected_group["id"])
            colors_per_palette = int(selected_group["colors_per_bank"])
            usable_colors = int(selected_group["usable_colors_per_bank"])
            num_palettes = len(selected_group["bank_indices"])
            total_entries = num_palettes * colors_per_palette
            transparent_index = selected_group.get("transparent_index")
            supports_h_flip, supports_v_flip = flip_projection(selected_group)
        return LegacyTileGraphics(
            target_id=self.target_id,
            domain_id=domain.domain_id,
            palette_access_group=selected_group_id,
            name=self.display_name,
            native_width=int(default_mode["width"]),
            native_height=int(default_mode["height"]),
            alternate_resolutions=alternate,
            tile_width=int(tiles["width"]),
            tile_height=int(tiles["height"]),
            bits_per_pixel=int(tiles["bits_per_pixel"]),
            bytes_per_tile=int(tiles["bytes_per_tile"]),
            max_unique_tiles=int(tiles["addressable_tiles"]),
            colors_per_palette=colors_per_palette,
            usable_colors_per_palette=usable_colors,
            num_palettes=num_palettes,
            total_palette_entries=total_entries,
            total_system_colors=int(palettes["master_colors"]),
            transparent_index=(
                int(transparent_index)
                if transparent_index is not None
                else None
            ),
            color_format=str(palettes["encoding"]),
            max_sprites=int(sprite_mode["max_on_screen"]),
            max_sprites_per_scanline=int(sprite_mode["max_per_scanline"]),
            max_sprite_width=int(sprites["max_width"]),
            max_sprite_height=int(sprites["max_height"]),
            sprite_pixels_per_scanline=(
                int(sprite_mode["max_pixels_per_scanline"])
                if sprite_mode.get("max_pixels_per_scanline") is not None
                else None
            ),
            vram_bytes=int(graphics["vram_bytes"]),
            supports_h_flip=supports_h_flip,
            supports_v_flip=supports_v_flip,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": TARGET_SCHEMA_ID,
            "registry_schema": SCHEMA_ID,
            "registry_version": self.registry_version,
            "target_id": self.target_id,
            "display_name": self.display_name,
            "component_ids": list(self.component_ids),
            "aliases": list(self.aliases),
            "composition_policy": self.composition_policy,
            "default_display_domain": self.default_display_domain,
            "domains": {
                "display": [domain.to_dict() for domain in self.display_domains],
                "resource": [domain.to_dict() for domain in self.resource_domains],
                "compute": [domain.to_dict() for domain in self.compute_domains],
                "audio": [domain.to_dict() for domain in self.audio_domains],
            },
            "format_contracts": _thaw(self.format_contracts),
            "policy_defaults": _thaw(self.policy_defaults),
            "policy_overrides": _thaw(self.policy_overrides),
            "integrations": _thaw(self.integrations),
            "provenance": list(self.provenance),
        }

    @property
    def digest(self) -> str:
        return sha256(canonical_json(self).encode("ascii")).hexdigest()


def _validate_positive_int(value: Any, path: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConsoleRegistryError(
            f"{path} must be a positive integer",
            code="invalid_positive_integer",
        )
    return value


def _validate_non_negative_int(value: Any, path: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConsoleRegistryError(
            f"{path} must be a non-negative integer",
            code="invalid_non_negative_integer",
        )
    return value


_POLICY_TIERS = {"MINIMAL", "MINIMAL_PLUS", "STANDARD", "STANDARD_PLUS", "EXTENDED"}


def _validate_policy_defaults(
    policies: Mapping[str, Any],
    path: str,
    *,
    require_tiers: bool,
) -> None:
    for key in ("asset_generation_tier", "runtime_hal_tier"):
        if require_tiers and key not in policies:
            raise ConsoleRegistryError(
                f"{path}.{key} is required",
                code="missing_policy_tier",
            )
        if key in policies and (
            not isinstance(policies[key], str) or policies[key] not in _POLICY_TIERS
        ):
            raise ConsoleRegistryError(
                f"{path}.{key} must be a known tier",
                code="invalid_policy_tier",
            )
    for key in (
        "practical_art_tile_budget",
        "ntsc_h40_dma_budget_bytes_per_vblank",
        "default_tile_bits_per_pixel",
    ):
        if key in policies:
            _validate_positive_int(policies[key], f"{path}.{key}")
    for key in (
        "video_mode_selection",
        "framebuffer_plan",
        "maturity",
        "toolchain_and_emulator_support",
    ):
        if key in policies and (
            not isinstance(policies[key], str) or not policies[key].strip()
        ):
            raise ConsoleRegistryError(
                f"{path}.{key} must be a non-empty string",
                code="invalid_policy_value",
            )


def _validate_policy_against_displays(
    policies: Mapping[str, Any],
    displays: Sequence[DisplayDomain],
    path: str,
) -> None:
    tile_graphics = [
        domain.capabilities["graphics"]
        for domain in displays
        if domain.kind == "tilemap_vdp"
    ]
    practical_tile_budget = policies.get("practical_art_tile_budget")
    if practical_tile_budget is not None:
        addressable_limits = [
            graphics["tiles"]["addressable_tiles"] for graphics in tile_graphics
        ]
        if not addressable_limits or practical_tile_budget > max(addressable_limits):
            raise ConsoleRegistryError(
                f"{path}.practical_art_tile_budget exceeds hardware",
                code="policy_tile_budget_overflow",
            )
    default_tile_bpp = policies.get("default_tile_bits_per_pixel")
    if default_tile_bpp is not None:
        supported_bpp = {
            bpp
            for graphics in tile_graphics
            for bpp in graphics["tiles"].get(
                "supported_bits_per_pixel",
                [graphics["tiles"]["bits_per_pixel"]],
            )
        }
        if default_tile_bpp not in supported_bpp:
            raise ConsoleRegistryError(
                f"{path}.default_tile_bits_per_pixel is unsupported",
                code="unsupported_policy_tile_depth",
            )


def _validate_plane_map(domain_id: str, planes: Any) -> None:
    """Validate the canonical row-major rectangular plane-map contract."""
    if not isinstance(planes, Mapping):
        raise ConsoleRegistryError(
            f"{domain_id}.planes must be a mapping",
            code="invalid_planes",
        )
    scrolling = _validate_positive_int(
        planes.get("scrolling"), f"{domain_id}.planes.scrolling"
    )
    window = _validate_non_negative_int(
        planes.get("window"), f"{domain_id}.planes.window"
    )
    names = planes.get("names")
    if (
        not isinstance(names, Sequence)
        or isinstance(names, str)
        or any(not isinstance(name, str) or not name for name in names)
        or len(names) != len(set(names))
        or len(names) != scrolling + window
    ):
        raise ConsoleRegistryError(
            f"{domain_id}.planes.names must uniquely name every plane",
            code="invalid_plane_names",
        )
    plane_map = planes.get("map")
    if not isinstance(plane_map, Mapping):
        raise ConsoleRegistryError(
            f"{domain_id}.planes.map must be a mapping",
            code="missing_plane_map_capabilities",
        )
    geometries = plane_map.get("legal_cell_geometries")
    if (
        not isinstance(geometries, Sequence)
        or isinstance(geometries, str)
        or not geometries
    ):
        raise ConsoleRegistryError(
            f"{domain_id}.planes.map.legal_cell_geometries must be a non-empty sequence",
            code="invalid_plane_geometries",
        )
    normalized_geometries: list[tuple[int, int]] = []
    for index, geometry in enumerate(geometries):
        if (
            not isinstance(geometry, Sequence)
            or isinstance(geometry, str)
            or len(geometry) != 2
        ):
            raise ConsoleRegistryError(
                f"{domain_id}.planes.map.legal_cell_geometries[{index}] "
                "must contain columns and rows",
                code="invalid_plane_geometry",
            )
        normalized_geometries.append(
            (
                _validate_positive_int(
                    geometry[0],
                    f"{domain_id}.planes.map.legal_cell_geometries[{index}][0]",
                ),
                _validate_positive_int(
                    geometry[1],
                    f"{domain_id}.planes.map.legal_cell_geometries[{index}][1]",
                ),
            )
        )
    if len(normalized_geometries) != len(set(normalized_geometries)):
        raise ConsoleRegistryError(
            f"{domain_id}.planes.map.legal_cell_geometries contains duplicates",
            code="duplicate_plane_geometry",
        )
    max_cells = _validate_positive_int(
        plane_map.get("max_cells"), f"{domain_id}.planes.map.max_cells"
    )
    if max(columns * rows for columns, rows in normalized_geometries) != max_cells:
        raise ConsoleRegistryError(
            f"{domain_id}.planes.map.max_cells contradicts legal geometries",
            code="plane_cell_limit_mismatch",
        )
    name_word = plane_map.get("name_word")
    if not isinstance(name_word, Mapping):
        raise ConsoleRegistryError(
            f"{domain_id}.planes.map.name_word must be a mapping",
            code="invalid_plane_name_word",
        )
    name_word_bits = _validate_positive_int(
        name_word.get("bits"), f"{domain_id}.planes.map.name_word.bits"
    )
    if name_word_bits % 8:
        raise ConsoleRegistryError(
            f"{domain_id}.planes.map.name_word.bits must be byte aligned",
            code="plane_name_word_alignment",
        )
    if name_word.get("byte_order") not in {"big", "little"}:
        raise ConsoleRegistryError(
            f"{domain_id}.planes.map.name_word.byte_order must be big or little",
            code="invalid_plane_name_word_byte_order",
        )
    if (
        not isinstance(name_word.get("encoding"), str)
        or not name_word["encoding"]
    ):
        raise ConsoleRegistryError(
            f"{domain_id}.planes.map.name_word.encoding must be a non-empty string",
            code="invalid_plane_name_word_encoding",
        )
    if plane_map.get("storage_order") != "row_major":
        raise ConsoleRegistryError(
            f"{domain_id}.planes.map.storage_order must be row_major",
            code="unsupported_plane_storage_order",
        )
    fragments = plane_map.get("rectangular_fragments")
    expected_fragment_contract = {
        "storage": "tightly-packed-visible-rectangle",
        "upload_contract": "row-stride-aware-rectangular-copy-required",
        "source_row_stride": "fragment_columns",
        "destination_row_stride": "selected_plane_columns",
    }
    if not isinstance(fragments, Mapping) or dict(fragments) != expected_fragment_contract:
        raise ConsoleRegistryError(
            f"{domain_id}.planes.map.rectangular_fragments has an unsupported contract",
            code="invalid_plane_fragment_contract",
        )


def _validate_graphics(
    domain_id: str,
    domain_kind: str,
    graphics: Mapping[str, Any],
) -> None:
    required_by_kind = {
        "tilemap_vdp": {"vram_bytes", "vram_resource", "tiles", "palettes", "sprites"},
        "framebuffer_vdp": {
            "vram_bytes",
            "vram_resource",
            "framebuffer_banks",
            "framebuffer_bytes_per_bank",
            "pixel_formats",
            "palettes",
        },
    }
    missing_required = required_by_kind.get(domain_kind, set()) - set(graphics)
    if missing_required:
        raise ConsoleRegistryError(
            f"{domain_id} is missing required {domain_kind} graphics fields",
            code="missing_graphics_capability",
        )
    resolution = graphics.get("resolution")
    if not isinstance(resolution, Mapping):
        raise ConsoleRegistryError(f"{domain_id} is missing resolution", code="missing_resolution")
    modes = resolution.get("modes")
    if not isinstance(modes, Sequence) or isinstance(modes, str) or not modes:
        raise ConsoleRegistryError(f"{domain_id} has no display modes", code="missing_display_modes")
    mode_ids: set[str] = set()
    modes_by_id: dict[str, Mapping[str, Any]] = {}
    for index, mode in enumerate(modes):
        if not isinstance(mode, Mapping):
            raise ConsoleRegistryError(f"{domain_id} mode {index} must be a mapping")
        mode_id = mode.get("id")
        if not isinstance(mode_id, str) or not mode_id:
            raise ConsoleRegistryError(
                f"{domain_id} mode {index} requires a non-empty id",
                code="invalid_display_mode_id",
            )
        if not _ID_RE.fullmatch(mode_id) or "+" in mode_id:
            raise ConsoleRegistryError(
                f"{domain_id} mode {index} has invalid id {mode_id!r}",
                code="invalid_display_mode_id",
            )
        if mode_id in mode_ids:
            raise ConsoleRegistryError(f"duplicate mode {mode_id!r}", code="duplicate_display_mode")
        mode_ids.add(mode_id)
        modes_by_id[mode_id] = mode
        _validate_positive_int(mode.get("width"), f"{domain_id}.modes[{index}].width")
        _validate_positive_int(mode.get("height"), f"{domain_id}.modes[{index}].height")
        if "regions" in mode:
            regions = mode["regions"]
            if (
                not isinstance(regions, Sequence)
                or isinstance(regions, str)
                or not regions
                or any(not isinstance(region, str) or not region for region in regions)
                or len(regions) != len(set(regions))
            ):
                raise ConsoleRegistryError(
                    f"{domain_id}.modes[{index}].regions must contain unique strings",
                    code="invalid_display_regions",
                )
    if resolution.get("default_mode") not in mode_ids:
        raise ConsoleRegistryError(
            f"{domain_id} default display mode is unknown",
            code="unknown_default_display_mode",
        )
    vram_bytes = graphics.get("vram_bytes")
    if vram_bytes is not None:
        _validate_positive_int(vram_bytes, f"{domain_id}.vram_bytes")
    if "vram_resource" in graphics and (
        not isinstance(graphics["vram_resource"], str) or not graphics["vram_resource"]
    ):
        raise ConsoleRegistryError(
            f"{domain_id}.vram_resource must be a non-empty string",
            code="invalid_vram_resource",
        )
    color_effects = graphics.get("color_effects")
    if color_effects is not None:
        if (
            not isinstance(color_effects, Mapping)
            or set(color_effects) != {"shadow_highlight"}
        ):
            raise ConsoleRegistryError(
                f"{domain_id}.color_effects must contain only shadow_highlight",
                code="invalid_color_effects",
            )
        effect = color_effects["shadow_highlight"]
        if not isinstance(effect, Mapping) or set(effect) != {
            "supported",
            "register_control",
            "channel_lut_rgb8",
            "sprite_control_color_indices",
        }:
            raise ConsoleRegistryError(
                f"{domain_id}.shadow_highlight has an invalid contract",
                code="invalid_shadow_highlight",
            )
        if effect["supported"] is not True:
            raise ConsoleRegistryError(
                f"{domain_id}.shadow_highlight must be explicitly supported",
                code="invalid_shadow_highlight",
            )
        register = effect["register_control"]
        if (
            not isinstance(register, Mapping)
            or dict(register) != {"register": 12, "bit": 3}
        ):
            raise ConsoleRegistryError(
                f"{domain_id}.shadow_highlight register control is invalid",
                code="invalid_shadow_highlight",
            )
        luts = effect["channel_lut_rgb8"]
        if (
            not isinstance(luts, Mapping)
            or set(luts) != {"shadow", "normal", "highlight"}
        ):
            raise ConsoleRegistryError(
                f"{domain_id}.shadow_highlight channel LUTs are invalid",
                code="invalid_shadow_highlight",
            )
        for mode, values in luts.items():
            if (
                not isinstance(values, Sequence)
                or isinstance(values, str)
                or len(values) != 8
                or any(
                    isinstance(value, bool)
                    or not isinstance(value, int)
                    or not 0 <= value <= 255
                    for value in values
                )
                or any(left >= right for left, right in zip(values, values[1:]))
            ):
                raise ConsoleRegistryError(
                    f"{domain_id}.shadow_highlight {mode} LUT is invalid",
                    code="invalid_shadow_highlight",
                )
        controls = effect["sprite_control_color_indices"]
        normal_controls = (
            controls.get("normal") if isinstance(controls, Mapping) else None
        )
        if (
            not isinstance(controls, Mapping)
            or set(controls) != {"normal", "highlight", "shadow"}
            or not isinstance(normal_controls, Sequence)
            or isinstance(normal_controls, str)
            or tuple(normal_controls) != (14, 30, 46)
            or controls["highlight"] != 62
            or controls["shadow"] != 63
        ):
            raise ConsoleRegistryError(
                f"{domain_id}.shadow_highlight sprite controls are invalid",
                code="invalid_shadow_highlight",
            )
    tiles = graphics.get("tiles")
    if tiles is not None:
        if not isinstance(tiles, Mapping):
            raise ConsoleRegistryError(
                f"{domain_id}.tiles must be a mapping",
                code="invalid_tiles",
            )
        width = _validate_positive_int(tiles.get("width"), f"{domain_id}.tiles.width")
        height = _validate_positive_int(tiles.get("height"), f"{domain_id}.tiles.height")
        bpp = _validate_positive_int(tiles.get("bits_per_pixel"), f"{domain_id}.tiles.bits_per_pixel")
        bytes_per_tile = _validate_positive_int(tiles.get("bytes_per_tile"), f"{domain_id}.tiles.bytes_per_tile")
        if width * height * bpp % 8 or width * height * bpp // 8 != bytes_per_tile:
            raise ConsoleRegistryError(
                f"{domain_id}.tiles.bytes_per_tile does not match its geometry",
                code="tile_byte_size_mismatch",
            )
        _validate_positive_int(
            tiles.get("addressable_tiles"), f"{domain_id}.tiles.addressable_tiles"
        )
        supported_bpp = tiles.get("supported_bits_per_pixel", [bpp])
        if (
            not isinstance(supported_bpp, Sequence)
            or isinstance(supported_bpp, str)
            or not supported_bpp
        ):
            raise ConsoleRegistryError(
                f"{domain_id}.tiles.supported_bits_per_pixel must be a non-empty sequence",
                code="invalid_supported_tile_depths",
            )
        normalized_bpp = [
            _validate_positive_int(
                value, f"{domain_id}.tiles.supported_bits_per_pixel"
            )
            for value in supported_bpp
        ]
        if len(normalized_bpp) != len(set(normalized_bpp)) or bpp not in normalized_bpp:
            raise ConsoleRegistryError(
                f"{domain_id}.tiles.supported_bits_per_pixel must be unique and "
                "include bits_per_pixel",
                code="invalid_supported_tile_depths",
            )
        if "resident_tile_patterns" in tiles:
            _validate_positive_int(
                tiles["resident_tile_patterns"],
                f"{domain_id}.tiles.resident_tile_patterns",
            )
        for key in ("supports_h_flip", "supports_v_flip"):
            if not isinstance(tiles.get(key), bool):
                raise ConsoleRegistryError(
                    f"{domain_id}.tiles.{key} must be a boolean",
                    code="invalid_boolean",
                )
        if "flip_support" in tiles:
            flip_support = tiles["flip_support"]
            if not isinstance(flip_support, Mapping) or not flip_support:
                raise ConsoleRegistryError(
                    f"{domain_id}.tiles.flip_support must be a non-empty mapping",
                    code="invalid_flip_support",
                )
            for role, value in flip_support.items():
                if not isinstance(role, str) or not role:
                    raise ConsoleRegistryError(
                        f"{domain_id}.tiles.flip_support has an invalid role",
                        code="invalid_flip_support",
                    )
                if isinstance(value, Mapping):
                    if set(value) != {"horizontal", "vertical"} or any(
                        not isinstance(item, bool) for item in value.values()
                    ):
                        raise ConsoleRegistryError(
                            f"{domain_id}.tiles.flip_support.{role} is invalid",
                            code="invalid_flip_support",
                        )
                elif not isinstance(value, bool):
                    raise ConsoleRegistryError(
                        f"{domain_id}.tiles.flip_support.{role} must be boolean",
                        code="invalid_flip_support",
                    )
    palette_access_group_ids: set[str] = set()
    palette_applies_to: Sequence[str] | None = None
    palettes = graphics.get("palettes")
    if palettes is not None:
        if not isinstance(palettes, Mapping):
            raise ConsoleRegistryError(
                f"{domain_id}.palettes must be a mapping",
                code="invalid_palettes",
            )
        entries = _validate_positive_int(palettes.get("entries"), f"{domain_id}.palettes.entries")
        banks = _validate_positive_int(palettes.get("banks"), f"{domain_id}.palettes.banks")
        colors = _validate_positive_int(
            palettes.get("colors_per_bank"), f"{domain_id}.palettes.colors_per_bank"
        )
        usable = _validate_positive_int(
            palettes.get("usable_colors_per_bank"),
            f"{domain_id}.palettes.usable_colors_per_bank",
        )
        master_colors = _validate_positive_int(
            palettes.get("master_colors"), f"{domain_id}.palettes.master_colors"
        )
        if "addressable_color_codes" in palettes:
            addressable_codes = _validate_positive_int(
                palettes["addressable_color_codes"],
                f"{domain_id}.palettes.addressable_color_codes",
            )
            if addressable_codes < master_colors:
                raise ConsoleRegistryError(
                    f"{domain_id} has fewer addressable color codes than planning colors",
                    code="color_code_space_underflow",
                )
        if not isinstance(palettes.get("encoding"), str) or not palettes["encoding"]:
            raise ConsoleRegistryError(
                f"{domain_id}.palettes.encoding must be a non-empty string",
                code="invalid_palette_encoding",
            )
        if banks * colors != entries:
            raise ConsoleRegistryError(
                f"{domain_id} palette bank geometry does not equal total entries",
                code="palette_entry_mismatch",
            )
        if usable > colors:
            raise ConsoleRegistryError(
                f"{domain_id} usable palette colors exceed bank size",
                code="palette_usable_overflow",
            )
        transparent_index = palettes.get("transparent_index")
        if transparent_index is not None and (
            isinstance(transparent_index, bool)
            or not isinstance(transparent_index, int)
            or not 0 <= transparent_index < colors
        ):
            raise ConsoleRegistryError(
                f"{domain_id} transparent index is outside its palette bank",
                code="transparent_index_out_of_range",
            )
        access_groups = palettes.get("access_groups", ())
        if not isinstance(access_groups, Sequence) or isinstance(access_groups, str):
            raise ConsoleRegistryError(
                f"{domain_id}.palettes.access_groups must be a sequence",
                code="invalid_palette_access_groups",
            )
        covered_banks: set[int] = set()
        for index, group in enumerate(access_groups):
            path = f"{domain_id}.palettes.access_groups[{index}]"
            if not isinstance(group, Mapping):
                raise ConsoleRegistryError(
                    f"{path} must be a mapping",
                    code="invalid_palette_access_group",
                )
            group_id = group.get("id")
            if not isinstance(group_id, str) or not group_id:
                raise ConsoleRegistryError(
                    f"{path}.id must be a non-empty string",
                    code="invalid_palette_access_group_id",
                )
            if group_id in palette_access_group_ids:
                raise ConsoleRegistryError(
                    f"duplicate palette access group {group_id!r} in {domain_id}",
                    code="duplicate_palette_access_group",
                )
            palette_access_group_ids.add(group_id)
            roles = group.get("roles")
            if (
                not isinstance(roles, Sequence)
                or isinstance(roles, str)
                or not roles
                or any(not isinstance(role, str) or not role for role in roles)
            ):
                raise ConsoleRegistryError(
                    f"{path}.roles must contain non-empty strings",
                    code="invalid_palette_access_roles",
                )
            bank_indices = group.get("bank_indices")
            if (
                not isinstance(bank_indices, Sequence)
                or isinstance(bank_indices, str)
                or not bank_indices
            ):
                raise ConsoleRegistryError(
                    f"{path}.bank_indices must be a non-empty sequence",
                    code="invalid_palette_bank_indices",
                )
            normalized_indices = [
                _validate_non_negative_int(value, f"{path}.bank_indices")
                for value in bank_indices
            ]
            if len(normalized_indices) != len(set(normalized_indices)):
                raise ConsoleRegistryError(
                    f"{path}.bank_indices contains duplicates",
                    code="duplicate_palette_bank_index",
                )
            if any(value >= banks for value in normalized_indices):
                raise ConsoleRegistryError(
                    f"{path}.bank_indices references a bank outside 0..{banks - 1}",
                    code="palette_bank_index_out_of_range",
                )
            covered_banks.update(normalized_indices)
            group_colors = _validate_positive_int(
                group.get("colors_per_bank"), f"{path}.colors_per_bank"
            )
            group_usable = _validate_positive_int(
                group.get("usable_colors_per_bank"),
                f"{path}.usable_colors_per_bank",
            )
            if group_colors != colors:
                raise ConsoleRegistryError(
                    f"{path}.colors_per_bank differs from physical bank geometry",
                    code="palette_group_geometry_mismatch",
                )
            if group_usable > group_colors:
                raise ConsoleRegistryError(
                    f"{path}.usable_colors_per_bank exceeds its bank size",
                    code="palette_group_usable_overflow",
                )
            group_transparent = group.get("transparent_index")
            if group_transparent is not None and (
                isinstance(group_transparent, bool)
                or not isinstance(group_transparent, int)
                or not 0 <= group_transparent < group_colors
            ):
                raise ConsoleRegistryError(
                    f"{path}.transparent_index is outside its palette bank",
                    code="palette_group_transparent_index_out_of_range",
                )
            if (
                not isinstance(group.get("index_zero_behavior"), str)
                or not group["index_zero_behavior"]
            ):
                raise ConsoleRegistryError(
                    f"{path}.index_zero_behavior must be a non-empty string",
                    code="invalid_palette_index_zero_behavior",
                )
        if not access_groups:
            raise ConsoleRegistryError(
                f"{domain_id}.palettes requires role-aware access groups",
                code="missing_palette_access_groups",
            )
        if covered_banks != set(range(banks)):
            raise ConsoleRegistryError(
                f"{domain_id}.palettes.access_groups do not cover every physical bank",
                code="incomplete_palette_bank_coverage",
            )
        if "applies_to_pixel_formats" in palettes:
            applies_to = palettes["applies_to_pixel_formats"]
            if (
                not isinstance(applies_to, Sequence)
                or isinstance(applies_to, str)
                or any(not isinstance(format_id, str) or not format_id for format_id in applies_to)
                or len(applies_to) != len(set(applies_to))
            ):
                raise ConsoleRegistryError(
                    f"{domain_id}.palettes.applies_to_pixel_formats must contain unique ids",
                    code="invalid_palette_pixel_format_scope",
                )
            palette_applies_to = applies_to
    sprites = graphics.get("sprites")
    if sprites is not None:
        if not isinstance(sprites, Mapping):
            raise ConsoleRegistryError(
                f"{domain_id}.sprites must be a mapping",
                code="invalid_sprites",
            )
        _validate_positive_int(
            sprites.get("max_width"), f"{domain_id}.sprites.max_width"
        )
        _validate_positive_int(
            sprites.get("max_height"), f"{domain_id}.sprites.max_height"
        )
        default_limits = sprites.get("default")
        mode_limits = sprites.get("modes")
        if not isinstance(default_limits, Mapping) or not isinstance(mode_limits, Mapping):
            raise ConsoleRegistryError(
                f"{domain_id}.sprites requires default and per-mode limits",
                code="missing_sprite_limits",
            )
        unknown_sprite_modes = set(mode_limits) - mode_ids
        if unknown_sprite_modes:
            raise ConsoleRegistryError(
                f"{domain_id}.sprites.modes contains unknown display modes",
                code="unknown_sprite_display_mode",
            )
        missing_sprite_modes = mode_ids - set(mode_limits)
        if missing_sprite_modes:
            raise ConsoleRegistryError(
                f"{domain_id}.sprites.modes omits declared display modes",
                code="missing_sprite_display_mode",
            )
        for label, limits in (("default", default_limits), *mode_limits.items()):
            if not isinstance(limits, Mapping):
                raise ConsoleRegistryError(
                    f"{domain_id}.sprites.{label} must be a mapping",
                    code="invalid_sprite_limits",
                )
            for key in ("max_on_screen", "max_per_scanline"):
                _validate_positive_int(
                    limits.get(key), f"{domain_id}.sprites.{label}.{key}"
                )
            for key in ("max_pixels_per_scanline", "max_tiles_per_scanline"):
                if key in limits:
                    _validate_positive_int(
                        limits[key], f"{domain_id}.sprites.{label}.{key}"
                    )
        if mode_limits[resolution["default_mode"]] != default_limits:
            raise ConsoleRegistryError(
                f"{domain_id}.sprites.default contradicts the default display mode",
                code="sprite_default_mode_mismatch",
            )
    if "planes" in graphics:
        _validate_plane_map(domain_id, graphics["planes"])
    for key in ("framebuffer_banks", "framebuffer_bytes_per_bank"):
        if key in graphics:
            _validate_positive_int(graphics[key], f"{domain_id}.{key}")
    framebuffer_keys = {"framebuffer_banks", "framebuffer_bytes_per_bank"}
    present_framebuffer_keys = framebuffer_keys.intersection(graphics)
    if present_framebuffer_keys and present_framebuffer_keys != framebuffer_keys:
        raise ConsoleRegistryError(
            f"{domain_id} framebuffer geometry requires banks and bytes per bank",
            code="incomplete_framebuffer_geometry",
        )
    if present_framebuffer_keys and vram_bytes is not None:
        if graphics["framebuffer_banks"] * graphics["framebuffer_bytes_per_bank"] != vram_bytes:
            raise ConsoleRegistryError(
                f"{domain_id} framebuffer geometry does not equal graphics VRAM",
                code="framebuffer_vram_mismatch",
            )
    framebuffer_word_bits: int | None = None
    payload_words: int | None = None
    if present_framebuffer_keys:
        framebuffer_word_bits = _validate_positive_int(
            graphics.get("framebuffer_word_bits"),
            f"{domain_id}.framebuffer_word_bits",
        )
        if framebuffer_word_bits % 8:
            raise ConsoleRegistryError(
                f"{domain_id}.framebuffer_word_bits must be byte aligned",
                code="framebuffer_word_alignment",
            )
        word_bytes = framebuffer_word_bits // 8
        line_table_words = _validate_positive_int(
            graphics.get("line_table_words_per_bank"),
            f"{domain_id}.line_table_words_per_bank",
        )
        line_table_bytes = _validate_positive_int(
            graphics.get("line_table_bytes_per_bank"),
            f"{domain_id}.line_table_bytes_per_bank",
        )
        payload_words = _validate_positive_int(
            graphics.get("payload_words_per_bank"),
            f"{domain_id}.payload_words_per_bank",
        )
        if line_table_words * word_bytes != line_table_bytes:
            raise ConsoleRegistryError(
                f"{domain_id} line-table word and byte counts disagree",
                code="line_table_size_mismatch",
            )
        if line_table_words < max(mode["height"] for mode in modes_by_id.values()):
            raise ConsoleRegistryError(
                f"{domain_id} line table cannot address every declared scanline",
                code="line_table_scanline_underflow",
            )
        if (line_table_words + payload_words) * word_bytes != graphics["framebuffer_bytes_per_bank"]:
            raise ConsoleRegistryError(
                f"{domain_id} line table plus payload does not fill one framebuffer bank",
                code="framebuffer_payload_size_mismatch",
            )
    pixel_formats = graphics.get("pixel_formats", ())
    if (
        not isinstance(pixel_formats, Sequence)
        or isinstance(pixel_formats, str)
        or (domain_kind == "framebuffer_vdp" and not pixel_formats)
    ):
        raise ConsoleRegistryError(
            f"{domain_id}.pixel_formats must be a non-empty sequence",
            code="missing_pixel_formats",
        )
    pixel_format_ids: set[str] = set()
    indexed_palette_format_ids: set[str] = set()
    for index, pixel_format in enumerate(pixel_formats):
        if not isinstance(pixel_format, Mapping):
            raise ConsoleRegistryError(
                f"{domain_id}.pixel_formats[{index}] must be a mapping",
                code="invalid_pixel_format",
            )
        format_id = pixel_format.get("id")
        if not isinstance(format_id, str) or not format_id:
            raise ConsoleRegistryError(
                f"{domain_id}.pixel_formats[{index}].id must be a non-empty string",
                code="invalid_pixel_format_id",
            )
        if format_id in pixel_format_ids:
            raise ConsoleRegistryError(
                f"duplicate pixel format {format_id!r} in {domain_id}",
                code="duplicate_pixel_format",
            )
        pixel_format_ids.add(format_id)
        bit_key = "bits_per_pixel" if "bits_per_pixel" in pixel_format else "bits_per_run"
        bit_width = _validate_positive_int(
            pixel_format.get(bit_key),
            f"{domain_id}.pixel_formats[{index}].{bit_key}",
        )
        if format_id == "indexed8" and bit_width != 8:
            raise ConsoleRegistryError(
                f"{domain_id}.pixel_formats[{index}] contradicts indexed8",
                code="builtin_pixel_format_mismatch",
            )
        if present_framebuffer_keys:
            color_model = pixel_format.get("color_model")
            if not isinstance(color_model, Mapping):
                raise ConsoleRegistryError(
                    f"{domain_id}.pixel_formats[{index}].color_model must be a mapping",
                    code="invalid_pixel_format_color_model",
                )
            color_kind = color_model.get("kind")
            if color_kind == "indexed_palette":
                palette_resource = color_model.get("palette_resource")
                palette_group = color_model.get("palette_access_group")
                if not isinstance(palette_resource, str) or not palette_resource:
                    raise ConsoleRegistryError(
                        f"{domain_id}.pixel_formats[{index}] needs a palette resource",
                        code="invalid_pixel_format_palette_resource",
                    )
                if palette_group not in palette_access_group_ids:
                    raise ConsoleRegistryError(
                        f"{domain_id}.pixel_formats[{index}] references an unknown palette group",
                        code="unknown_pixel_format_palette_group",
                    )
                if (
                    "through" in str(palettes.get("encoding", ""))
                    and pixel_format.get("through_source")
                    != "selected_cram_entry_bit15"
                ):
                    raise ConsoleRegistryError(
                        f"{domain_id}.pixel_formats[{index}] has invalid through semantics",
                        code="pixel_format_through_source_mismatch",
                    )
                indexed_palette_format_ids.add(format_id)
            elif color_kind == "direct_color":
                through_bit = pixel_format.get("through_bit")
                if (
                    not isinstance(color_model.get("encoding"), str)
                    or not color_model["encoding"]
                    or color_model.get("palette_required") is not False
                    or not isinstance(through_bit, bool)
                ):
                    raise ConsoleRegistryError(
                        f"{domain_id}.pixel_formats[{index}] has an invalid direct color model",
                        code="invalid_direct_color_model",
                    )
                direct_master_colors = _validate_positive_int(
                    color_model.get("master_colors"),
                    f"{domain_id}.pixel_formats[{index}].color_model.master_colors",
                )
                direct_color_bits = _validate_positive_int(
                    color_model.get("color_bits"),
                    f"{domain_id}.pixel_formats[{index}].color_model.color_bits",
                )
                direct_channels = color_model.get("channel_bits")
                through_bit_index = None
                if through_bit:
                    through_bit_index = _validate_non_negative_int(
                        pixel_format.get("through_bit_index"),
                        f"{domain_id}.pixel_formats[{index}].through_bit_index",
                    )
                if (
                    not isinstance(direct_channels, Sequence)
                    or isinstance(direct_channels, str)
                    or not direct_channels
                    or any(
                        isinstance(bits, bool) or not isinstance(bits, int) or bits <= 0
                        for bits in direct_channels
                    )
                    or sum(direct_channels) != direct_color_bits
                    or direct_master_colors != 2 ** direct_color_bits
                    or bit_width < direct_color_bits
                    or (
                        through_bit
                        and (
                            bit_width != direct_color_bits + 1
                            or through_bit_index != direct_color_bits
                        )
                    )
                ):
                    raise ConsoleRegistryError(
                        f"{domain_id}.pixel_formats[{index}] direct color geometry is inconsistent",
                        code="direct_color_geometry_mismatch",
                    )
                if format_id == "direct_rgb555" and (
                    bit_width != 16
                    or through_bit is not True
                    or through_bit_index != 15
                    or direct_color_bits != 15
                ):
                    raise ConsoleRegistryError(
                        f"{domain_id}.pixel_formats[{index}] contradicts direct_rgb555",
                        code="builtin_pixel_format_mismatch",
                    )
            else:
                raise ConsoleRegistryError(
                    f"{domain_id}.pixel_formats[{index}] has unknown color model {color_kind!r}",
                    code="invalid_pixel_format_color_model",
                )
        if "bits_per_run" in pixel_format:
            run_length_bits = _validate_positive_int(
                pixel_format.get("run_length_bits"),
                f"{domain_id}.pixel_formats[{index}].run_length_bits",
            )
            palette_index_bits = _validate_positive_int(
                pixel_format.get("palette_index_bits"),
                f"{domain_id}.pixel_formats[{index}].palette_index_bits",
            )
            if run_length_bits + palette_index_bits != pixel_format["bits_per_run"]:
                raise ConsoleRegistryError(
                    f"{domain_id}.pixel_formats[{index}] run fields do not fill bits_per_run",
                    code="pixel_format_run_width_mismatch",
                )
            run_length_lsb = _validate_non_negative_int(
                pixel_format.get("run_length_lsb"),
                f"{domain_id}.pixel_formats[{index}].run_length_lsb",
            )
            palette_index_lsb = _validate_non_negative_int(
                pixel_format.get("palette_index_lsb"),
                f"{domain_id}.pixel_formats[{index}].palette_index_lsb",
            )
            record_bits = pixel_format["bits_per_run"]
            run_mask = ((1 << run_length_bits) - 1) << run_length_lsb
            palette_mask = ((1 << palette_index_bits) - 1) << palette_index_lsb
            if (
                run_length_lsb + run_length_bits > record_bits
                or palette_index_lsb + palette_index_bits > record_bits
                or run_mask & palette_mask
                or run_mask | palette_mask != (1 << record_bits) - 1
            ):
                raise ConsoleRegistryError(
                    f"{domain_id}.pixel_formats[{index}] run fields do not partition the record",
                    code="pixel_format_run_layout_mismatch",
                )
            if pixel_format.get("record_bit_numbering") != "lsb0_within_decoded_word":
                raise ConsoleRegistryError(
                    f"{domain_id}.pixel_formats[{index}] has unknown record bit numbering",
                    code="invalid_record_bit_numbering",
                )
            if format_id == "rle_indexed8" and (
                record_bits,
                run_length_bits,
                run_length_lsb,
                palette_index_bits,
                palette_index_lsb,
                pixel_format.get("run_length_interpretation"),
                pixel_format.get("max_pixels_per_run"),
            ) != (16, 8, 8, 8, 0, "stored_plus_one", 256):
                raise ConsoleRegistryError(
                    f"{domain_id}.pixel_formats[{index}] contradicts rle_indexed8",
                    code="builtin_pixel_format_mismatch",
                )
        if present_framebuffer_keys:
            coverage = pixel_format.get("full_frame_coverage")
            if not isinstance(coverage, Mapping) or set(coverage) != mode_ids:
                raise ConsoleRegistryError(
                    f"{domain_id}.pixel_formats[{index}] must classify every display mode",
                    code="incomplete_pixel_format_mode_coverage",
                )
            allowed_coverage = {"fits", "does_not_fit", "content_dependent"}
            if any(status not in allowed_coverage for status in coverage.values()):
                raise ConsoleRegistryError(
                    f"{domain_id}.pixel_formats[{index}] has an invalid coverage status",
                    code="invalid_pixel_format_mode_coverage",
                )
            storage_model = pixel_format.get("storage_model")
            if storage_model == "fixed_words_per_scanline":
                words_by_mode = pixel_format.get("words_per_scanline")
                max_lines_by_mode = pixel_format.get("max_unique_scanlines_per_bank")
                if (
                    not isinstance(words_by_mode, Mapping)
                    or set(words_by_mode) != mode_ids
                    or not isinstance(max_lines_by_mode, Mapping)
                    or set(max_lines_by_mode) != mode_ids
                ):
                    raise ConsoleRegistryError(
                        f"{domain_id}.pixel_formats[{index}] fixed storage must cover every mode",
                        code="incomplete_pixel_format_storage",
                    )
                bits_per_pixel = _validate_positive_int(
                    pixel_format.get("bits_per_pixel"),
                    f"{domain_id}.pixel_formats[{index}].bits_per_pixel",
                )
                for mode_id, mode in modes_by_id.items():
                    words = _validate_positive_int(
                        words_by_mode[mode_id],
                        f"{domain_id}.pixel_formats[{index}].words_per_scanline.{mode_id}",
                    )
                    expected_words = (
                        mode["width"] * bits_per_pixel + framebuffer_word_bits - 1
                    ) // framebuffer_word_bits
                    if words != expected_words:
                        raise ConsoleRegistryError(
                            f"{domain_id}.pixel_formats[{index}] scanline storage is inconsistent",
                            code="pixel_format_scanline_size_mismatch",
                        )
                    max_lines = _validate_positive_int(
                        max_lines_by_mode[mode_id],
                        f"{domain_id}.pixel_formats[{index}].max_unique_scanlines_per_bank.{mode_id}",
                    )
                    if max_lines != payload_words // words:
                        raise ConsoleRegistryError(
                            f"{domain_id}.pixel_formats[{index}] unique-line capacity is inconsistent",
                            code="pixel_format_line_capacity_mismatch",
                        )
                    expected_coverage = (
                        "fits" if mode["height"] * words <= payload_words else "does_not_fit"
                    )
                    if coverage[mode_id] != expected_coverage:
                        raise ConsoleRegistryError(
                            f"{domain_id}.pixel_formats[{index}] coverage contradicts capacity",
                            code="pixel_format_coverage_mismatch",
                        )
            elif storage_model == "variable_rle_records":
                max_records = _validate_positive_int(
                    pixel_format.get("max_records_per_bank"),
                    f"{domain_id}.pixel_formats[{index}].max_records_per_bank",
                )
                bits_per_run = pixel_format["bits_per_run"]
                payload_bits = payload_words * framebuffer_word_bits
                if payload_bits % bits_per_run:
                    raise ConsoleRegistryError(
                        f"{domain_id}.pixel_formats[{index}] records do not align to payload",
                        code="pixel_format_record_alignment_mismatch",
                    )
                if max_records != payload_bits // bits_per_run:
                    raise ConsoleRegistryError(
                        f"{domain_id}.pixel_formats[{index}] record capacity is inconsistent",
                        code="pixel_format_record_capacity_mismatch",
                    )
                if pixel_format.get("run_length_interpretation") != "stored_plus_one":
                    raise ConsoleRegistryError(
                        f"{domain_id}.pixel_formats[{index}] has unknown run-length semantics",
                        code="invalid_run_length_interpretation",
                    )
                if pixel_format.get("max_pixels_per_run") != 2 ** pixel_format["run_length_bits"]:
                    raise ConsoleRegistryError(
                        f"{domain_id}.pixel_formats[{index}] max run length is inconsistent",
                        code="pixel_format_run_capacity_mismatch",
                    )
                if any(status != "content_dependent" for status in coverage.values()):
                    raise ConsoleRegistryError(
                        f"{domain_id}.pixel_formats[{index}] RLE coverage must be conditional",
                        code="pixel_format_coverage_mismatch",
                    )
            else:
                raise ConsoleRegistryError(
                    f"{domain_id}.pixel_formats[{index}] has unknown storage model",
                    code="invalid_pixel_format_storage_model",
                )
    if pixel_format_ids:
        if palette_applies_to is None or set(palette_applies_to) != indexed_palette_format_ids:
            raise ConsoleRegistryError(
                f"{domain_id} palette scope does not match indexed pixel formats",
                code="palette_pixel_format_scope_mismatch",
            )


def _merge_mappings(values: Iterable[Mapping[str, Any]]) -> Mapping[str, Any]:
    result: dict[str, Any] = {}
    for value in values:
        for key, item in value.items():
            if isinstance(item, Mapping) and isinstance(result.get(key), Mapping):
                result[key] = _thaw(_merge_mappings((result[key], item)))
            else:
                result[key] = _thaw(item)
    return _freeze(result)


def _merge_disjoint_mappings(
    values: Iterable[Mapping[str, Any]], *, namespace: str
) -> Mapping[str, Any]:
    """Merge component contracts without allowing one owner to redefine another."""
    result: dict[str, Any] = {}
    for value in values:
        for key, item in value.items():
            if key not in result:
                result[key] = _thaw(item)
                continue
            existing = result[key]
            if isinstance(existing, Mapping) and isinstance(item, Mapping):
                result[key] = _thaw(
                    _merge_disjoint_mappings(
                        (existing, item), namespace=f"{namespace}.{key}"
                    )
                )
                continue
            if _thaw(existing) != _thaw(item):
                raise InvalidConsoleTargetError(
                    f"conflicting {namespace} value for {key!r}",
                    code=f"{namespace.replace('.', '_')}_collision",
                )
    return _freeze(result)


class ConsoleRegistry:
    """Validated immutable registry of components and supported targets."""

    __slots__ = (
        "source_path",
        "registry_version",
        "sources",
        "components",
        "targets",
        "_components",
        "_component_aliases",
        "_component_order",
        "_targets",
        "_target_aliases",
        "_target_components",
        "_sealed",
    )

    def __setattr__(self, name: str, value: Any) -> None:
        if getattr(self, "_sealed", False):
            raise AttributeError("ConsoleRegistry is immutable")
        object.__setattr__(self, name, value)

    def __init__(self, data: Mapping[str, Any], *, source_path: Path | None = None) -> None:
        if not isinstance(data, Mapping):
            raise ConsoleRegistryError(
                "console registry root must be an object",
                code="invalid_registry_root",
            )
        _validate_json_value(data)
        if data.get("schema") != SCHEMA_ID:
            raise ConsoleRegistryError(
                f"unsupported console registry schema {data.get('schema')!r}",
                code="unsupported_schema",
            )
        self.source_path = source_path
        self.registry_version = _validate_positive_int(
            data.get("registry_version"), "registry_version"
        )
        raw_sources = data.get("sources", {})
        if not isinstance(raw_sources, Mapping):
            raise ConsoleRegistryError(
                "registry sources must be an object",
                code="invalid_sources",
            )
        for source_id, source in raw_sources.items():
            if not _SOURCE_ID_RE.fullmatch(source_id) or not isinstance(source, Mapping):
                raise ConsoleRegistryError(
                    f"invalid source record {source_id!r}",
                    code="invalid_source_record",
                )
            for key in ("repository", "revision", "license", "reuse_mode"):
                if (
                    not isinstance(source.get(key), str)
                    or not source[key].strip()
                ):
                    raise ConsoleRegistryError(
                        f"source {source_id!r} requires non-empty {key}",
                        code="invalid_source_record",
                    )
            files = source.get("files")
            if (
                not isinstance(files, Sequence)
                or isinstance(files, str)
                or not files
                or any(
                    not isinstance(path, str) or not path.strip()
                    for path in files
                )
                or len(files) != len(set(files))
            ):
                raise ConsoleRegistryError(
                    f"source {source_id!r} requires unique inspected file paths",
                    code="invalid_source_record",
                )
        self.sources = _freeze(raw_sources)

        raw_components = data.get("components")
        raw_targets = data.get("targets")
        for label, values in (("components", raw_components), ("targets", raw_targets)):
            if (
                not isinstance(values, Sequence)
                or isinstance(values, str)
                or not values
                or any(not isinstance(value, Mapping) for value in values)
            ):
                raise ConsoleRegistryError(
                    f"registry {label} must be a non-empty sequence of objects",
                    code=f"invalid_{label}",
                )

        components: list[ConsoleComponent] = []
        component_ids: set[str] = set()
        component_aliases: dict[str, str] = {}
        for raw in raw_components:
            component = self._parse_component(raw)
            if component.component_id in component_ids:
                raise ConsoleRegistryError(
                    f"duplicate component {component.component_id!r}",
                    code="duplicate_component",
                )
            component_ids.add(component.component_id)
            components.append(component)
            for alias in (component.component_id, *component.aliases):
                normalized = normalize_console_token(alias)
                owner = component_aliases.get(normalized)
                if owner is not None and owner != component.component_id:
                    raise ConsoleRegistryError(
                        f"alias {normalized!r} already belongs to {owner!r}",
                        code="alias_collision",
                    )
                component_aliases[normalized] = component.component_id
        self.components = tuple(components)
        self._components = MappingProxyType(
            {component.component_id: component for component in components}
        )
        self._component_aliases = MappingProxyType(component_aliases)
        self._component_order = MappingProxyType(
            {component.component_id: index for index, component in enumerate(components)}
        )
        for component in components:
            for base_id in component.compatible_bases:
                base = self._components.get(base_id)
                if base is None or base.kind != "base":
                    raise ConsoleRegistryError(
                        f"component {component.component_id!r} references invalid base "
                        f"{base_id!r}",
                        code="unknown_compatible_base",
                    )

        targets: list[ConsoleTarget] = []
        target_aliases: dict[str, str] = {}
        target_components: dict[tuple[str, ...], str] = {}
        for raw in raw_targets:
            target = self._parse_target(raw)
            if target.target_id in {item.target_id for item in targets}:
                raise ConsoleRegistryError(
                    f"duplicate target {target.target_id!r}", code="duplicate_target"
                )
            if target.component_ids in target_components:
                raise ConsoleRegistryError(
                    f"duplicate target composition {target.component_ids!r}",
                    code="duplicate_target_composition",
                )
            target_components[target.component_ids] = target.target_id
            targets.append(target)
            for alias in (target.target_id, target.display_name, *target.aliases):
                normalized = normalize_console_token(alias)
                owner = target_aliases.get(normalized)
                if owner is not None and owner != target.target_id:
                    raise ConsoleRegistryError(
                        f"target alias {normalized!r} already belongs to {owner!r}",
                        code="alias_collision",
                    )
                target_aliases[normalized] = target.target_id
        self.targets = tuple(targets)
        self._targets = MappingProxyType({target.target_id: target for target in targets})
        self._target_aliases = MappingProxyType(target_aliases)
        self._target_components = MappingProxyType(target_components)
        object.__setattr__(self, "_sealed", True)

    @classmethod
    def from_dict(
        cls, data: Mapping[str, Any], *, source_path: Path | None = None
    ) -> "ConsoleRegistry":
        return cls(data, source_path=source_path)

    @classmethod
    def load(cls, path: str | Path = DEFAULT_REGISTRY_PATH) -> "ConsoleRegistry":
        registry_path = Path(path)
        if registry_path.stat().st_size > 2_000_000:
            raise ConsoleRegistryError("console registry exceeds 2 MB", code="registry_too_large")

        def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            result: dict[str, Any] = {}
            for key, value in pairs:
                if key in result:
                    raise ConsoleRegistryError(
                        f"duplicate JSON key {key!r}", code="duplicate_json_key"
                    )
                result[key] = value
            return result

        def reject_non_finite_number(value: str) -> None:
            raise ConsoleRegistryError(
                "registry contains a non-finite JSON number",
                code="non_finite_json_number",
            )

        with registry_path.open("r", encoding="utf-8") as handle:
            data = json.load(
                handle,
                object_pairs_hook=reject_duplicate_keys,
                parse_constant=reject_non_finite_number,
            )
        if not isinstance(data, Mapping):
            raise ConsoleRegistryError("console registry root must be an object")
        return cls.from_dict(data, source_path=registry_path)

    def _parse_component(self, raw: Mapping[str, Any]) -> ConsoleComponent:
        component_id = raw.get("id")
        if (
            not isinstance(component_id, str)
            or not _ID_RE.fullmatch(component_id)
            or "+" in component_id
        ):
            raise ConsoleRegistryError(
                f"invalid component id {component_id!r}", code="invalid_component_id"
            )
        kind = raw.get("kind")
        if kind not in {"base", "addon"}:
            raise ConsoleRegistryError(
                f"component {component_id!r} has invalid kind {kind!r}",
                code="invalid_component_kind",
            )
        family = raw.get("family")
        if not isinstance(family, str) or not family:
            raise ConsoleRegistryError(
                f"component {component_id!r} needs a family",
                code="invalid_component_family",
            )
        display_name = raw.get("display_name")
        if not isinstance(display_name, str) or not display_name:
            raise ConsoleRegistryError(
                f"component {component_id!r} needs a display name",
                code="invalid_display_name",
            )
        raw_aliases = raw.get("aliases", [])
        raw_compatible_bases = raw.get("compatible_bases", [])
        for label, values in (
            ("aliases", raw_aliases),
            ("compatible_bases", raw_compatible_bases),
        ):
            if (
                not isinstance(values, Sequence)
                or isinstance(values, str)
                or any(not isinstance(value, str) or not value for value in values)
                or len(values) != len(set(values))
            ):
                raise ConsoleRegistryError(
                    f"component {component_id!r} {label} must contain unique strings",
                    code=f"invalid_component_{label}",
                )
        normalized_aliases = [normalize_console_token(alias) for alias in raw_aliases]
        if any(not alias for alias in normalized_aliases):
            raise ConsoleRegistryError(
                f"component {component_id!r} aliases must normalize to non-empty tokens",
                code="invalid_component_aliases",
            )
        hardware = raw.get("hardware_envelope", {})
        if not isinstance(hardware, Mapping):
            raise ConsoleRegistryError(f"component {component_id!r} hardware must be a mapping")
        domain_groups = {
            label: hardware.get(label)
            for label in (
                "display_domains",
                "resource_domains",
                "compute_domains",
                "audio_domains",
            )
        }
        for label, values in domain_groups.items():
            if (
                not isinstance(values, Sequence)
                or isinstance(values, str)
                or any(not isinstance(value, Mapping) for value in values)
            ):
                raise ConsoleRegistryError(
                    f"component {component_id!r} {label} must be a sequence of objects",
                    code="invalid_domain_list",
                )
        display = tuple(
            DisplayDomain.from_dict(domain, component_id)
            for domain in domain_groups["display_domains"]
        )
        resource = tuple(
            CapabilityDomain.from_dict(domain, component_id)
            for domain in domain_groups["resource_domains"]
        )
        resources_by_id = {domain.domain_id: domain for domain in resource}
        for display_domain in display:
            graphics = display_domain.capabilities["graphics"]
            vram_resource_id = graphics.get("vram_resource")
            vram_resource = resources_by_id.get(vram_resource_id)
            if vram_resource is None:
                raise ConsoleRegistryError(
                    f"display {display_domain.domain_id!r} references unknown VRAM "
                    f"resource {vram_resource_id!r}",
                    code="unknown_vram_resource",
                )
            allowed_vram_kinds = (
                {"video_memory", "pattern_memory"}
                if display_domain.kind == "tilemap_vdp"
                else {"video_memory"}
            )
            if vram_resource.kind not in allowed_vram_kinds:
                raise ConsoleRegistryError(
                    f"display {display_domain.domain_id!r} links non-video resource "
                    f"{vram_resource_id!r}",
                    code="invalid_vram_resource_kind",
                )
            if vram_resource.capabilities.get("bytes") != graphics.get("vram_bytes"):
                raise ConsoleRegistryError(
                    f"display {display_domain.domain_id!r} VRAM size disagrees with "
                    f"resource {vram_resource_id!r}",
                    code="vram_resource_size_mismatch",
                )
            if display_domain.kind == "framebuffer_vdp" and (
                vram_resource.capabilities.get("banks")
                != graphics.get("framebuffer_banks")
            ):
                raise ConsoleRegistryError(
                    f"display {display_domain.domain_id!r} framebuffer bank count "
                    "disagrees with its resource",
                    code="framebuffer_resource_bank_mismatch",
                )
            palettes = graphics["palettes"]
            palette_resource_id = palettes.get("resource")
            palette_resource = resources_by_id.get(palette_resource_id)
            if palette_resource is None:
                raise ConsoleRegistryError(
                    f"display {display_domain.domain_id!r} references unknown palette "
                    f"resource {palette_resource_id!r}",
                    code="unknown_palette_resource",
                )
            if palette_resource.kind not in {"color_memory", "color_registers"}:
                raise ConsoleRegistryError(
                    f"display {display_domain.domain_id!r} links non-color resource "
                    f"{palette_resource_id!r}",
                    code="invalid_palette_resource_kind",
                )
            if palette_resource.capabilities.get("entries") != palettes.get("entries"):
                raise ConsoleRegistryError(
                    f"display {display_domain.domain_id!r} palette entries disagree "
                    f"with resource {palette_resource_id!r}",
                    code="palette_resource_entry_mismatch",
                )
            resource_word_bits = palette_resource.capabilities.get("word_bits")
            resource_bytes = palette_resource.capabilities.get("bytes")
            if resource_word_bits is not None and resource_bytes is not None and (
                palettes["entries"] * resource_word_bits // 8 != resource_bytes
            ):
                raise ConsoleRegistryError(
                    f"palette resource {palette_resource_id!r} byte geometry is inconsistent",
                    code="palette_resource_size_mismatch",
                )
            resource_color_bits = palette_resource.capabilities.get("color_bits")
            if resource_color_bits is not None:
                channel_bits = palettes.get("channel_bits")
                if (
                    not isinstance(channel_bits, Sequence)
                    or isinstance(channel_bits, str)
                    or not channel_bits
                    or any(
                        isinstance(bits, bool) or not isinstance(bits, int) or bits <= 0
                        for bits in channel_bits
                    )
                    or sum(channel_bits) != resource_color_bits
                    or palettes.get("master_colors") != 2 ** resource_color_bits
                    or resource_word_bits is None
                    or resource_word_bits < resource_color_bits
                ):
                    raise ConsoleRegistryError(
                        f"display {display_domain.domain_id!r} color-space geometry "
                        "disagrees with its palette resource",
                        code="palette_resource_color_geometry_mismatch",
                    )
            for pixel_format in graphics.get("pixel_formats", ()):
                color_model = pixel_format["color_model"]
                if color_model["kind"] != "indexed_palette":
                    continue
                if color_model["palette_resource"] != palette_resource_id:
                    raise ConsoleRegistryError(
                        f"pixel format {pixel_format['id']!r} references a different "
                        "palette resource than its display",
                        code="pixel_format_palette_resource_mismatch",
                    )
                index_bits = pixel_format.get(
                    "palette_index_bits", pixel_format.get("bits_per_pixel")
                )
                if 2 ** index_bits < palettes["entries"]:
                    raise ConsoleRegistryError(
                        f"pixel format {pixel_format['id']!r} cannot address every "
                        "palette entry",
                        code="pixel_format_palette_capacity_underflow",
                    )
        compute = tuple(
            CapabilityDomain.from_dict(domain, component_id)
            for domain in domain_groups["compute_domains"]
        )
        audio = tuple(
            CapabilityDomain.from_dict(domain, component_id)
            for domain in domain_groups["audio_domains"]
        )
        all_ids = [domain.domain_id for domains in (display, resource, compute, audio) for domain in domains]
        if len(all_ids) != len(set(all_ids)):
            raise ConsoleRegistryError(
                f"component {component_id!r} contains duplicate domains",
                code="duplicate_domain",
            )
        if kind == "base" and not display:
            raise ConsoleRegistryError(
                f"base component {component_id!r} needs a display domain",
                code="missing_display_domain",
            )
        raw_provenance = raw.get("provenance", [])
        if (
            not isinstance(raw_provenance, Sequence)
            or isinstance(raw_provenance, str)
            or not raw_provenance
            or any(not isinstance(source, str) or not source for source in raw_provenance)
            or len(raw_provenance) != len(set(raw_provenance))
        ):
            raise ConsoleRegistryError(
                f"component {component_id!r} provenance must contain unique source ids",
                code="invalid_provenance",
            )
        provenance = tuple(raw_provenance)
        unknown_sources = sorted(set(provenance) - set(self.sources))
        if unknown_sources:
            raise ConsoleRegistryError(
                f"component {component_id!r} references unknown provenance: "
                f"{', '.join(unknown_sources)}",
                code="unknown_provenance",
            )
        format_contracts = raw.get("format_contracts", {})
        policy_defaults = raw.get("policy_defaults", {})
        integrations = raw.get("integrations", {})
        for label, value in (
            ("format_contracts", format_contracts),
            ("policy_defaults", policy_defaults),
            ("integrations", integrations),
        ):
            if not isinstance(value, Mapping):
                raise ConsoleRegistryError(
                    f"component {component_id!r} {label} must be a mapping",
                    code=f"invalid_{label}",
                )
        _validate_policy_defaults(
            policy_defaults,
            f"components.{component_id}.policy_defaults",
            require_tiers=True,
        )
        _validate_policy_against_displays(
            policy_defaults,
            display,
            f"components.{component_id}.policy_defaults",
        )
        framebuffer_formats = {
            pixel_format["id"]
            for domain in display
            if domain.kind == "framebuffer_vdp"
            for pixel_format in domain.capabilities["graphics"].get("pixel_formats", ())
        }
        if framebuffer_formats:
            contract_formats = format_contracts.get("framebuffer")
            if (
                not isinstance(contract_formats, Sequence)
                or isinstance(contract_formats, str)
                or any(
                    not isinstance(format_id, str) or not format_id
                    for format_id in contract_formats
                )
                or len(contract_formats) != len(set(contract_formats))
                or set(contract_formats) != framebuffer_formats
            ):
                raise ConsoleRegistryError(
                    f"component {component_id!r} framebuffer format contract does "
                    "not match its display pixel formats",
                    code="framebuffer_format_contract_mismatch",
                )
        return ConsoleComponent(
            component_id=component_id,
            display_name=display_name,
            kind=kind,
            family=family,
            aliases=tuple(raw_aliases),
            compatible_bases=tuple(raw_compatible_bases),
            display_domains=display,
            resource_domains=resource,
            compute_domains=compute,
            audio_domains=audio,
            format_contracts=_freeze(format_contracts),
            policy_defaults=_freeze(policy_defaults),
            integrations=_freeze(integrations),
            provenance=provenance,
        )

    def _parse_target(self, raw: Mapping[str, Any]) -> ConsoleTarget:
        target_id = raw.get("id")
        if not isinstance(target_id, str) or not _ID_RE.fullmatch(target_id):
            raise ConsoleRegistryError(
                f"invalid target id {target_id!r}", code="invalid_target_id"
            )
        display_name = raw.get("display_name")
        if not isinstance(display_name, str) or not display_name:
            raise ConsoleRegistryError(
                f"target {target_id!r} needs a display name",
                code="invalid_display_name",
            )
        raw_components = raw.get("components")
        if (
            not isinstance(raw_components, Sequence)
            or isinstance(raw_components, str)
            or not raw_components
            or any(not isinstance(item, str) or not item for item in raw_components)
        ):
            raise InvalidConsoleTargetError(
                f"target {target_id!r} components must contain ids",
                code="invalid_target_components",
            )
        raw_component_ids = tuple(raw_components)
        if len(raw_component_ids) != len(set(raw_component_ids)):
            raise InvalidConsoleTargetError(
                f"target {target_id!r} repeats a component", code="duplicate_component"
            )
        missing = sorted(set(raw_component_ids) - set(self._components))
        if missing:
            raise InvalidConsoleTargetError(
                f"target {target_id!r} references unknown components: {', '.join(missing)}",
                code="unknown_component",
            )
        component_ids = tuple(
            sorted(raw_component_ids, key=lambda item: self._component_order[item])
        )
        canonical_target_id = "+".join(component_ids)
        if target_id != canonical_target_id:
            raise InvalidConsoleTargetError(
                f"target id {target_id!r} does not match canonical component id "
                f"{canonical_target_id!r}",
                code="target_id_component_mismatch",
            )
        bases = [item for item in component_ids if self._components[item].kind == "base"]
        if len(bases) != 1:
            raise InvalidConsoleTargetError(
                f"target {target_id!r} must contain exactly one base console",
                code="missing_base" if not bases else "multiple_bases",
            )
        base_id = bases[0]
        for component_id in component_ids:
            component = self._components[component_id]
            if component.kind == "addon" and base_id not in component.compatible_bases:
                raise InvalidConsoleTargetError(
                    f"add-on {component_id!r} is not compatible with {base_id!r}",
                    code="incompatible_addon",
                )
        components = tuple(self._components[item] for item in component_ids)
        display = tuple(domain for item in components for domain in item.display_domains)
        composition_policy = raw.get("composition_policy")
        if composition_policy is not None and (
            not isinstance(composition_policy, str) or not composition_policy.strip()
        ):
            raise InvalidConsoleTargetError(
                f"target {target_id!r} composition_policy must be a non-empty string or null",
                code="invalid_composition_policy",
            )
        if len(display) > 1 and composition_policy is None:
            raise InvalidConsoleTargetError(
                f"target {target_id!r} needs an explicit display composition policy",
                code="missing_composition_policy",
            )
        default_display = raw.get("default_display_domain")
        if default_display is not None and (
            not isinstance(default_display, str) or not default_display
        ):
            raise InvalidConsoleTargetError(
                f"target {target_id!r} default display domain must be a string or null",
                code="invalid_default_display_domain",
            )
        display_ids = tuple(domain.domain_id for domain in display)
        if default_display is not None and default_display not in display_ids:
            raise InvalidConsoleTargetError(
                f"target {target_id!r} default display domain is unknown",
                code="unknown_default_display_domain",
            )
        resource = tuple(domain for item in components for domain in item.resource_domains)
        compute = tuple(domain for item in components for domain in item.compute_domains)
        audio = tuple(domain for item in components for domain in item.audio_domains)
        policy_overrides = raw.get("policy_defaults", {})
        if not isinstance(policy_overrides, Mapping):
            raise InvalidConsoleTargetError(
                f"target {target_id!r} policy_defaults must be a mapping",
                code="invalid_policy_defaults",
            )
        _validate_policy_defaults(
            policy_overrides,
            f"targets.{target_id}.policy_defaults",
            require_tiers=False,
        )
        effective_policy = _merge_mappings(
            [*(item.policy_defaults for item in components), policy_overrides]
        )
        _validate_policy_defaults(
            effective_policy,
            f"targets.{target_id}.effective_policy",
            require_tiers=True,
        )
        _validate_policy_against_displays(
            effective_policy,
            display,
            f"targets.{target_id}.effective_policy",
        )
        raw_aliases = raw.get("aliases", [])
        if (
            not isinstance(raw_aliases, Sequence)
            or isinstance(raw_aliases, str)
            or any(not isinstance(alias, str) or not alias for alias in raw_aliases)
            or len(raw_aliases) != len(set(raw_aliases))
        ):
            raise InvalidConsoleTargetError(
                f"target {target_id!r} aliases must contain unique strings",
                code="invalid_target_aliases",
            )
        normalized_aliases = [normalize_console_token(alias) for alias in raw_aliases]
        if any(not alias for alias in normalized_aliases):
            raise InvalidConsoleTargetError(
                f"target {target_id!r} aliases must normalize to non-empty tokens",
                code="invalid_target_aliases",
            )
        return ConsoleTarget(
            target_id=target_id,
            registry_version=self.registry_version,
            display_name=display_name,
            component_ids=component_ids,
            aliases=tuple(raw_aliases),
            composition_policy=composition_policy,
            default_display_domain=default_display,
            display_domains=display,
            resource_domains=resource,
            compute_domains=compute,
            audio_domains=audio,
            format_contracts=_merge_disjoint_mappings(
                (item.format_contracts for item in components),
                namespace="format_contracts",
            ),
            policy_defaults=effective_policy,
            policy_overrides=_freeze(policy_overrides),
            integrations=_merge_disjoint_mappings(
                (item.integrations for item in components),
                namespace="integrations",
            ),
            provenance=tuple(dict.fromkeys(source for item in components for source in item.provenance)),
        )

    def resolve_component(self, value: str) -> ConsoleComponent:
        normalized = normalize_console_token(value)
        component_id = self._component_aliases.get(normalized)
        if component_id is None:
            available = ", ".join(sorted(self._components))
            raise UnknownConsoleError(
                f"unknown console component {value!r}; available: {available}"
            )
        return self._components[component_id]

    def resolve_target(self, value: str | Sequence[str]) -> ConsoleTarget:
        if isinstance(value, str):
            normalized = normalize_console_token(value)
            target_id = self._target_aliases.get(normalized)
            if target_id is not None:
                return self._targets[target_id]
            if "+" not in value:
                available = ", ".join(sorted(self._targets))
                raise UnknownConsoleError(
                    f"unknown console target {value!r}; available: {available}"
                )
            values = tuple(part.strip() for part in value.split("+") if part.strip())
        else:
            values = tuple(value)
        return self.compose_target(*values)

    def compose_target(self, *components: str) -> ConsoleTarget:
        resolved = tuple(self.resolve_component(value).component_id for value in components)
        if len(resolved) != len(set(resolved)):
            raise InvalidConsoleTargetError(
                "a console component was provided more than once",
                code="duplicate_component",
            )
        ordered = tuple(sorted(resolved, key=lambda item: self._component_order[item]))
        target_id = self._target_components.get(ordered)
        if target_id is None:
            bases = [item for item in ordered if self._components[item].kind == "base"]
            code = "missing_base" if not bases else "unsupported_composition"
            raise InvalidConsoleTargetError(
                f"unsupported console composition: {' + '.join(ordered) or '(empty)'}",
                code=code,
            )
        return self._targets[target_id]

    def get_component(self, component_id: str) -> ConsoleComponent:
        return self._components[component_id]

    def get_target(self, target_id: str) -> ConsoleTarget:
        return self._targets[target_id]

    def to_dict(self) -> dict[str, Any]:
        def input_domain(domain: CapabilityDomain) -> dict[str, Any]:
            result = domain.to_dict()
            result.pop("owner", None)
            return result

        return {
            "schema": SCHEMA_ID,
            "registry_version": self.registry_version,
            "sources": _thaw(self.sources),
            "components": [
                {
                    "id": component.component_id,
                    "display_name": component.display_name,
                    "kind": component.kind,
                    "family": component.family,
                    "aliases": list(component.aliases),
                    "compatible_bases": list(component.compatible_bases),
                    "hardware_envelope": {
                        "display_domains": [input_domain(domain) for domain in component.display_domains],
                        "resource_domains": [input_domain(domain) for domain in component.resource_domains],
                        "compute_domains": [input_domain(domain) for domain in component.compute_domains],
                        "audio_domains": [input_domain(domain) for domain in component.audio_domains],
                    },
                    "format_contracts": _thaw(component.format_contracts),
                    "policy_defaults": _thaw(component.policy_defaults),
                    "integrations": _thaw(component.integrations),
                    "provenance": list(component.provenance),
                }
                for component in self.components
            ],
            "targets": [
                {
                    "id": target.target_id,
                    "display_name": target.display_name,
                    "components": list(target.component_ids),
                    "aliases": list(target.aliases),
                    "composition_policy": target.composition_policy,
                    "default_display_domain": target.default_display_domain,
                    "policy_defaults": _thaw(target.policy_overrides),
                }
                for target in self.targets
            ],
        }


@lru_cache(maxsize=1)
def get_console_registry() -> ConsoleRegistry:
    """Load and cache ARDK's canonical console registry."""
    return ConsoleRegistry.load()


def get_console_target(value: str | Sequence[str]) -> ConsoleTarget:
    """Resolve a canonical target, friendly alias, or component expression."""
    return get_console_registry().resolve_target(value)


def compose_console_target(*components: str) -> ConsoleTarget:
    """Compose an explicitly supported base-plus-add-on target."""
    return get_console_registry().compose_target(*components)


def get_plane_map_capabilities(
    target: str | Sequence[str],
    display_domain: str | None = None,
) -> PlaneMapCapabilities:
    """Resolve one target's validated tile-plane map and fragment limits."""
    return get_console_target(target).plane_map_capabilities(display_domain)


__all__ = [
    "SCHEMA_ID",
    "TARGET_SCHEMA_ID",
    "DEFAULT_REGISTRY_PATH",
    "ConsoleRegistryError",
    "UnknownConsoleError",
    "InvalidConsoleTargetError",
    "AmbiguousDisplayDomainError",
    "CapabilityDomain",
    "DisplayDomain",
    "PlaneMapFragmentLayout",
    "PlaneMapCapabilities",
    "LegacyTileGraphics",
    "ConsoleComponent",
    "ConsoleTarget",
    "ConsoleRegistry",
    "normalize_console_token",
    "canonical_json",
    "get_console_registry",
    "get_console_target",
    "compose_console_target",
    "get_plane_map_capabilities",
]
