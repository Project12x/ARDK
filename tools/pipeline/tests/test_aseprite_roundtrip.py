from __future__ import annotations

from tools.pipeline.integrations.aseprite import AsepriteFrame, AsepriteLayer, AsepriteMetadata, AsepriteSlice, AsepriteTag
from tools.pipeline.sprite_bundle import aseprite_to_sprite_bundle


def test_aseprite_metadata_round_trip_preserves_tags_layers_slices_pivots_and_durations() -> None:
    metadata = AsepriteMetadata(
        frames=[AsepriteFrame("idle_0", 0, 0, 32, 32, 100, 0)],
        tags=[AsepriteTag("idle", 0, 0, "forward", "#ffffff")],
        layers=[AsepriteLayer("body", 255, "normal")],
        slices=[AsepriteSlice("center", 0, 0, 32, 32, 16, 28)],
        image_path="player.png",
        image_width=32,
        image_height=32,
        frame_width=32,
        frame_height=32,
        format="RGBA8888",
        scale=1,
    )

    bundle = aseprite_to_sprite_bundle(
        metadata,
        material_roles={"body": "matter"},
        palette_roles=("basalt", "current"),
        optical_masks=("occluder",),
    )

    assert bundle["frames"][0]["duration_ms"] == 100
    assert bundle["tags"][0]["name"] == "idle"
    assert bundle["layers"][0]["material_role"] == "matter"
    assert bundle["slices"][0]["pivot"] == [16, 28]
