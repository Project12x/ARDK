"""Editable retro-modern sprite bundle validation for non-console consumers."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping


class SpriteBundleError(ValueError):
    """Raised when a sprite proposal would lose required editability or optics."""


@dataclass(frozen=True)
class RetroModernSpriteBundle:
    frame_count: int
    material_roles: tuple[str, ...]
    optical_masks: tuple[str, ...]


class RetroModernSpriteProfile:
    schema = "ardk.sprite-bundle.v1"
    max_frames = 256
    max_layers = 32
    max_slices = 64
    max_palette_roles = 16
    max_optical_masks = 16

    @staticmethod
    def _require_non_empty_list(bundle: Mapping[str, Any], field: str, maximum: int) -> list[Any]:
        value = bundle.get(field)
        if not isinstance(value, list) or not value or len(value) > maximum:
            raise SpriteBundleError(f"{field} must be a bounded non-empty list")
        return value

    def validate_bundle(self, bundle: Mapping[str, Any]) -> RetroModernSpriteBundle:
        if bundle.get("schema") != self.schema:
            raise SpriteBundleError("sprite bundle schema is invalid")
        frames = self._require_non_empty_list(bundle, "frames", self.max_frames)
        tags = self._require_non_empty_list(bundle, "tags", self.max_frames)
        layers = self._require_non_empty_list(bundle, "layers", self.max_layers)
        slices = self._require_non_empty_list(bundle, "slices", self.max_slices)
        palette_roles = self._require_non_empty_list(bundle, "palette_roles", self.max_palette_roles)
        optical_masks = self._require_non_empty_list(bundle, "optical_masks", self.max_optical_masks)
        for frame in frames:
            if not isinstance(frame, Mapping) or not isinstance(frame.get("duration_ms"), int):
                raise SpriteBundleError("frames must retain integral durations")
            bounds = frame.get("bounds")
            if not isinstance(bounds, list) or len(bounds) != 4 or not all(
                isinstance(value, (int, float)) and math.isfinite(value) for value in bounds
            ):
                raise SpriteBundleError("frames require finite four-value bounds")
        if any(not isinstance(tag, Mapping) or not tag.get("name") for tag in tags):
            raise SpriteBundleError("tags must remain named editable animation ranges")
        material_roles: list[str] = []
        for layer in layers:
            if not isinstance(layer, Mapping) or not isinstance(layer.get("material_role"), str):
                raise SpriteBundleError("layers must publish a material role")
            material_roles.append(layer["material_role"])
        for item in slices:
            if not isinstance(item, Mapping) or not isinstance(item.get("pivot"), list) or len(item["pivot"]) != 2:
                raise SpriteBundleError("slices must preserve a two-value pivot")
        if any(not isinstance(value, str) or not value for value in palette_roles + optical_masks):
            raise SpriteBundleError("palette roles and optical masks must be named")
        return RetroModernSpriteBundle(
            frame_count=len(frames),
            material_roles=tuple(material_roles),
            optical_masks=tuple(optical_masks),
        )


__all__ = ["RetroModernSpriteBundle", "RetroModernSpriteProfile", "SpriteBundleError"]
