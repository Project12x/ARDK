"""Deterministic role-aware VIC-II tile lookup-table bundles.

This module turns small, semantic-role-aware 8x8 tile samples into one
deduplicated VIC-II multicolor charset plus fixed-stride lookup tables.  It is
deliberately generic: a caller supplies named display profiles and synthetic or
project-owned samples; this module neither knows nor infers game, ROM, room, or
map data.

Each lookup key is ``(profile_id, attribute_role, tile_id)`` where
``attribute_role`` is one of four explicit variants and ``tile_id`` is an
8-bit value.  The role-aware screen optimizer remains the authority for legal
VIC-II packing.  This wrapper only fixes the profile-wide colors, deduplicates
the resulting character bytes globally, and lays out the target-facing tables
deterministically.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Sequence

from PIL import Image

from .c64_export import C64_CHARACTER_BYTES, C64_MAX_CHARACTERS
from .c64_screen_bakeoff import C64RolePattern, optimize_c64_role_screen
from .palette_converter import C64_PALETTE


C64_TILE_LUT_SCHEMA = "ardk.c64-role-tile-lut.v1"
C64_TILE_LUT_GENERATOR_VERSION = "1.1.0"
C64_TILE_LUT_ALGORITHM = "role-aware-vicii-mixed-mode-tile-lut.v1"
C64_TILE_LUT_ATTRIBUTE_ROLE_COUNT = 4
C64_TILE_LUT_TILE_ID_COUNT = 256
C64_TILE_LUT_ENTRIES_PER_PROFILE = (
    C64_TILE_LUT_ATTRIBUTE_ROLE_COUNT * C64_TILE_LUT_TILE_ID_COUNT
)
C64_TILE_LUT_CHARSET_BYTES = C64_MAX_CHARACTERS * C64_CHARACTER_BYTES
C64_TILE_LUT_PROFILE_DESCRIPTOR_BYTES = 3
C64_TILE_LUT_MAX_PROFILES = 256


class C64TileLutError(ValueError):
    """Raised when a tile-LUT request cannot produce a legal stable bundle."""


def _uint(value: Any, maximum: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= maximum:
        raise C64TileLutError(f"{field} must be an integer in the range 0-{maximum}")
    return value


def _profile_id(value: Any, field: str = "profile_id") -> str:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise C64TileLutError(f"{field} must be a non-empty string without NUL characters")
    return value


def _canonical_json_bytes(value: Any) -> bytes:
    """Return stable UTF-8 JSON for hashable metadata and configuration."""
    return (
        json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    """Return a lowercase SHA-256 digest for one emitted artifact."""
    return hashlib.sha256(data).hexdigest()


def _normalize_palette(palette: Sequence[tuple[int, int, int]]) -> tuple[tuple[int, int, int], ...]:
    normalized = tuple(tuple(int(channel) for channel in color) for color in palette)
    if len(normalized) != 16:
        raise C64TileLutError("C64 palette must contain exactly 16 RGB colors")
    if any(
        len(color) != 3 or any(channel < 0 or channel > 255 for channel in color)
        for color in normalized
    ):
        raise C64TileLutError("C64 palette colors must be RGB triples in the range 0-255")
    return normalized


@dataclass(frozen=True, order=True)
class C64TileLutKey:
    """One fixed-stride C64 background tile lookup key."""

    profile_id: str
    attribute_role: int
    tile_id: int

    def __post_init__(self) -> None:
        _profile_id(self.profile_id)
        _uint(self.attribute_role, C64_TILE_LUT_ATTRIBUTE_ROLE_COUNT - 1, "attribute_role")
        _uint(self.tile_id, C64_TILE_LUT_TILE_ID_COUNT - 1, "tile_id")

    @property
    def entry_index(self) -> int:
        """Return the fixed per-profile entry index for this key."""
        return self.attribute_role * C64_TILE_LUT_TILE_ID_COUNT + self.tile_id

    def to_dict(self) -> dict[str, Any]:
        """Return a stable JSON-compatible key descriptor."""
        return {
            "profile_id": self.profile_id,
            "attribute_role": self.attribute_role,
            "tile_id": self.tile_id,
        }


@dataclass(frozen=True)
class C64TileLutVariant:
    """Role mapping and local-color policy for one attribute-role variant.

    ``role_patterns`` accepts the same semantic source-role IDs and
    :class:`C64RolePattern` values as :func:`optimize_c64_role_screen`.
    Role IDs are normalized into an immutable ascending mapping, so equivalent
    caller dictionaries cannot affect emitted byte order.
    """

    role_patterns: Mapping[int, C64RolePattern]
    local_role_priorities: Sequence[tuple[int, int]] = ()
    allow_split_role_pairs: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.role_patterns, Mapping) or not self.role_patterns:
            raise C64TileLutError("role_patterns must be a non-empty mapping")
        normalized_patterns: dict[int, C64RolePattern] = {}
        for role, pattern in self.role_patterns.items():
            role_id = _uint(role, 255, "role_patterns role")
            if not isinstance(pattern, C64RolePattern):
                raise C64TileLutError("role_patterns values must be C64RolePattern instances")
            normalized_patterns[role_id] = pattern

        normalized_priorities: list[tuple[int, int]] = []
        seen_roles: set[int] = set()
        try:
            priorities = tuple(self.local_role_priorities)
        except TypeError as exc:
            raise C64TileLutError("local_role_priorities must be a sequence of role/color pairs") from exc
        for index, priority in enumerate(priorities):
            if not isinstance(priority, Sequence) or len(priority) != 2:
                raise C64TileLutError(
                    f"local_role_priorities[{index}] must be a two-item role/color pair"
                )
            role_id = _uint(priority[0], 255, f"local_role_priorities[{index}] role")
            color = _uint(priority[1], 7, f"local_role_priorities[{index}] color")
            if role_id in seen_roles:
                raise C64TileLutError(f"duplicate local-role priority: {role_id}")
            seen_roles.add(role_id)
            normalized_priorities.append((role_id, color))
        if not isinstance(self.allow_split_role_pairs, bool):
            raise C64TileLutError("allow_split_role_pairs must be a boolean")

        object.__setattr__(
            self,
            "role_patterns",
            MappingProxyType(dict(sorted(normalized_patterns.items()))),
        )
        object.__setattr__(self, "local_role_priorities", tuple(normalized_priorities))

    def to_dict(self) -> dict[str, Any]:
        """Return the target-affecting variant configuration in stable order."""
        return {
            "allow_split_role_pairs": self.allow_split_role_pairs,
            "local_role_priorities": [list(pair) for pair in self.local_role_priorities],
            "role_patterns": [
                {
                    "role": role,
                    "width_pairs": pattern.width_pairs,
                    "height_pixels": pattern.height_pixels,
                    "colors": list(pattern.colors),
                }
                for role, pattern in self.role_patterns.items()
            ],
        }


@dataclass(frozen=True)
class C64TileLutProfile:
    """One fixed global VIC-II palette context with four tile variants.

    A profile fixes ``$D021/$D022/$D023`` for every tile selected through it.
    The per-cell color byte remains in the emitted color LUT.  Exactly four
    variants are required because the lookup ABI reserves attribute roles 0-3.
    """

    profile_id: str
    background: int
    shared_colors: Sequence[int]
    variants: Sequence[C64TileLutVariant]
    local_candidates: Sequence[int] = tuple(range(8))

    def __post_init__(self) -> None:
        _profile_id(self.profile_id)
        background = _uint(self.background, 15, "background")
        try:
            shared_colors = tuple(self.shared_colors)
        except TypeError as exc:
            raise C64TileLutError("shared_colors must contain exactly two colors") from exc
        if len(shared_colors) != 2:
            raise C64TileLutError("shared_colors must contain exactly two colors")
        shared = tuple(sorted(_uint(color, 15, "shared color") for color in shared_colors))
        if shared[0] == shared[1] or background in shared:
            raise C64TileLutError(
                "background and shared_colors must define three distinct VIC-II colors"
            )

        try:
            variants = tuple(self.variants)
        except TypeError as exc:
            raise C64TileLutError("variants must be a sequence of four C64TileLutVariant values") from exc
        if len(variants) != C64_TILE_LUT_ATTRIBUTE_ROLE_COUNT:
            raise C64TileLutError(
                f"variants must contain exactly {C64_TILE_LUT_ATTRIBUTE_ROLE_COUNT} entries"
            )
        if any(not isinstance(variant, C64TileLutVariant) for variant in variants):
            raise C64TileLutError("variants must contain only C64TileLutVariant instances")

        try:
            local_candidates = tuple(self.local_candidates)
        except TypeError as exc:
            raise C64TileLutError("local_candidates must be a non-empty sequence") from exc
        normalized_locals = tuple(sorted({_uint(color, 7, "local candidate") for color in local_candidates}))
        if not normalized_locals:
            raise C64TileLutError("local_candidates must be a non-empty sequence")

        object.__setattr__(self, "background", background)
        object.__setattr__(self, "shared_colors", shared)
        object.__setattr__(self, "variants", variants)
        object.__setattr__(self, "local_candidates", normalized_locals)

    def configuration(self) -> dict[str, Any]:
        """Return the profile configuration that affects target output."""
        return {
            "profile_id": self.profile_id,
            "background": self.background,
            "shared_colors": list(self.shared_colors),
            "local_candidates": list(self.local_candidates),
            "variants": [variant.to_dict() for variant in self.variants],
        }


@dataclass(frozen=True)
class C64TileLutSample:
    """One source tile and semantic role map for a :class:`C64TileLutKey`.

    The target is one 8x8 multicolor character.  Source artwork is normalized
    to RGB and role maps are normalized to their raw 8-bit values before
    duplicate-key comparison; alpha and palette-object identity are therefore
    not part of the target ABI.
    """

    key: C64TileLutKey
    image: Image.Image
    role_map: Image.Image
    target_mode: str = "multicolor"
    hires_color: int = 1
    hires_background_role: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.key, C64TileLutKey):
            raise C64TileLutError("sample key must be a C64TileLutKey")
        if not isinstance(self.image, Image.Image) or not isinstance(self.role_map, Image.Image):
            raise C64TileLutError("sample image and role_map must be Pillow Image values")
        if self.image.size != (8, 8) or self.role_map.size != (8, 8):
            raise C64TileLutError("tile samples and role maps must be exactly 8x8 pixels")
        if self.role_map.mode not in ("L", "P"):
            raise C64TileLutError("tile role maps must be 8-bit L or P images")
        if self.target_mode not in ("multicolor", "hires"):
            raise C64TileLutError("target_mode must be 'multicolor' or 'hires'")
        _uint(self.hires_color, 7, "hires_color")
        _uint(self.hires_background_role, 255, "hires_background_role")


@dataclass(frozen=True)
class C64TileLutProfileDescriptor:
    """Host-visible descriptor for one profile's fixed target-table slice."""

    profile_id: str
    profile_index: int
    lookup_offset: int
    background: int
    shared_colors: tuple[int, int]
    sample_count: int
    configuration_sha256: str
    lookup_sha256: str
    sample_fingerprint_sha256: str

    def to_dict(self) -> dict[str, Any]:
        """Return a stable JSON-compatible descriptor."""
        return {
            "profile_id": self.profile_id,
            "profile_index": self.profile_index,
            "lookup_offset": self.lookup_offset,
            "entry_count": C64_TILE_LUT_ENTRIES_PER_PROFILE,
            "background": self.background,
            "shared_colors": list(self.shared_colors),
            "sample_count": self.sample_count,
            "configuration_sha256": self.configuration_sha256,
            "lookup_sha256": self.lookup_sha256,
            "sample_fingerprint_sha256": self.sample_fingerprint_sha256,
        }


@dataclass(frozen=True)
class C64TileLutBundle:
    """Deterministic target assets and metadata for all declared profiles."""

    charset: bytes
    character_lut: bytes
    color_lut: bytes
    validity_lut: bytes
    profile_descriptor_table: bytes
    profiles: tuple[C64TileLutProfileDescriptor, ...]
    character_count: int
    sample_count: int
    mapped_entry_count: int
    input_fingerprint_sha256: str

    def __post_init__(self) -> None:
        if len(self.charset) != C64_TILE_LUT_CHARSET_BYTES:
            raise C64TileLutError("charset must be exactly 2 KiB (256 VIC-II characters)")
        if not 0 <= self.character_count <= C64_MAX_CHARACTERS:
            raise C64TileLutError("character_count must be in the range 0-256")
        expected_lut_bytes = len(self.profiles) * C64_TILE_LUT_ENTRIES_PER_PROFILE
        if (
            len(self.character_lut) != expected_lut_bytes
            or len(self.color_lut) != expected_lut_bytes
            or len(self.validity_lut) != expected_lut_bytes
        ):
            raise C64TileLutError("all lookup tables must have one 1024-byte slice per profile")
        if len(self.profile_descriptor_table) != (
            len(self.profiles) * C64_TILE_LUT_PROFILE_DESCRIPTOR_BYTES
        ):
            raise C64TileLutError("profile descriptor table has an invalid length")
        if self.charset[self.character_count * C64_CHARACTER_BYTES:] != bytes(
            C64_TILE_LUT_CHARSET_BYTES - self.character_count * C64_CHARACTER_BYTES
        ):
            raise C64TileLutError("charset bytes after character_count must be zero padded")
        for index, valid in enumerate(self.validity_lut):
            if valid not in (0, 1):
                raise C64TileLutError("validity LUT entries must be zero or one")
            if not valid:
                continue
            if self.character_lut[index] >= self.character_count:
                raise C64TileLutError("valid character LUT entry exceeds character_count")
            if not 0x00 <= self.color_lut[index] <= 0x0F:
                raise C64TileLutError("valid color LUT entries must be VIC-II color-RAM bytes")

    @property
    def artifact_hashes(self) -> dict[str, str]:
        """Return SHA-256 values for every emitted binary and metadata artifact."""
        return {
            "charset.bin": sha256_bytes(self.charset),
            "characters.lut.bin": sha256_bytes(self.character_lut),
            "colors.lut.bin": sha256_bytes(self.color_lut),
            "validity.lut.bin": sha256_bytes(self.validity_lut),
            "profiles.bin": sha256_bytes(self.profile_descriptor_table),
            "metadata.json": sha256_bytes(self.metadata_json.encode("utf-8")),
        }

    @property
    def metadata(self) -> dict[str, Any]:
        """Return path-free, deterministic metadata for the emitted bundle."""
        binary_hashes = {
            "charset.bin": sha256_bytes(self.charset),
            "characters.lut.bin": sha256_bytes(self.character_lut),
            "colors.lut.bin": sha256_bytes(self.color_lut),
            "validity.lut.bin": sha256_bytes(self.validity_lut),
            "profiles.bin": sha256_bytes(self.profile_descriptor_table),
        }
        return {
            "schema": C64_TILE_LUT_SCHEMA,
            "generator_version": C64_TILE_LUT_GENERATOR_VERSION,
            "algorithm": C64_TILE_LUT_ALGORITHM,
            "layout": {
                "attribute_role_count": C64_TILE_LUT_ATTRIBUTE_ROLE_COUNT,
                "tile_id_count": C64_TILE_LUT_TILE_ID_COUNT,
                "entries_per_profile": C64_TILE_LUT_ENTRIES_PER_PROFILE,
                "charset_character_count": C64_MAX_CHARACTERS,
                "charset_bytes": C64_TILE_LUT_CHARSET_BYTES,
                "profile_descriptor_bytes": C64_TILE_LUT_PROFILE_DESCRIPTOR_BYTES,
                "character_lut_encoding": "byte character index; validity LUT distinguishes index 0",
                "color_lut_encoding": "VIC-II color-RAM byte: hires $00-$07 or multicolor $08-$0F",
                "validity_lut_encoding": "one byte per entry, 0 or 1",
            },
            "profile_count": len(self.profiles),
            "sample_count": self.sample_count,
            "mapped_entry_count": self.mapped_entry_count,
            "character_count": self.character_count,
            "input_fingerprint_sha256": self.input_fingerprint_sha256,
            "profiles": [descriptor.to_dict() for descriptor in self.profiles],
            "artifacts": {
                name: {
                    "bytes": {
                        "charset.bin": len(self.charset),
                        "characters.lut.bin": len(self.character_lut),
                        "colors.lut.bin": len(self.color_lut),
                        "validity.lut.bin": len(self.validity_lut),
                        "profiles.bin": len(self.profile_descriptor_table),
                    }[name],
                    "sha256": digest,
                }
                for name, digest in binary_hashes.items()
            },
        }

    @property
    def metadata_json(self) -> str:
        """Return canonical JSON metadata, including all binary artifact hashes."""
        return _canonical_json_bytes(self.metadata).decode("utf-8")

    def artifacts(self, prefix: str = "c64-tile-lut") -> dict[str, bytes]:
        """Return deterministic file-name/content pairs without writing them.

        The function deliberately leaves persistence to the caller.  This keeps
        the generic conversion helper free of project paths and preserves the
        pipeline's explicit-write convention.
        """
        if not isinstance(prefix, str) or not prefix:
            raise C64TileLutError("artifact prefix must be a non-empty string")
        return {
            f"{prefix}.charset.bin": self.charset,
            f"{prefix}.characters.lut.bin": self.character_lut,
            f"{prefix}.colors.lut.bin": self.color_lut,
            f"{prefix}.validity.lut.bin": self.validity_lut,
            f"{prefix}.profiles.bin": self.profile_descriptor_table,
            f"{prefix}.metadata.json": self.metadata_json.encode("utf-8"),
        }


@dataclass(frozen=True)
class _NormalizedSample:
    """Immutable source bytes used only while building a deterministic bundle."""

    key: C64TileLutKey
    rgb_bytes: bytes
    role_bytes: bytes
    target_mode: str
    hires_color: int
    hires_background_role: int

    @property
    def source_rgb_sha256(self) -> str:
        return sha256_bytes(self.rgb_bytes)

    @property
    def role_map_sha256(self) -> str:
        return sha256_bytes(self.role_bytes)

    def fingerprint_descriptor(self) -> dict[str, Any]:
        return {
            "key": self.key.to_dict(),
            "source_rgb_sha256": self.source_rgb_sha256,
            "role_map_sha256": self.role_map_sha256,
            "target_mode": self.target_mode,
            "hires_color": self.hires_color,
            "hires_background_role": self.hires_background_role,
        }


@dataclass(frozen=True)
class _ResolvedTile:
    """One normalized sample after the existing role-aware backend packs it."""

    sample: _NormalizedSample
    character: bytes
    color_ram: int


def _normalize_sample(sample: C64TileLutSample) -> _NormalizedSample:
    if not isinstance(sample, C64TileLutSample):
        raise C64TileLutError("samples must contain only C64TileLutSample values")
    rgb_image = sample.image.convert("RGB")
    role_bytes = sample.role_map.tobytes()
    if len(role_bytes) != 64:
        raise C64TileLutError("tile role maps must contain exactly 64 8-bit values")
    return _NormalizedSample(
        key=sample.key,
        rgb_bytes=rgb_image.tobytes(),
        role_bytes=role_bytes,
        target_mode=sample.target_mode,
        hires_color=sample.hires_color,
        hires_background_role=sample.hires_background_role,
    )


def _pack_hires_character(sample: _NormalizedSample) -> bytes:
    """Pack an exact 8x8 1bpp character from semantic source roles."""

    return bytes(
        sum(
            int(sample.role_bytes[y * 8 + x] != sample.hires_background_role) << (7 - x)
            for x in range(8)
        )
        for y in range(8)
    )


def _profile_sample_fingerprint(samples: Sequence[_ResolvedTile]) -> str:
    return sha256_bytes(
        _canonical_json_bytes(
            [resolved.sample.fingerprint_descriptor() for resolved in samples]
        )
    )


def _profile_lookup_hash(
    character_lut: bytes,
    color_lut: bytes,
    validity_lut: bytes,
    offset: int,
) -> str:
    end = offset + C64_TILE_LUT_ENTRIES_PER_PROFILE
    return sha256_bytes(
        character_lut[offset:end] + color_lut[offset:end] + validity_lut[offset:end]
    )


def build_c64_tile_lut(
    profiles: Iterable[C64TileLutProfile],
    samples: Iterable[C64TileLutSample],
    *,
    palette: Sequence[tuple[int, int, int]] = C64_PALETTE,
) -> C64TileLutBundle:
    """Build a stable, legal C64 role-aware tile lookup-table bundle.

    Profiles are sorted by ``profile_id`` and source samples are sorted by their
    full key before any character allocation.  A duplicate key is accepted only
    when its normalized RGB and role-map bytes are identical; a differing
    duplicate is rejected instead of silently choosing an order-dependent tile.
    Every profile gets the same 4 x 256 lookup layout, including all-invalid
    slices when it has no supplied samples.
    """
    normalized_palette = _normalize_palette(palette)
    try:
        profile_values = tuple(profiles)
    except TypeError as exc:
        raise C64TileLutError("profiles must be an iterable of C64TileLutProfile values") from exc
    if not profile_values:
        raise C64TileLutError("at least one C64TileLutProfile is required")
    if len(profile_values) > C64_TILE_LUT_MAX_PROFILES:
        raise C64TileLutError(
            f"at most {C64_TILE_LUT_MAX_PROFILES} profiles may be addressed by this ABI"
        )
    if any(not isinstance(profile, C64TileLutProfile) for profile in profile_values):
        raise C64TileLutError("profiles must contain only C64TileLutProfile values")
    ordered_profiles = tuple(sorted(profile_values, key=lambda profile: profile.profile_id))
    profiles_by_id: dict[str, C64TileLutProfile] = {}
    for profile in ordered_profiles:
        if profile.profile_id in profiles_by_id:
            raise C64TileLutError(f"duplicate profile_id: {profile.profile_id!r}")
        profiles_by_id[profile.profile_id] = profile

    normalized_samples: dict[C64TileLutKey, _NormalizedSample] = {}
    try:
        sample_values = tuple(samples)
    except TypeError as exc:
        raise C64TileLutError("samples must be an iterable of C64TileLutSample values") from exc
    for sample in sample_values:
        normalized = _normalize_sample(sample)
        if normalized.key.profile_id not in profiles_by_id:
            raise C64TileLutError(
                f"tile sample refers to unknown profile_id: {normalized.key.profile_id!r}"
            )
        existing = normalized_samples.get(normalized.key)
        if existing is not None:
            if existing != normalized:
                raise C64TileLutError(
                    "conflicting duplicate tile sample for "
                    f"({normalized.key.profile_id!r}, {normalized.key.attribute_role}, "
                    f"{normalized.key.tile_id})"
                )
            continue
        normalized_samples[normalized.key] = normalized

    resolved_tiles: list[_ResolvedTile] = []
    for key in sorted(normalized_samples):
        normalized = normalized_samples[key]
        if normalized.target_mode == "hires":
            resolved_tiles.append(
                _ResolvedTile(
                    sample=normalized,
                    character=_pack_hires_character(normalized),
                    color_ram=normalized.hires_color,
                )
            )
            continue
        profile = profiles_by_id[key.profile_id]
        variant = profile.variants[key.attribute_role]
        image = Image.frombytes("RGB", (8, 8), normalized.rgb_bytes)
        role_map = Image.frombytes("L", (8, 8), normalized.role_bytes)
        candidate = optimize_c64_role_screen(
            image,
            role_map,
            variant.role_patterns,
            palette=normalized_palette,
            background_candidates=(profile.background,),
            shared_candidates=profile.shared_colors,
            local_candidates=profile.local_candidates,
            max_characters=C64_MAX_CHARACTERS,
            allow_split_role_pairs=variant.allow_split_role_pairs,
            local_role_priorities=variant.local_role_priorities,
        )
        screen = candidate.screen
        if (
            screen.width_cells != 1
            or screen.height_cells != 1
            or screen.character_count != 1
            or len(screen.charset) != C64_CHARACTER_BYTES
            or len(screen.screen) != 1
            or len(screen.color_ram) != 1
        ):
            raise C64TileLutError("role-aware screen backend did not emit exactly one 8x8 character")
        color_ram = screen.color_ram[0]
        if not 0x08 <= color_ram <= 0x0F:
            raise C64TileLutError("role-aware screen backend emitted an invalid multicolor color-RAM byte")
        resolved_tiles.append(
            _ResolvedTile(sample=normalized, character=screen.charset, color_ram=color_ram)
        )

    characters = tuple(sorted({resolved.character for resolved in resolved_tiles}))
    if len(characters) > C64_MAX_CHARACTERS:
        raise C64TileLutError(
            f"tile LUT requires {len(characters)} unique characters; VIC-II permits at most "
            f"{C64_MAX_CHARACTERS}"
        )
    character_indexes = {character: index for index, character in enumerate(characters)}
    charset = b"".join(characters).ljust(C64_TILE_LUT_CHARSET_BYTES, b"\x00")

    lut_bytes = len(ordered_profiles) * C64_TILE_LUT_ENTRIES_PER_PROFILE
    character_lut = bytearray(lut_bytes)
    color_lut = bytearray(lut_bytes)
    validity_lut = bytearray(lut_bytes)
    profile_indexes = {
        profile.profile_id: index for index, profile in enumerate(ordered_profiles)
    }
    for resolved in resolved_tiles:
        profile_index = profile_indexes[resolved.sample.key.profile_id]
        offset = (
            profile_index * C64_TILE_LUT_ENTRIES_PER_PROFILE
            + resolved.sample.key.entry_index
        )
        character_lut[offset] = character_indexes[resolved.character]
        color_lut[offset] = resolved.color_ram
        validity_lut[offset] = 1

    character_lut_bytes = bytes(character_lut)
    color_lut_bytes = bytes(color_lut)
    validity_lut_bytes = bytes(validity_lut)
    descriptor_table = bytearray()
    descriptors: list[C64TileLutProfileDescriptor] = []
    for profile_index, profile in enumerate(ordered_profiles):
        offset = profile_index * C64_TILE_LUT_ENTRIES_PER_PROFILE
        profile_tiles = [
            resolved
            for resolved in resolved_tiles
            if resolved.sample.key.profile_id == profile.profile_id
        ]
        descriptor_table.extend((profile.background, *profile.shared_colors))
        descriptors.append(
            C64TileLutProfileDescriptor(
                profile_id=profile.profile_id,
                profile_index=profile_index,
                lookup_offset=offset,
                background=profile.background,
                shared_colors=profile.shared_colors,
                sample_count=len(profile_tiles),
                configuration_sha256=sha256_bytes(
                    _canonical_json_bytes(profile.configuration())
                ),
                lookup_sha256=_profile_lookup_hash(
                    character_lut_bytes,
                    color_lut_bytes,
                    validity_lut_bytes,
                    offset,
                ),
                sample_fingerprint_sha256=_profile_sample_fingerprint(profile_tiles),
            )
        )

    input_fingerprint = sha256_bytes(
        _canonical_json_bytes(
            [
                normalized_samples[key].fingerprint_descriptor()
                for key in sorted(normalized_samples)
            ]
        )
    )
    return C64TileLutBundle(
        charset=charset,
        character_lut=character_lut_bytes,
        color_lut=color_lut_bytes,
        validity_lut=validity_lut_bytes,
        profile_descriptor_table=bytes(descriptor_table),
        profiles=tuple(descriptors),
        character_count=len(characters),
        sample_count=len(normalized_samples),
        mapped_entry_count=len(resolved_tiles),
        input_fingerprint_sha256=input_fingerprint,
    )


__all__ = [
    "C64_TILE_LUT_ALGORITHM",
    "C64_TILE_LUT_ATTRIBUTE_ROLE_COUNT",
    "C64_TILE_LUT_CHARSET_BYTES",
    "C64_TILE_LUT_ENTRIES_PER_PROFILE",
    "C64_TILE_LUT_GENERATOR_VERSION",
    "C64_TILE_LUT_MAX_PROFILES",
    "C64_TILE_LUT_PROFILE_DESCRIPTOR_BYTES",
    "C64_TILE_LUT_SCHEMA",
    "C64_TILE_LUT_TILE_ID_COUNT",
    "C64TileLutBundle",
    "C64TileLutError",
    "C64TileLutKey",
    "C64TileLutProfile",
    "C64TileLutProfileDescriptor",
    "C64TileLutSample",
    "C64TileLutVariant",
    "build_c64_tile_lut",
    "sha256_bytes",
]
