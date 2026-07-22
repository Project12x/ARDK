"""
Art optimization profiles for ARDK.

This module separates stable hardware capability from per-game art direction.
System profiles describe what a machine can do. Game profiles describe what a
project wants to look like inside that envelope.
"""

from dataclasses import asdict, dataclass, field
from math import isfinite
from pathlib import Path
from typing import Any, Dict, List, Optional
import json
import sys


if __name__ == "pipeline.art_profiles":
    sys.modules.setdefault("tools.pipeline.art_profiles", sys.modules[__name__])
elif __name__ == "tools.pipeline.art_profiles":
    sys.modules.setdefault("pipeline.art_profiles", sys.modules[__name__])

if __package__ and __package__.startswith("tools."):
    from ..configs.console_registry import (
        ConsoleRegistryError,
        get_console_target,
        normalize_console_token,
    )
else:
    from configs.console_registry import (
        ConsoleRegistryError,
        get_console_target,
        normalize_console_token,
    )

try:
    import yaml
    HAS_YAML = True
except ImportError:
    HAS_YAML = False


ProfileData = Dict[str, Any]


# Canonical policy names stay workflow-neutral. These explicit projections keep
# older profile consumers operational while validation prevents either copy
# from silently drifting during migration.
_LEGACY_POLICY_PROJECTIONS = {
    "practical_art_tile_budget": ("tiles", "practical_art_tile_budget"),
    "ntsc_h40_dma_budget_bytes_per_vblank": (
        "transfer",
        "ntsc_dma_budget_bytes_per_vblank",
    ),
}


def _is_rgb_triplet(value: Any) -> bool:
    """Return whether a value is a strict 8-bit RGB triplet."""
    return (
        isinstance(value, (list, tuple))
        and len(value) == 3
        and all(
            not isinstance(channel, bool)
            and isinstance(channel, int)
            and 0 <= channel <= 255
            for channel in value
        )
    )


def _is_finite_non_negative_number(value: Any) -> bool:
    """Return whether a scoring weight is finite, numeric, and non-negative."""
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and isfinite(float(value))
        and value >= 0
    )


class ArtProfileError(ValueError):
    """Raised when an art profile is invalid or incompatible."""


def _load_mapping(path: Path) -> ProfileData:
    """Load a JSON or YAML mapping from disk."""
    content = path.read_text(encoding="utf-8")

    if path.suffix.lower() in {".yaml", ".yml"}:
        if not HAS_YAML:
            raise ImportError(
                "PyYAML is required for YAML art profiles. "
                "Install with: pip install pyyaml"
            )
        try:
            data = yaml.safe_load(content)
        except yaml.YAMLError:
            raise ArtProfileError(f"Invalid YAML art profile: {path}") from None
    else:
        data = json.loads(content)

    if not isinstance(data, dict):
        raise ArtProfileError(f"Profile must be a mapping: {path}")

    return data


def _save_mapping(path: Path, data: ProfileData) -> None:
    """Save a JSON or YAML mapping to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.suffix.lower() in {".yaml", ".yml"}:
        if not HAS_YAML:
            raise ImportError(
                "PyYAML is required for YAML art profiles. "
                "Install with: pip install pyyaml"
            )
        path.write_text(
            yaml.dump(data, default_flow_style=False, sort_keys=False),
            encoding="utf-8",
        )
        return

    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


@dataclass
class SystemCapabilityProfile:
    """
    Stable hardware envelope for one target system.

    This is intentionally not a style guide. It should change only when the
    target hardware model, toolchain assumptions, or validation expectations
    change.
    """

    system_id: str
    display_name: str
    profile_version: int = 1
    aliases: List[str] = field(default_factory=list)
    resolution: ProfileData = field(default_factory=dict)
    color: ProfileData = field(default_factory=dict)
    palettes: ProfileData = field(default_factory=dict)
    tiles: ProfileData = field(default_factory=dict)
    sprites: ProfileData = field(default_factory=dict)
    planes: ProfileData = field(default_factory=dict)
    transfer: ProfileData = field(default_factory=dict)
    audio: ProfileData = field(default_factory=dict)
    toolchain: ProfileData = field(default_factory=dict)
    validation: ProfileData = field(default_factory=dict)
    optimization_defaults: ProfileData = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)
    capability_target: Optional[str] = None
    display_domain: Optional[str] = None
    palette_access_group: Optional[str] = None

    @classmethod
    def from_dict(cls, data: ProfileData) -> "SystemCapabilityProfile":
        """Create a system profile from a dictionary."""
        return cls(
            system_id=data["system_id"],
            display_name=data["display_name"],
            profile_version=int(data.get("profile_version", 1)),
            capability_target=data.get("capability_target"),
            display_domain=data.get("display_domain"),
            aliases=list(data.get("aliases", [])),
            resolution=dict(data.get("resolution", {})),
            color=dict(data.get("color", {})),
            palettes=dict(data.get("palettes", {})),
            tiles=dict(data.get("tiles", {})),
            sprites=dict(data.get("sprites", {})),
            planes=dict(data.get("planes", {})),
            transfer=dict(data.get("transfer", {})),
            audio=dict(data.get("audio", {})),
            toolchain=dict(data.get("toolchain", {})),
            validation=dict(data.get("validation", {})),
            optimization_defaults=dict(data.get("optimization_defaults", {})),
            notes=list(data.get("notes", [])),
            palette_access_group=data.get("palette_access_group"),
        )

    @classmethod
    def from_console_registry(
        cls,
        target_id: str,
        display_domain: Optional[str] = None,
        palette_access_group: Optional[str] = None,
    ) -> "SystemCapabilityProfile":
        """Create a legacy art-profile view from one canonical tile domain."""
        target = get_console_target(target_id)
        domain = target.get_display_domain(display_domain)
        limits = target.legacy_tile_graphics(
            domain.domain_id,
            palette_access_group=palette_access_group,
        )
        policy_defaults = dict(target.policy_defaults)
        tiles = {
            "tile_width": limits.tile_width,
            "tile_height": limits.tile_height,
            "bits_per_pixel": limits.bits_per_pixel,
            "bytes_per_tile": limits.bytes_per_tile,
            "max_unique_tiles": limits.max_unique_tiles,
            "supports_h_flip": limits.supports_h_flip,
            "supports_v_flip": limits.supports_v_flip,
        }
        transfer = {"vram_kb": limits.vram_bytes // 1024}
        canonical_planes = domain.capabilities["graphics"].get("planes")
        planes = (
            target.plane_map_capabilities(domain.domain_id).to_dict()
            if canonical_planes is not None
            else {}
        )
        legacy_sections = {"tiles": tiles, "transfer": transfer}
        for policy_key, (section_name, legacy_key) in _LEGACY_POLICY_PROJECTIONS.items():
            if policy_key in policy_defaults:
                legacy_sections[section_name][legacy_key] = policy_defaults[policy_key]
        return cls(
            system_id=target.target_id,
            display_name=target.display_name,
            capability_target=target.target_id,
            display_domain=domain.domain_id,
            aliases=list(target.aliases),
            resolution={
                "common_width": limits.native_width,
                "common_height": limits.native_height,
                "alternate_resolutions": [list(item) for item in limits.alternate_resolutions],
                "tile_width": limits.tile_width,
                "tile_height": limits.tile_height,
            },
            color={
                "master_colors": limits.total_system_colors,
                "encoding": limits.color_format,
            },
            palettes={
                "count": limits.num_palettes,
                "colors_per_palette": limits.colors_per_palette,
                "usable_colors_per_palette": limits.usable_colors_per_palette,
                "total_entries": limits.total_palette_entries,
                "transparent_index": limits.transparent_index,
            },
            tiles=tiles,
            sprites={
                "max_sprites": limits.max_sprites,
                "sprites_per_scanline": limits.max_sprites_per_scanline,
                "max_sprite_width": limits.max_sprite_width,
                "max_sprite_height": limits.max_sprite_height,
                "sprite_pixels_per_scanline": limits.sprite_pixels_per_scanline,
            },
            planes=planes,
            transfer=transfer,
            optimization_defaults={},
            notes=[
                "Generated from the canonical console capability registry; "
                "game art direction remains separate."
            ],
            palette_access_group=limits.palette_access_group,
        )

    @classmethod
    def load(cls, path: str | Path) -> "SystemCapabilityProfile":
        """Load a system profile from JSON or YAML."""
        return cls.from_dict(_load_mapping(Path(path)))

    def to_dict(self) -> ProfileData:
        """Convert the system profile to a JSON/YAML-compatible dictionary."""
        return asdict(self)

    def save(self, path: str | Path) -> None:
        """Save the system profile as JSON or YAML."""
        _save_mapping(Path(path), self.to_dict())

    def matches(self, target_system: str) -> bool:
        """Return whether this profile matches a target system identifier."""
        if self.capability_target:
            try:
                expected = get_console_target(self.capability_target)
                candidate = get_console_target(target_system)
            except (ConsoleRegistryError, OSError, TypeError):
                return False
            return candidate.target_id == expected.target_id
        target = normalize_console_token(target_system)
        names = {
            normalize_console_token(self.system_id),
            *(normalize_console_token(alias) for alias in self.aliases),
        }
        return target in names

    def policy_default(self, key: str, default: Any = None) -> Any:
        """Read a canonical policy with a legacy-section compatibility fallback."""
        if self.capability_target:
            try:
                target = get_console_target(self.capability_target)
            except (ConsoleRegistryError, OSError, TypeError):
                pass
            else:
                if key in target.policy_defaults:
                    return target.policy_defaults[key]
        if key in self.optimization_defaults:
            return self.optimization_defaults[key]
        projection = _LEGACY_POLICY_PROJECTIONS.get(key)
        if projection is None:
            return default
        section_name, legacy_key = projection
        return getattr(self, section_name).get(legacy_key, default)

    def validate(self) -> List[str]:
        """Return validation warnings for missing or suspicious capability data."""
        warnings: List[str] = []

        if not self.system_id:
            warnings.append("system_id is required")
        if not self.display_name:
            warnings.append("display_name is required")

        valid_capability_target = self.capability_target is None or (
            isinstance(self.capability_target, str) and bool(self.capability_target)
        )
        valid_display_domain = self.display_domain is None or (
            isinstance(self.display_domain, str) and bool(self.display_domain)
        )
        valid_palette_group = self.palette_access_group is None or (
            isinstance(self.palette_access_group, str) and bool(self.palette_access_group)
        )
        if not valid_capability_target:
            warnings.append("capability_target should be a non-empty string or null")
        if not valid_display_domain:
            warnings.append("display_domain should be a non-empty string or null")
        if not valid_palette_group:
            warnings.append("palette_access_group should be a non-empty string or null")
        if self.display_domain and not self.capability_target:
            warnings.append("display_domain requires capability_target")
        if self.palette_access_group and not self.capability_target:
            warnings.append("palette_access_group requires capability_target")
        if (
            valid_capability_target
            and valid_display_domain
            and valid_palette_group
            and self.capability_target
        ):
            try:
                target = get_console_target(self.capability_target)
                domain = target.get_display_domain(self.display_domain)
            except (ConsoleRegistryError, OSError, TypeError) as error:
                warnings.append(f"capability registry reference is invalid: {error}")
            else:
                if not self.matches(self.system_id):
                    warnings.append(
                        "system_id does not match capability_target "
                        f"({self.system_id!r} vs {target.target_id!r})"
                    )
                if self.display_domain != domain.domain_id:
                    warnings.append(
                        "display_domain should use the canonical domain id "
                        f"{domain.domain_id!r}"
                    )
                if domain.kind == "tilemap_vdp":
                    try:
                        limits = target.legacy_tile_graphics(
                            domain.domain_id,
                            palette_access_group=self.palette_access_group,
                        )
                    except ConsoleRegistryError as error:
                        warnings.append(
                            f"palette access group reference is invalid: {error}"
                        )
                        limits = None
                else:
                    if self.palette_access_group is not None:
                        warnings.append(
                            "palette_access_group is only valid for a tile display domain"
                        )
                    limits = None
                if limits is not None:
                    canonical_graphics = domain.capabilities["graphics"]
                    comparisons = {
                        "resolution.common_width": (
                            self.resolution.get("common_width"), limits.native_width
                        ),
                        "resolution.common_height": (
                            self.resolution.get("common_height"), limits.native_height
                        ),
                        "resolution.alternate_resolutions": (
                            self.resolution.get("alternate_resolutions"),
                            [list(item) for item in limits.alternate_resolutions],
                        ),
                        "resolution.tile_width": (
                            self.resolution.get("tile_width"), limits.tile_width
                        ),
                        "resolution.tile_height": (
                            self.resolution.get("tile_height"), limits.tile_height
                        ),
                        "color.master_colors": (
                            self.color.get("master_colors"), limits.total_system_colors
                        ),
                        "color.encoding": (
                            self.color.get("encoding"), limits.color_format
                        ),
                        "palettes.count": (
                            self.palettes.get("count"), limits.num_palettes
                        ),
                        "palettes.colors_per_palette": (
                            self.palettes.get("colors_per_palette"),
                            limits.colors_per_palette,
                        ),
                        "palettes.usable_colors_per_palette": (
                            self.palettes.get("usable_colors_per_palette"),
                            limits.usable_colors_per_palette,
                        ),
                        "palettes.transparent_index": (
                            self.palettes.get("transparent_index"),
                            limits.transparent_index,
                        ),
                        "palettes.total_entries": (
                            self.palettes.get("total_entries"),
                            limits.total_palette_entries,
                        ),
                        "tiles.tile_width": (
                            self.tiles.get("tile_width"), limits.tile_width
                        ),
                        "tiles.tile_height": (
                            self.tiles.get("tile_height"), limits.tile_height
                        ),
                        "tiles.bits_per_pixel": (
                            self.tiles.get("bits_per_pixel"), limits.bits_per_pixel
                        ),
                        "tiles.bytes_per_tile": (
                            self.tiles.get("bytes_per_tile"), limits.bytes_per_tile
                        ),
                        "tiles.max_unique_tiles": (
                            self.tiles.get("max_unique_tiles"), limits.max_unique_tiles
                        ),
                        "tiles.supports_h_flip": (
                            self.tiles.get("supports_h_flip"), limits.supports_h_flip
                        ),
                        "tiles.supports_v_flip": (
                            self.tiles.get("supports_v_flip"), limits.supports_v_flip
                        ),
                        "sprites.max_sprites": (
                            self.sprites.get("max_sprites"), limits.max_sprites
                        ),
                        "sprites.sprites_per_scanline": (
                            self.sprites.get("sprites_per_scanline"),
                            limits.max_sprites_per_scanline,
                        ),
                        "sprites.max_sprite_width": (
                            self.sprites.get("max_sprite_width"),
                            limits.max_sprite_width,
                        ),
                        "sprites.max_sprite_height": (
                            self.sprites.get("max_sprite_height"),
                            limits.max_sprite_height,
                        ),
                        "sprites.sprite_pixels_per_scanline": (
                            self.sprites.get("sprite_pixels_per_scanline"),
                            limits.sprite_pixels_per_scanline,
                        ),
                        "transfer.vram_kb": (
                            self.transfer.get("vram_kb"), limits.vram_bytes // 1024
                        ),
                    }
                    if "planes" in canonical_graphics:
                        expected_planes = target.plane_map_capabilities(
                            domain.domain_id
                        ).to_dict()
                        comparisons["planes.canonical"] = (
                            {
                                key: self.planes.get(key)
                                for key in expected_planes
                            },
                            expected_planes,
                        )
                    if "channel_bits" in self.color:
                        channel_bits = tuple(
                            canonical_graphics["palettes"].get("channel_bits", ())
                        )
                        expected_channel_bits: Any = (
                            channel_bits[0]
                            if channel_bits and len(set(channel_bits)) == 1
                            else list(channel_bits)
                        )
                        comparisons["color.channel_bits"] = (
                            self.color.get("channel_bits"),
                            expected_channel_bits,
                        )
                    if "total_cram_entries" in self.palettes:
                        comparisons["palettes.total_cram_entries"] = (
                            self.palettes.get("total_cram_entries"),
                            limits.total_palette_entries,
                        )
                    if "alternate_width" in self.resolution:
                        comparisons["resolution.alternate_width"] = (
                            self.resolution.get("alternate_width"),
                            min(
                                mode["width"]
                                for mode in canonical_graphics["resolution"]["modes"]
                            ),
                        )
                    if "pal_height" in self.resolution:
                        pal_modes = [
                            mode
                            for mode in canonical_graphics["resolution"]["modes"]
                            if "pal" in mode.get("regions", ())
                        ]
                        comparisons["resolution.pal_height"] = (
                            self.resolution.get("pal_height"),
                            max(mode["height"] for mode in pal_modes),
                        )
                    for path, (actual, expected) in comparisons.items():
                        if actual != expected:
                            warnings.append(
                                f"{path} drifts from canonical capability "
                                f"({actual!r} vs {expected!r})"
                            )
                for policy_key, expected in target.policy_defaults.items():
                    if (
                        policy_key in self.optimization_defaults
                        and self.optimization_defaults[policy_key] != expected
                    ):
                        warnings.append(
                            f"optimization_defaults.{policy_key} drifts from "
                            "canonical policy "
                            f"({self.optimization_defaults[policy_key]!r} vs {expected!r})"
                        )
                    projection = _LEGACY_POLICY_PROJECTIONS.get(policy_key)
                    if projection is not None:
                        section_name, legacy_key = projection
                        legacy_actual = getattr(self, section_name).get(legacy_key)
                        if legacy_actual != expected:
                            warnings.append(
                                f"{section_name}.{legacy_key} drifts from canonical "
                                f"policy ({legacy_actual!r} vs {expected!r})"
                            )

        colors_per_palette = self.palettes.get("colors_per_palette")
        if (
            isinstance(colors_per_palette, bool)
            or not isinstance(colors_per_palette, int)
            or colors_per_palette <= 0
        ):
            warnings.append("palettes.colors_per_palette should be a positive integer")

        palette_count = self.palettes.get("count")
        if (
            isinstance(palette_count, bool)
            or not isinstance(palette_count, int)
            or palette_count <= 0
        ):
            warnings.append("palettes.count should be a positive integer")

        usable_colors = self.palettes.get("usable_colors_per_palette")
        if usable_colors is not None:
            if (
                isinstance(usable_colors, bool)
                or not isinstance(usable_colors, int)
                or usable_colors <= 0
            ):
                warnings.append(
                    "palettes.usable_colors_per_palette should be a positive integer"
                )
            elif (
                isinstance(colors_per_palette, int)
                and not isinstance(colors_per_palette, bool)
                and colors_per_palette > 0
                and usable_colors > colors_per_palette
            ):
                warnings.append(
                    "palettes.usable_colors_per_palette should not exceed "
                    "palettes.colors_per_palette"
                )

        transparent_index = self.palettes.get("transparent_index")
        if isinstance(transparent_index, int) and isinstance(colors_per_palette, int):
            if transparent_index >= colors_per_palette:
                warnings.append("palettes.transparent_index exceeds colors_per_palette")

        max_unique_tiles = self.tiles.get("max_unique_tiles")
        if max_unique_tiles is not None and int(max_unique_tiles) <= 0:
            warnings.append("tiles.max_unique_tiles should be positive")

        sprites_per_scanline = self.sprites.get("sprites_per_scanline")
        if sprites_per_scanline is not None and int(sprites_per_scanline) <= 0:
            warnings.append("sprites.sprites_per_scanline should be positive")

        scoring_weights = self.optimization_defaults.get("scoring_weights", {})
        if not isinstance(scoring_weights, dict):
            warnings.append("optimization_defaults.scoring_weights should be a mapping")
        else:
            for name, weight in scoring_weights.items():
                if not _is_finite_non_negative_number(weight):
                    warnings.append(
                        "optimization_defaults.scoring_weights."
                        f"{name} should be a finite non-negative number"
                    )

        return warnings


@dataclass
class GameArtDirectionProfile:
    """
    Per-game art direction inside a target system's capability envelope.

    This profile is expected to vary between games, genres, scenes, and visual
    experiments. It should not redefine what the target machine can do.
    """

    game_id: str
    display_name: str
    target_system: str
    profile_version: int = 1
    mood: List[str] = field(default_factory=list)
    references: List[str] = field(default_factory=list)
    palette_language: ProfileData = field(default_factory=dict)
    outline_rules: ProfileData = field(default_factory=dict)
    rendering_rules: ProfileData = field(default_factory=dict)
    asset_roles: ProfileData = field(default_factory=dict)
    scene_rules: ProfileData = field(default_factory=dict)
    protected_colors: List[ProfileData] = field(default_factory=list)
    protected_ramps: List[ProfileData] = field(default_factory=list)
    scoring_weights: ProfileData = field(default_factory=dict)
    export_preferences: ProfileData = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: ProfileData) -> "GameArtDirectionProfile":
        """Create a game art direction profile from a dictionary."""
        return cls(
            game_id=data["game_id"],
            display_name=data["display_name"],
            target_system=data["target_system"],
            profile_version=int(data.get("profile_version", 1)),
            mood=list(data.get("mood", [])),
            references=list(data.get("references", [])),
            palette_language=dict(data.get("palette_language", {})),
            outline_rules=dict(data.get("outline_rules", {})),
            rendering_rules=dict(data.get("rendering_rules", {})),
            asset_roles=dict(data.get("asset_roles", {})),
            scene_rules=dict(data.get("scene_rules", {})),
            protected_colors=list(data.get("protected_colors", [])),
            protected_ramps=list(data.get("protected_ramps", [])),
            scoring_weights=dict(data.get("scoring_weights", {})),
            export_preferences=dict(data.get("export_preferences", {})),
            notes=list(data.get("notes", [])),
        )

    @classmethod
    def load(cls, path: str | Path) -> "GameArtDirectionProfile":
        """Load a game art direction profile from JSON or YAML."""
        return cls.from_dict(_load_mapping(Path(path)))

    def to_dict(self) -> ProfileData:
        """Convert the game profile to a JSON/YAML-compatible dictionary."""
        return asdict(self)

    def save(self, path: str | Path) -> None:
        """Save the game profile as JSON or YAML."""
        _save_mapping(Path(path), self.to_dict())

    def validate(self) -> List[str]:
        """Return validation warnings for missing or suspicious direction data."""
        warnings: List[str] = []

        if not self.game_id:
            warnings.append("game_id is required")
        if not self.display_name:
            warnings.append("display_name is required")
        if not self.target_system:
            warnings.append("target_system is required")

        for name, weight in self.scoring_weights.items():
            if not _is_finite_non_negative_number(weight):
                warnings.append(
                    f"scoring_weights.{name} should be a finite non-negative number"
                )

        for index, protected in enumerate(self.protected_colors):
            prefix = f"protected_colors[{index}]"
            if not isinstance(protected, dict):
                warnings.append(f"{prefix} should be a mapping")
                continue
            if not _is_rgb_triplet(protected.get("rgb")):
                warnings.append(f"{prefix}.rgb should be three integers in the range 0..255")

        for index, ramp in enumerate(self.protected_ramps):
            prefix = f"protected_ramps[{index}]"
            if not isinstance(ramp, dict):
                warnings.append(f"{prefix} should be a mapping")
                continue
            minimum_steps = ramp.get("minimum_steps", 1)
            if (
                isinstance(minimum_steps, bool)
                or not isinstance(minimum_steps, int)
                or minimum_steps <= 0
            ):
                warnings.append(f"{prefix}.minimum_steps should be a positive integer")
            if "colors" in ramp:
                colors = ramp["colors"]
                if not isinstance(colors, list) or not colors:
                    warnings.append(f"{prefix}.colors should be a non-empty list")
                elif any(not _is_rgb_triplet(color) for color in colors):
                    warnings.append(
                        f"{prefix}.colors entries should be RGB integer triplets"
                    )
                elif isinstance(minimum_steps, int) and minimum_steps > len(colors):
                    warnings.append(
                        f"{prefix}.minimum_steps should not exceed its declared colors"
                    )
            if "asset_roles" in ramp and (
                not isinstance(ramp["asset_roles"], list)
                or any(not isinstance(role, str) or not role for role in ramp["asset_roles"])
            ):
                warnings.append(f"{prefix}.asset_roles should be a list of names")

        return warnings


@dataclass
class ArtOptimizationContract:
    """
    The merged contract consumed by future art optimization passes.

    It preserves the boundary between fixed machine capability and per-game taste
    while giving downstream planners one object to validate and score against.
    """

    system: SystemCapabilityProfile
    art_direction: GameArtDirectionProfile
    profile_version: int = 1

    @classmethod
    def from_profiles(
        cls,
        system: SystemCapabilityProfile,
        art_direction: GameArtDirectionProfile,
    ) -> "ArtOptimizationContract":
        """Create and validate a contract from loaded profiles."""
        contract = cls(system=system, art_direction=art_direction)
        errors = contract.validate()
        if errors:
            raise ArtProfileError("; ".join(errors))
        return contract

    @classmethod
    def load(
        cls,
        system_path: str | Path,
        art_direction_path: str | Path,
    ) -> "ArtOptimizationContract":
        """Load system and game profiles and merge them into a contract."""
        system = SystemCapabilityProfile.load(system_path)
        art_direction = GameArtDirectionProfile.load(art_direction_path)
        return cls.from_profiles(system, art_direction)

    def validate(self) -> List[str]:
        """Return contract-level validation errors and warnings."""
        issues = []
        issues.extend(self.system.validate())
        issues.extend(self.art_direction.validate())

        if not self.system.matches(self.art_direction.target_system):
            issues.append(
                "art_direction.target_system does not match the system profile "
                f"({self.art_direction.target_system!r} vs {self.system.system_id!r})"
            )

        return issues

    @property
    def scoring_weights(self) -> ProfileData:
        """Return system default scoring weights overridden by game direction."""
        defaults = dict(self.system.optimization_defaults.get("scoring_weights", {}))
        defaults.update(self.art_direction.scoring_weights)
        return defaults

    def to_dict(self) -> ProfileData:
        """Convert the merged contract to a JSON/YAML-compatible dictionary."""
        return {
            "profile_version": self.profile_version,
            "system": self.system.to_dict(),
            "art_direction": self.art_direction.to_dict(),
            "scoring_weights": self.scoring_weights,
        }

    def save(self, path: str | Path) -> None:
        """Save the merged contract as JSON or YAML."""
        _save_mapping(Path(path), self.to_dict())

    def summary(self) -> ProfileData:
        """Return a compact summary for logs, doctor output, and dry-run reports."""
        return {
            "system_id": self.system.system_id,
            "system_name": self.system.display_name,
            "game_id": self.art_direction.game_id,
            "game_name": self.art_direction.display_name,
            "palette_count": self.system.palettes.get("count"),
            "colors_per_palette": self.system.palettes.get("colors_per_palette"),
            "target_system": self.art_direction.target_system,
            "mood": self.art_direction.mood,
            "scoring_weights": self.scoring_weights,
        }


def load_art_optimization_contract(
    system_path: str | Path,
    art_direction_path: str | Path,
) -> ArtOptimizationContract:
    """Convenience wrapper for loading a merged art optimization contract."""
    return ArtOptimizationContract.load(system_path, art_direction_path)
