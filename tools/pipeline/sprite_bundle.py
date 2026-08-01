"""Conversion from parsed Aseprite metadata to ARDK's portable sprite bundle."""

from __future__ import annotations

from typing import Mapping, Sequence

from .integrations.aseprite import AsepriteMetadata
from .profiles.retro_modern import RetroModernSpriteProfile


def aseprite_to_sprite_bundle(
    metadata: AsepriteMetadata,
    *,
    material_roles: Mapping[str, str],
    palette_roles: Sequence[str],
    optical_masks: Sequence[str],
) -> dict:
    bundle = {
        "schema": RetroModernSpriteProfile.schema,
        "frames": [
            {
                "index": frame.index,
                "duration_ms": frame.duration,
                "bounds": [frame.x, frame.y, frame.width, frame.height],
            }
            for frame in metadata.frames
        ],
        "tags": [
            {"name": tag.name, "from": tag.start_frame, "to": tag.end_frame, "direction": tag.direction}
            for tag in metadata.tags
        ],
        "layers": [
            {"name": layer.name, "opacity": layer.opacity, "material_role": material_roles.get(layer.name, "matter")}
            for layer in metadata.layers
        ],
        "slices": [
            {
                "name": slice_.name,
                "bounds": [slice_.x, slice_.y, slice_.width, slice_.height],
                "pivot": [slice_.pivot_x, slice_.pivot_y],
            }
            for slice_ in metadata.slices
        ],
        "palette_roles": list(palette_roles),
        "optical_masks": list(optical_masks),
    }
    RetroModernSpriteProfile().validate_bundle(bundle)
    return bundle


__all__ = ["aseprite_to_sprite_bundle"]
