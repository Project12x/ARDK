"""Byte-exact coverage for proved Genesis plane compaction."""

from __future__ import annotations

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import sys

from PIL import Image
import pytest


TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.art_profiles import (  # noqa: E402
    GameArtDirectionProfile,
    SystemCapabilityProfile,
)
from pipeline.genesis_export import flip_tile_h, flip_tile_hv, flip_tile_v  # noqa: E402
from pipeline.genesis_plane import (  # noqa: E402
    GENESIS_PLANE_MAP_SUFFIX,
    GENESIS_PLANE_METADATA_SUFFIX,
    GENESIS_PLANE_TILES_SUFFIX,
    GenesisPlaneError,
    compact_palette_preview_assignment,
    compact_palette_preview_bundle,
    write_genesis_plane_compaction,
)
from pipeline.palette_plan import plan_palette_scene  # noqa: E402
from pipeline.palette_preview import build_palette_preview_bundle  # noqa: E402
from pipeline.snes_genesis_scene import pack_genesis_tile  # noqa: E402


TRANSPARENT = (255, 0, 255, 255)
RED = (255, 0, 0, 255)


def _pattern_a() -> list[int]:
    pixels = [0] * 64
    for x, y in ((0, 0), (1, 0), (2, 1), (5, 2), (3, 6), (7, 7)):
        pixels[y * 8 + x] = 1
    return pixels


def _indices_from_packed(tile: bytes) -> list[int]:
    pixels: list[int] = []
    for packed in tile:
        pixels.extend((packed >> 4, packed & 0x0F))
    return pixels


def _write_indexed_tiles(path: Path, tiles: list[bytes]) -> None:
    image = Image.new("RGBA", (len(tiles) * 8, 8), TRANSPARENT)
    pixels = image.load()
    for tile_x, tile in enumerate(tiles):
        indices = _indices_from_packed(tile)
        for y in range(8):
            for x in range(8):
                pixels[tile_x * 8 + x, y] = RED if indices[y * 8 + x] else TRANSPARENT
    image.save(path)


def _build_bundle(
    root: Path,
    *,
    multiple: bool = False,
    image_size: tuple[int, int] | None = None,
):
    systems = root / "profiles" / "systems"
    games = root / "profiles" / "games"
    scenes = root / "profiles" / "scenes"
    assets_dir = root / "assets"
    for directory in (systems, games, scenes, assets_dir):
        directory.mkdir(parents=True, exist_ok=True)
    (root / ".ardk.yaml").write_text("version: 1\n", encoding="utf-8")

    first = pack_genesis_tile(_pattern_a())
    solid = pack_genesis_tile([1] * 64)
    source_tiles = [
        first,
        flip_tile_h(first),
        flip_tile_v(first),
        flip_tile_hv(first),
        first,
        solid,
    ]
    image_paths = [assets_dir / "plane.png"]
    if image_size is None:
        _write_indexed_tiles(image_paths[0], source_tiles)
    else:
        Image.new("RGBA", image_size, RED).save(image_paths[0])
    if multiple:
        image_paths.append(assets_dir / "second.png")
        _write_indexed_tiles(image_paths[1], [solid])

    system = SystemCapabilityProfile.from_console_registry(
        "genesis",
        display_domain="genesis.vdp",
    )
    system.optimization_defaults = {
        "preferred_palette_roles": {
            "PAL0": "world",
            "PAL1": "actors",
            "PAL2": "secondary",
            "PAL3": "ui_fx",
        },
        "scoring_weights": {"palette_fit": 1.0, "palette_reuse": 1.0},
    }
    system_path = systems / "system.json"
    system.save(system_path)

    art = GameArtDirectionProfile(
        game_id="genesis_plane_test",
        display_name="Genesis Plane Test",
        target_system="genesis",
        asset_roles={"player": {"desired_palette": "PAL2"}},
        scoring_weights={"palette_fit": 1.0, "palette_reuse": 1.0},
    )
    art_path = games / "art.json"
    art.save(art_path)

    assets = [
        {
            "asset_id": "plane",
            "path": "../../assets/plane.png",
            "role": "player",
            "layer": "sprites",
            "palette_role": "PAL2",
        }
    ]
    if multiple:
        assets.append(
            {
                "asset_id": "second",
                "path": "../../assets/second.png",
                "role": "player",
                "layer": "sprites",
                "palette_role": "PAL2",
            }
        )
    scene_path = scenes / "scene.json"
    scene_path.write_text(
        json.dumps(
            {
                "scene_id": "plane_scene",
                "display_name": "Plane Scene",
                "target_system": "genesis",
                "scene_type": "test",
                "assets": assets,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    plan = plan_palette_scene(system_path, art_path, scene_path, project_root=root)
    sources = {
        "system-profile": system_path.read_bytes(),
        **{
            source["source_id"]: (
                assets_dir / Path(source["locator"]).name
            ).read_bytes()
            for source in plan.body["inputs"]["asset_sources"]
        },
    }
    return build_palette_preview_bundle(plan, sources), first, solid


def test_compaction_is_byte_exact_and_uses_h_v_hv_matches(tmp_path):
    bundle, first, solid = _build_bundle(tmp_path / "project")

    result = compact_palette_preview_bundle(
        bundle,
        base_tile=0x120,
        palette_bank=2,
        priority=True,
    )

    assert result.tile_data == first + solid
    assert result.name_table == b"".join(
        word.to_bytes(2, "big")
        for word in (0xC120, 0xC920, 0xD120, 0xD920, 0xC120, 0xC121)
    )
    assert result.source_palette_bank == 2
    assert result.palette_bank == 2
    assert result.base_tile == 0x120
    assert result.priority is True
    assert result.stats.to_dict() == {
        "total_tiles": 6,
        "unique_tiles": 2,
        "exact_matches": 1,
        "h_flip_matches": 1,
        "v_flip_matches": 1,
        "hv_flip_matches": 1,
        "saved_tiles": 4,
    }

    repeated = compact_palette_preview_bundle(
        bundle,
        base_tile=0x120,
        palette_bank=2,
        priority=True,
    )
    assert repeated == result
    assert repeated.to_json() == result.to_json()
    metadata = json.loads(result.to_json())
    assert "path" not in result.to_json().lower()
    assert "timestamp" not in result.to_json().lower()
    assert metadata["artifacts"]["tiles"]["bytes"] == 64
    assert metadata["artifacts"]["name_table"]["bytes"] == 12
    assert metadata["target"]["name_word_encoding"] == "genesis_vdp_name_word"
    assert metadata["target"]["name_word_bits"] == 16
    assert metadata["target"]["name_word_byte_order"] == "big"
    assert metadata["target"]["legal_plane_cell_geometries"] == [
        [32, 32],
        [64, 32],
        [32, 64],
        [64, 64],
        [128, 32],
        [32, 128],
    ]
    assert metadata["geometry"] == {
        "width": 48,
        "height": 8,
        "tile_columns": 6,
        "tile_rows": 1,
        "selected_plane_columns": 32,
        "selected_plane_rows": 32,
        "source_row_stride_bytes": 12,
        "destination_row_stride_bytes": 64,
        "row_copy_bytes": 12,
        "requires_row_stride_copy": False,
    }


def test_default_bank_comes_from_proved_assignment_and_bank_can_be_remapped(tmp_path):
    bundle, _first, _solid = _build_bundle(tmp_path / "project")

    proved = compact_palette_preview_bundle(bundle)
    remapped = compact_palette_preview_bundle(bundle, palette_bank=3)

    assert proved.source_palette_bank == proved.palette_bank == 2
    assert int.from_bytes(proved.name_table[:2], "big") == 0x4000
    assert remapped.source_palette_bank == 2
    assert remapped.palette_bank == 3
    assert int.from_bytes(remapped.name_table[:2], "big") == 0x6000


def test_writer_emits_only_result_bytes_and_refuses_overwrite(tmp_path):
    bundle, _first, _solid = _build_bundle(tmp_path / "project")
    result = compact_palette_preview_bundle(bundle, base_tile=7)

    paths = write_genesis_plane_compaction(result, tmp_path / "out" / "title")

    assert paths["tiles"].name == "title" + GENESIS_PLANE_TILES_SUFFIX
    assert paths["name_table"].name == "title" + GENESIS_PLANE_MAP_SUFFIX
    assert paths["metadata"].name == "title" + GENESIS_PLANE_METADATA_SUFFIX
    assert paths["tiles"].read_bytes() == result.tile_data
    assert paths["name_table"].read_bytes() == result.name_table
    assert paths["metadata"].read_text(encoding="ascii") == result.to_json()
    with pytest.raises(GenesisPlaneError, match="already exists"):
        write_genesis_plane_compaction(result, tmp_path / "out" / "title")

    tampered_map = bytes([result.name_table[0] ^ 0x08]) + result.name_table[1:]
    with pytest.raises(GenesisPlaneError, match="does not reconstruct"):
        replace(result, name_table=tampered_map)


def test_rejects_tampering_confined_to_padded_9x9_edges(tmp_path):
    bundle, _first, _solid = _build_bundle(
        tmp_path / "project",
        image_size=(9, 9),
    )
    result = compact_palette_preview_bundle(bundle)

    assert result.tile_columns == result.tile_rows == 2
    assert result.stats.unique_tiles == 4
    assert result.source_tiled_indices_sha256 == sha256(bundle.indices_data).hexdigest()
    tampered_tiles = bytearray(result.tile_data)
    bottom_right_tile = 3 * 32
    assert tampered_tiles[bottom_right_tile] == 0x10
    assert tampered_tiles[bottom_right_tile + 4] == 0
    # Global (9, 8) and (8, 9) are outside the visible 9x9 rectangle.
    tampered_tiles[bottom_right_tile] |= 0x01
    tampered_tiles[bottom_right_tile + 4] |= 0x10

    with pytest.raises(GenesisPlaneError, match="proved tiled indices"):
        replace(result, tile_data=bytes(tampered_tiles))


def test_rejects_multiple_assignments_invalid_indices_and_out_of_range_placement(
    tmp_path,
):
    bundle, _first, _solid = _build_bundle(tmp_path / "single")
    multiple, _first, _solid = _build_bundle(tmp_path / "multiple", multiple=True)

    with pytest.raises(GenesisPlaneError, match="exactly one assignment"):
        compact_palette_preview_bundle(multiple)

    invalid = bytearray(bundle.indices_data)
    invalid[0] ^= 0x01
    with pytest.raises(GenesisPlaneError, match="artifact digest mismatch"):
        compact_palette_preview_assignment(bundle.proof, bytes(invalid))

    with pytest.raises(GenesisPlaneError, match="tile-index range"):
        compact_palette_preview_bundle(bundle, base_tile=0x7FF)
    with pytest.raises(GenesisPlaneError, match="palette_bank"):
        compact_palette_preview_bundle(bundle, palette_bank=4)
    with pytest.raises(GenesisPlaneError, match="priority"):
        compact_palette_preview_bundle(bundle, priority=1)
