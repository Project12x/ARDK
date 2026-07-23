"""Approval, byte, portability, and writer coverage for CRAM deployments."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest


TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.genesis_palette_deployment import (  # noqa: E402
    GENESIS_PALETTE_DEPLOYMENT_CRAM_SUFFIX,
    GENESIS_PALETTE_DEPLOYMENT_METADATA_SUFFIX,
    GenesisPaletteDeploymentError,
    build_genesis_palette_deployment,
    write_genesis_palette_deployment,
)
from pipeline.palette_plan import PalettePlanApproval  # noqa: E402
from pipeline.palette_preview import build_palette_preview_bundle  # noqa: E402
from pipeline.tests.test_palette_preview import (  # noqa: E402
    BLUE,
    RED,
    _plan_and_sources,
    _write_fixture,
)


def _approved_deployment(root: Path, *, target: str = "genesis+sega_cd"):
    paths = _write_fixture(
        root,
        target=target,
        images={
            "hero.png": (8, 8, [RED] * 64),
            "fx.png": (8, 8, [BLUE] * 64),
        },
        assets=[
            {
                "asset_id": "hero",
                "path": "../../assets/hero.png",
                "role": "player",
                "layer": "sprites",
                "palette_role": "PAL1",
            },
            {
                "asset_id": "fx",
                "path": "../../assets/fx.png",
                "role": "player",
                "layer": "sprites",
                "palette_role": "PAL3",
            },
        ],
    )
    plan, sources = _plan_and_sources(paths)
    bundle = build_palette_preview_bundle(plan, sources)
    approval = PalettePlanApproval.approve(
        plan,
        reviewed_by="test-reviewer",
        note="Exact target-byte fixture reviewed",
    )
    deployment = build_genesis_palette_deployment(
        plan,
        approval,
        bundle,
        sources,
        deployment_id="test.palette.scene",
    )
    return plan, sources, bundle, approval, deployment


def test_deployment_binds_approved_tuple_and_emits_occupied_banks(tmp_path):
    plan, _sources, bundle, approval, deployment = _approved_deployment(
        tmp_path / "project"
    )

    assert deployment.plan_sha256 == plan.digest
    assert deployment.approval_sha256 == approval.digest
    assert deployment.preview_proof_sha256 == bundle.proof.digest
    assert deployment.target_id == "genesis+sega_cd"
    assert deployment.display_domain_id == "genesis.vdp"
    assert deployment.cram_data == bundle.cram_data
    assert [item.bank_index for item in deployment.ranges] == [1, 3]
    assert [item.cram_start for item in deployment.ranges] == [16, 48]
    assert all(item.color_count == 16 and item.byte_length == 32 for item in deployment.ranges)

    metadata = json.loads(deployment.to_json())
    assert metadata["application"] == {
        "hardware_write_scheduling": "consumer-owned",
        "plan_approved": True,
        "preview_source_replayed": True,
        "state": "runtime-ready",
    }
    assert metadata["target"]["cram_word_byte_order"] == "big"
    effects = metadata["color_effects"]["shadow_highlight"]
    assert effects["supported"] is True
    assert effects["activation"] == "consumer-owned-disabled-by-default"
    assert set(effects["modes"]) == {"shadow", "normal", "highlight"}
    assert "path" not in deployment.to_json().lower()
    assert "timestamp" not in deployment.to_json().lower()


@pytest.mark.parametrize("target", ["genesis", "genesis+sega_cd"])
def test_deployment_is_portable_across_genesis_vdp_compositions(tmp_path, target):
    _plan, _sources, _bundle, _approval, deployment = _approved_deployment(
        tmp_path / target.replace("+", "_"),
        target=target,
    )
    assert deployment.target_id == target
    assert deployment.display_domain_id == "genesis.vdp"
    assert len(deployment.cram_data) == 128


def test_deployment_requires_approval_and_exact_source_replay(tmp_path):
    plan, sources, bundle, _approval, _deployment = _approved_deployment(
        tmp_path / "project"
    )
    rejected = PalettePlanApproval.reject(plan, reviewed_by="test-reviewer")

    with pytest.raises(GenesisPaletteDeploymentError, match="no approval"):
        build_genesis_palette_deployment(
            plan,
            None,
            bundle,
            sources,
            deployment_id="test.palette.scene",
        )
    with pytest.raises(GenesisPaletteDeploymentError, match="not approved"):
        build_genesis_palette_deployment(
            plan,
            rejected,
            bundle,
            sources,
            deployment_id="test.palette.scene",
        )
    tampered = dict(sources)
    source_id = next(key for key in tampered if key != "system-profile")
    tampered[source_id] = tampered[source_id] + b"\x00"
    approval = PalettePlanApproval.approve(plan, reviewed_by="test-reviewer")
    with pytest.raises(GenesisPaletteDeploymentError):
        build_genesis_palette_deployment(
            plan,
            approval,
            bundle,
            tampered,
            deployment_id="test.palette.scene",
        )


def test_writer_is_exact_and_refuses_overwrite(tmp_path):
    _plan, _sources, _bundle, _approval, deployment = _approved_deployment(
        tmp_path / "project"
    )
    prefix = tmp_path / "out" / "scene"
    paths = write_genesis_palette_deployment(deployment, prefix)

    assert paths["cram"].name == "scene" + GENESIS_PALETTE_DEPLOYMENT_CRAM_SUFFIX
    assert (
        paths["metadata"].name
        == "scene" + GENESIS_PALETTE_DEPLOYMENT_METADATA_SUFFIX
    )
    assert paths["cram"].read_bytes() == deployment.cram_data
    assert paths["metadata"].read_text(encoding="ascii") == deployment.to_json()
    with pytest.raises(GenesisPaletteDeploymentError, match="already exists"):
        write_genesis_palette_deployment(deployment, prefix)
