from __future__ import annotations

import pytest

from tools.pipeline.profiles.retro_modern import RetroModernSpriteProfile, SpriteBundleError


def valid_bundle() -> dict:
    return {
        "schema": "ardk.sprite-bundle.v1",
        "frames": [{"index": 0, "duration_ms": 100, "bounds": [0, 0, 32, 32]}],
        "tags": [{"name": "idle", "from": 0, "to": 0, "direction": "forward"}],
        "layers": [{"name": "body", "opacity": 255, "material_role": "matter"}],
        "slices": [{"name": "center", "bounds": [0, 0, 32, 32], "pivot": [16, 28]}],
        "palette_roles": ["basalt", "current", "lumen"],
        "optical_masks": ["occluder", "emissive"],
    }


def test_retro_modern_profile_requires_editable_animation_and_optical_facts() -> None:
    bundle = RetroModernSpriteProfile().validate_bundle(valid_bundle())
    assert bundle.frame_count == 1
    assert bundle.material_roles == ("matter",)
    assert bundle.optical_masks == ("occluder", "emissive")


@pytest.mark.parametrize("field", ["tags", "layers", "slices", "palette_roles", "optical_masks"])
def test_retro_modern_profile_rejects_incomplete_sprite_bundles(field: str) -> None:
    bundle = valid_bundle()
    bundle[field] = []
    with pytest.raises(SpriteBundleError):
        RetroModernSpriteProfile().validate_bundle(bundle)
