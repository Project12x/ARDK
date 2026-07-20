"""Integration coverage for the merged art optimization contract."""

from hashlib import sha256
from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pipeline
from pipeline.art_optimizer import ArtSceneManifest, load_and_analyze_scene
from pipeline.art_profiles import (
    ArtOptimizationContract,
    GameArtDirectionProfile,
    SystemCapabilityProfile,
    load_art_optimization_contract,
)


REPO_ROOT = Path(__file__).resolve().parents[3]
SYSTEM_PROFILE = REPO_ROOT / "profiles" / "systems" / "genesis.json"
ART_DIRECTION = REPO_ROOT / "profiles" / "games" / "example_genesis_style.json"
SCENE_MANIFEST = REPO_ROOT / "profiles" / "scenes" / "example_genesis_scene.json"


def _digest(path: str | Path) -> str:
    return sha256(Path(path).read_bytes()).hexdigest()


def test_art_profile_contract_is_part_of_the_public_pipeline_api():
    expected = {
        "ArtProfileError",
        "SystemCapabilityProfile",
        "GameArtDirectionProfile",
        "ArtOptimizationContract",
        "load_art_optimization_contract",
    }

    assert expected <= set(pipeline.__all__)
    assert pipeline.SystemCapabilityProfile is SystemCapabilityProfile
    assert pipeline.GameArtDirectionProfile is GameArtDirectionProfile
    assert pipeline.ArtOptimizationContract is ArtOptimizationContract

    contract = load_art_optimization_contract(SYSTEM_PROFILE, ART_DIRECTION)
    assert contract.system.matches("genesis")
    assert contract.art_direction.target_system == "genesis"
    assert contract.validate() == []


def test_scene_manifest_resolves_visible_assets_from_its_own_directory():
    scene = ArtSceneManifest.load(SCENE_MANIFEST)

    assert scene.scene_id == "example_genesis_scene"
    assert len(scene.visible_assets) == 3
    assert all(Path(asset.path).is_absolute() for asset in scene.visible_assets)
    assert all(Path(asset.path).is_file() for asset in scene.visible_assets)


def test_sample_scene_analysis_is_deterministic_and_read_only():
    scene = ArtSceneManifest.load(SCENE_MANIFEST)
    before = {asset.path: _digest(asset.path) for asset in scene.visible_assets}

    report = load_and_analyze_scene(SYSTEM_PROFILE, ART_DIRECTION, SCENE_MANIFEST)

    after = {asset.path: _digest(asset.path) for asset in scene.visible_assets}
    assert after == before
    assert report.scene_summary["scene_id"] == "example_genesis_scene"
    assert len(report.assets) == 3
    assert report.verdict["palette_fit"] == "pressure"
    assert [slot.palette_role for slot in report.palette_plan] == [
        "PAL0",
        "PAL1",
        "PAL2",
        "PAL3",
    ]
