"""PalettePlan v1 portability, validation, approval, and CLI coverage."""

from __future__ import annotations

from hashlib import sha256
import importlib
import json
from pathlib import Path
import subprocess
import sys

from PIL import Image
import pytest


TOOLS_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = TOOLS_ROOT.parent
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.art_profiles import (  # noqa: E402
    GameArtDirectionProfile,
    SystemCapabilityProfile,
)
from pipeline.palette_plan import (  # noqa: E402
    PALETTE_PLAN_SCHEMA,
    PalettePlan,
    PalettePlanApproval,
    PalettePlanError,
    plan_palette_scene,
    require_approved_plan,
    write_palette_plan,
)
from pipeline.plan_palettes import main as plan_palettes_main  # noqa: E402
from configs.console_registry import canonical_json as canonical_console_json  # noqa: E402


LEVELS = (0, 36, 73, 109, 146, 182, 219, 255)
SIMPLE_COLORS = ((0, 0, 0), (36, 0, 0), (0, 36, 0))
OVER_BUDGET_COLORS = tuple(
    (red, green, 0)
    for red in LEVELS[:4]
    for green in LEVELS[:4]
)
MOVE_PRIMARY_COLORS = OVER_BUDGET_COLORS[:9]
MOVE_SECONDARY_COLORS = (
    OVER_BUDGET_COLORS[0],
    *OVER_BUDGET_COLORS[9:],
)


def _write_png(path: Path, colors) -> None:
    repeated = [(*colors[index % len(colors)], 255) for index in range(64)]
    image = Image.new("RGBA", (8, 8))
    image.putdata(repeated)
    image.save(path)


def _write_fixture(
    root: Path,
    *,
    target: str = "genesis",
    colors=SIMPLE_COLORS,
    protected_colors=None,
    assets=None,
) -> tuple[Path, Path, Path, Path]:
    systems = root / "profiles" / "systems"
    games = root / "profiles" / "games"
    scenes = root / "profiles" / "scenes"
    asset_dir = root / "assets"
    for directory in (systems, games, scenes, asset_dir):
        directory.mkdir(parents=True, exist_ok=True)
    (root / ".ardk.yaml").write_text("version: 1\n", encoding="utf-8")

    image_path = asset_dir / "hero.png"
    _write_png(image_path, colors)

    system = SystemCapabilityProfile.from_console_registry(
        target,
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
        game_id="plan_test",
        display_name="Palette Plan Test",
        target_system=target,
        asset_roles={"player": {"desired_palette": "PAL1"}},
        protected_colors=list(protected_colors or []),
        scoring_weights={"palette_fit": 1.0, "palette_reuse": 1.0},
    )
    art_path = games / "art.json"
    art.save(art_path)

    scene_assets = assets or [
        {
            "asset_id": "hero",
            "path": "../../assets/hero.png",
            "role": "player",
            "layer": "sprites",
            "palette_role": "PAL1",
            "max_simultaneous": 1,
        }
    ]
    scene = {
        "scene_id": "plan_scene",
        "display_name": "Plan Scene",
        "target_system": target,
        "scene_type": "test",
        "assets": scene_assets,
    }
    scene_path = scenes / "scene.json"
    scene_path.write_text(
        json.dumps(scene, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return system_path, art_path, scene_path, image_path


def _plan(paths) -> PalettePlan:
    return plan_palette_scene(paths[0], paths[1], paths[2])


def _write_move_fixture(
    root: Path,
    *,
    target: str = "genesis",
    primary_colors=MOVE_PRIMARY_COLORS,
    secondary_colors=MOVE_SECONDARY_COLORS,
    protected_colors=None,
    destination_colors=None,
) -> tuple[Path, Path, Path, Path]:
    assets = [
        {
            "asset_id": "primary",
            "path": "../../assets/hero.png",
            "role": "player",
            "layer": "sprites",
            "palette_role": "PAL1",
        },
        {
            "asset_id": "secondary",
            "path": "../../assets/secondary.png",
            "role": "enemy",
            "layer": "sprites",
            "palette_role": "PAL1",
        },
    ]
    if destination_colors is not None:
        assets.append(
            {
                "asset_id": "resident",
                "path": "../../assets/resident.png",
                "role": "npc",
                "layer": "sprites",
                "palette_role": "PAL2",
            }
        )
    paths = _write_fixture(
        root,
        target=target,
        colors=primary_colors,
        protected_colors=protected_colors,
        assets=assets,
    )
    _write_png(root / "assets" / "secondary.png", secondary_colors)
    if destination_colors is not None:
        _write_png(root / "assets" / "resident.png", destination_colors)
    return paths


def _file_hashes(paths) -> dict[Path, str]:
    return {path: sha256(path.read_bytes()).hexdigest() for path in paths}


def test_plan_is_portable_deeply_immutable_hashable_and_round_trips(tmp_path):
    paths = _write_fixture(tmp_path / "checkout")
    first = _plan(paths)
    repeated = _plan(paths)
    loaded = PalettePlan.from_json(first.to_json(), validate_active_registry=True)
    payload = first.to_dict()

    assert first == repeated == loaded
    assert first.digest == repeated.digest == payload["digest"]["value"]
    assert hash(first) == hash(loaded)
    assert payload["schema"] == PALETTE_PLAN_SCHEMA
    assert first.to_json() == repeated.to_json() == loaded.to_json()
    assert str(tmp_path) not in first.to_json()
    assert "\\" not in first.to_json()
    assert first.body["application"] == {
        "state": "not-applied",
        "approval_required": True,
        "indexed_preview_required": True,
    }

    with pytest.raises(TypeError):
        first.body["scene"] = {}  # type: ignore[index]
    with pytest.raises(AttributeError):
        first.body["assignments"].append({})  # type: ignore[union-attr]
    payload["plan"]["scene"]["display_name"] = "mutated copy"
    assert first.body["scene"]["display_name"] == "Plan Scene"


def test_identical_fixture_roots_produce_identical_plan_bytes(tmp_path):
    first = _plan(_write_fixture(tmp_path / "one"))
    second = _plan(_write_fixture(tmp_path / "two"))

    assert first.digest == second.digest
    assert first.to_json() == second.to_json()
    assert [
        source["locator"] for source in first.body["inputs"]["asset_sources"]
    ] == ["../../assets/hero.png"]


def test_cross_slot_move_relief_is_ranked_without_mutating_baseline(tmp_path):
    plan = _plan(_write_move_fixture(tmp_path / "checkout"))
    body = plan.to_dict()["plan"]
    candidates = body["move_candidates"]

    assert body["generator"]["version"] == "1.1.0"
    assert body["solver"] == {
        "status": "proposed",
        "ordering": (
            "excess-reduction-source-excess-request-added-reuse-scene-bank"
        ),
        "cross_slot_assignment": "single-move-candidates",
    }
    assert len(candidates) == 6
    assert [candidate["rank"] for candidate in candidates] == list(range(1, 7))
    assert [
        candidate["move_id"] for candidate in candidates[:3]
    ] == [
        "move:0001:bank:0",
        "move:0001:bank:2",
        "move:0001:bank:3",
    ]

    first = candidates[0]
    assert first["assignment_id"] == "asset:secondary"
    assert first["source_slot_id"] == "genesis.vdp:bank:1"
    assert first["destination_slot_id"] == "genesis.vdp:bank:0"
    assert first["palette_access_group_id"] == "sprite"
    assert first["evaluation_basis"] == "baseline-unions-before-reduction"
    assert first["outcome"] == "resolves-source-pressure"
    assert first["requested_slot_deviation"] is True
    assert first["source"] == {
        "unique_colors_before": 16,
        "unique_colors_after": 9,
        "excess_before": 1,
        "excess_after": 0,
        "colors_released": first["source"]["colors_released"],
    }
    assert len(first["source"]["colors_released"]) == 7
    assert first["destination"]["unique_colors_before"] == 0
    assert first["destination"]["unique_colors_after"] == 8
    assert len(first["destination"]["colors_added"]) == 8
    assert first["destination"]["colors_reused"] == []
    assert first["combined"] == {
        "excess_before": 1,
        "excess_after": 0,
        "excess_reduction": 1,
        "palette_entries_before": 16,
        "palette_entries_after": 17,
    }
    assert first["affected_reduction_ids"] == [
        "reduction:genesis.vdp:bank:1"
    ]
    assert first["requires_replan"] is True

    assignments = {item["assignment_id"]: item for item in body["assignments"]}
    assert assignments["asset:primary"]["assigned_slot_id"] == (
        "genesis.vdp:bank:1"
    )
    assert assignments["asset:secondary"]["assigned_slot_id"] == (
        "genesis.vdp:bank:1"
    )
    source_slot = next(
        slot for slot in body["slots"] if slot["slot_id"] == "genesis.vdp:bank:1"
    )
    assert source_slot["assignment_ids"] == ["asset:primary", "asset:secondary"]
    assert source_slot["reduction_id"] == "reduction:genesis.vdp:bank:1"
    assert body["reduction_proposals"][0]["slot_id"] == source_slot["slot_id"]


def test_move_projection_uses_exact_shared_color_unions(tmp_path):
    destination_colors = (
        MOVE_SECONDARY_COLORS[0],
        MOVE_SECONDARY_COLORS[1],
        OVER_BUDGET_COLORS[1],
    )
    plan = _plan(
        _write_move_fixture(
            tmp_path / "checkout",
            destination_colors=destination_colors,
        )
    )
    candidate = next(
        item
        for item in plan.to_dict()["plan"]["move_candidates"]
        if item["assignment_id"] == "asset:secondary"
        and item["destination_slot_id"] == "genesis.vdp:bank:2"
    )

    released = {
        tuple(record["rgb"]) for record in candidate["source"]["colors_released"]
    }
    added = {
        tuple(record["rgb"])
        for record in candidate["destination"]["colors_added"]
    }
    reused = {
        tuple(record["rgb"])
        for record in candidate["destination"]["colors_reused"]
    }
    assert candidate["source"]["unique_colors_after"] == 9
    assert len(released) == 7
    assert MOVE_SECONDARY_COLORS[0] not in released
    assert candidate["destination"]["unique_colors_before"] == 3
    assert candidate["destination"]["unique_colors_after"] == 9
    assert len(added) == 6
    assert reused == {
        MOVE_SECONDARY_COLORS[0],
        MOVE_SECONDARY_COLORS[1],
    }
    assert candidate["combined"]["palette_entries_before"] == 19
    assert candidate["combined"]["palette_entries_after"] == 18


def test_move_that_transfers_pressure_to_destination_is_not_emitted(tmp_path):
    destination_colors = tuple(
        (red, green, 36)
        for red in LEVELS[:4]
        for green in LEVELS[:3]
    )[:10]
    plan = _plan(
        _write_move_fixture(
            tmp_path / "checkout",
            destination_colors=destination_colors,
        )
    )

    assert plan.body["move_candidates"]
    assert all(
        candidate["destination_slot_id"] != "genesis.vdp:bank:2"
        for candidate in plan.body["move_candidates"]
    )


def test_partial_source_relief_is_explicit_and_still_requires_replan(tmp_path):
    secondary_colors = ((0, 0, 36), (36, 0, 36))
    plan = _plan(
        _write_move_fixture(
            tmp_path / "checkout",
            primary_colors=OVER_BUDGET_COLORS,
            secondary_colors=secondary_colors,
        )
    )
    candidates = plan.to_dict()["plan"]["move_candidates"]

    assert len(candidates) == 3
    assert {candidate["assignment_id"] for candidate in candidates} == {
        "asset:secondary"
    }
    for candidate in candidates:
        assert candidate["outcome"] == "reduces-source-pressure"
        assert candidate["source"]["excess_before"] == 3
        assert candidate["source"]["excess_after"] == 1
        assert candidate["combined"]["excess_reduction"] == 2
        assert candidate["requires_replan"] is True


def test_move_candidates_are_portable_repeatable_and_target_composition_neutral(
    tmp_path,
):
    first = _plan(_write_move_fixture(tmp_path / "one"))
    second = _plan(_write_move_fixture(tmp_path / "two"))
    assert first.to_json() == second.to_json()

    candidates_by_target = []
    for target in (
        "genesis+sega_cd",
        "genesis+sega_32x",
        "genesis+sega_cd+sega_32x",
    ):
        plan = _plan(
            _write_move_fixture(tmp_path / target.replace("+", "-"), target=target)
        )
        candidates_by_target.append(plan.to_dict()["plan"]["move_candidates"])
    assert candidates_by_target[0] == candidates_by_target[1]
    assert candidates_by_target[1] == candidates_by_target[2]


def test_embedded_access_group_limits_candidate_destinations(tmp_path):
    plan = _plan(_write_move_fixture(tmp_path / "checkout"))
    body = plan.to_dict()["plan"]
    context = body["capability"]["selected_context"]
    for group in context["palette_access_groups"]:
        if group["id"] == "sprite":
            group["bank_indices"] = [1, 2]
    for group in context["palette_capability"]["access_groups"]:
        if group["id"] == "sprite":
            group["bank_indices"] = [1, 2]
    body["capability"]["selected_context_sha256"] = sha256(
        canonical_console_json(context).encode("ascii")
    ).hexdigest()

    plan_module = importlib.import_module("pipeline.palette_plan")
    analysis_colors = {
        analysis["assignment_id"]: {
            tuple(color) for color in analysis["color"]["snapped_colors"]
        }
        for analysis in body["analyses"]["assets"]
    }
    body["move_candidates"] = plan_module._build_move_candidates(
        assignments=body["assignments"],
        slots=body["slots"],
        analysis_colors=analysis_colors,
        access_group_banks={"sprite": (1, 2)},
        palette_format_id="genesis_cram_word",
    )

    restricted = PalettePlan(body)
    assert restricted.body["move_candidates"]
    assert {
        candidate["destination_slot_id"]
        for candidate in restricted.body["move_candidates"]
    } == {"genesis.vdp:bank:2"}


def test_candidate_tampering_solver_drift_and_legacy_reader(tmp_path):
    plan = _plan(_write_move_fixture(tmp_path / "checkout"))

    malformed_generator = plan.to_dict()["plan"]
    malformed_generator["generator"]["version"] = {}
    with pytest.raises(PalettePlanError, match="generator.version"):
        PalettePlan(malformed_generator)

    metric_tamper = plan.to_dict()["plan"]
    metric_tamper["move_candidates"][0]["combined"]["excess_reduction"] = 99
    with pytest.raises(PalettePlanError, match="canonical single-move search"):
        PalettePlan(metric_tamper)

    order_tamper = plan.to_dict()["plan"]
    order_tamper["move_candidates"].reverse()
    with pytest.raises(PalettePlanError, match="canonical single-move search"):
        PalettePlan(order_tamper)

    marker_tamper = plan.to_dict()["plan"]
    marker_tamper["solver"]["cross_slot_assignment"] = "not-run"
    with pytest.raises(PalettePlanError, match="solver marker"):
        PalettePlan(marker_tamper)

    legacy_body = plan.to_dict()["plan"]
    legacy_body["generator"]["version"] = "1.0.0"
    legacy_body["generator"]["algorithm"] = "scene-existing-target-reducer-v1"
    legacy_body["move_candidates"] = []
    legacy_body["solver"]["ordering"] = "scene-index-then-hardware-bank"
    legacy_body["solver"]["cross_slot_assignment"] = "not-run"
    legacy = PalettePlan(legacy_body)
    assert legacy.body["move_candidates"] == ()
    assert PalettePlan.from_json(legacy.to_json()) == legacy


def test_viable_candidate_does_not_make_blocked_baseline_approvable(tmp_path):
    protected = [
        {"name": f"locked_{index}", "rgb": list(color), "role": "locked"}
        for index, color in enumerate(OVER_BUDGET_COLORS)
    ]
    plan = _plan(
        _write_move_fixture(
            tmp_path / "checkout",
            protected_colors=protected,
        )
    )

    assert plan.body["move_candidates"]
    assert plan.solver_status == "blocked"
    with pytest.raises(PalettePlanError, match="cannot be approved"):
        PalettePlanApproval.approve(plan, reviewed_by="palette-director")


def test_same_volume_external_sources_use_content_addressed_locators(tmp_path):
    external_dir = tmp_path / "host-specific-layout" / "alice"
    external_dir.mkdir(parents=True)
    external_image = external_dir / "external.png"
    _write_png(external_image, SIMPLE_COLORS)
    paths = _write_fixture(
        tmp_path / "project",
        assets=[
            {
                "asset_id": "external-hero",
                "path": str(external_image),
                "role": "player",
                "layer": "sprites",
                "palette_role": "PAL1",
            }
        ],
    )

    plan = _plan(paths)
    source = plan.body["inputs"]["asset_sources"][0]
    assert source["locator"] == (
        f"external/{source['sha256'][:16]}/external.png"
    )
    assert "host-specific-layout" not in plan.to_json()
    assert str(tmp_path) not in plan.to_json()


def test_source_mutation_changes_source_and_plan_digests(tmp_path):
    paths = _write_fixture(tmp_path / "checkout")
    before = _plan(paths)
    before_source = before.body["inputs"]["asset_sources"][0]["sha256"]

    _write_png(paths[3], ((218, 0, 0), (0, 218, 0), (0, 0, 218)))
    after = _plan(paths)
    after_source = after.body["inputs"]["asset_sources"][0]["sha256"]

    assert before_source != after_source
    assert before.digest != after.digest


def test_over_budget_reduction_is_normalized_and_replayable(tmp_path):
    plan = _plan(
        _write_fixture(tmp_path / "checkout", colors=OVER_BUDGET_COLORS)
    )
    slot = next(item for item in plan.body["slots"] if item["legacy_label"] == "PAL1")
    proposal = plan.body["reduction_proposals"][0]

    assert len(slot["baseline_colors"]) == 16
    assert len(slot["proposed_colors"]) == 15
    assert slot["resolution_status"] == "proposed"
    assert proposal["slot_id"] == slot["slot_id"]
    assert proposal["merges"][0]["step"] == 1
    assert proposal["merges"][0]["affected_assignment_ids"] == ("asset:hero",)
    assert "affected_assets" not in proposal["merges"][0]
    assert plan.solver_status == "proposed"
    assert PalettePlan.from_json(plan.to_json()) == plan


def test_duplicate_asset_ids_are_rejected_but_duplicate_source_use_is_distinct(tmp_path):
    duplicate_id_assets = [
        {
            "asset_id": "same",
            "path": "../../assets/hero.png",
            "role": "player",
            "layer": "sprites",
            "palette_role": "PAL1",
        },
        {
            "asset_id": "same",
            "path": "../../assets/hero.png",
            "role": "player",
            "layer": "sprites",
            "palette_role": "PAL1",
        },
    ]
    bad_paths = _write_fixture(
        tmp_path / "duplicate-id",
        assets=duplicate_id_assets,
    )
    with pytest.raises(PalettePlanError, match="asset_id values must be unique"):
        _plan(bad_paths)

    duplicate_source_assets = [
        {
            "path": "../../assets/hero.png",
            "role": "player",
            "layer": "sprites",
            "palette_role": "PAL1",
        },
        {
            "path": "../../assets/hero.png",
            "role": "player",
            "layer": "sprites",
            "palette_role": "PAL1",
            "max_simultaneous": 2,
        },
    ]
    plan = _plan(
        _write_fixture(
            tmp_path / "duplicate-source",
            assets=duplicate_source_assets,
        )
    )
    assert len(plan.body["inputs"]["asset_sources"]) == 1
    assert [item["assignment_id"] for item in plan.body["assignments"]] == [
        "scene:0",
        "scene:1",
    ]
    assert [item["scene_index"] for item in plan.body["assignments"]] == [0, 1]
    assert [item["multiplicity"] for item in plan.body["assignments"]] == [1, 2]

    reversed_slots = [
        {
            "path": "../../assets/hero.png",
            "role": "player",
            "layer": "sprites",
            "palette_role": "PAL2",
        },
        {
            "path": "../../assets/hero.png",
            "role": "player",
            "layer": "sprites",
            "palette_role": "PAL1",
        },
    ]
    reversed_plan = _plan(
        _write_fixture(
            tmp_path / "reversed-slots",
            assets=reversed_slots,
        )
    )
    assert [
        item["legacy_slot_label"] for item in reversed_plan.body["assignments"]
    ] == ["PAL2", "PAL1"]


def test_approval_is_a_separate_digest_bound_receipt(tmp_path):
    plan = _plan(_write_fixture(tmp_path / "checkout"))
    original_json = plan.to_json()
    approved = PalettePlanApproval.approve(
        plan,
        reviewed_by="palette-director",
        note="indexed preview reviewed separately",
    )
    rejected = PalettePlanApproval.reject(plan, reviewed_by="palette-director")

    assert plan.to_json() == original_json
    assert approved.plan_sha256 == rejected.plan_sha256 == plan.digest
    assert approved.digest != rejected.digest
    assert PalettePlanApproval.from_json(approved.to_json()) == approved
    require_approved_plan(plan, approved)
    with pytest.raises(PalettePlanError, match="not approved"):
        require_approved_plan(plan, rejected)
    with pytest.raises(PalettePlanError, match="does not match"):
        require_approved_plan(
            plan,
            PalettePlanApproval("0" * 64, "approved", "palette-director"),
        )

    tampered_receipt = rejected.to_dict()
    tampered_receipt["approval"]["decision"] = "approved"
    with pytest.raises(PalettePlanError, match="approval digest mismatch"):
        PalettePlanApproval.from_dict(tampered_receipt)


def test_blocked_reduction_cannot_be_approved(tmp_path):
    protected = [
        {"name": f"locked_{index}", "rgb": list(color), "role": "locked"}
        for index, color in enumerate(OVER_BUDGET_COLORS)
    ]
    plan = _plan(
        _write_fixture(
            tmp_path / "checkout",
            colors=OVER_BUDGET_COLORS,
            protected_colors=protected,
        )
    )

    assert plan.solver_status == "blocked"
    assert plan.body["move_candidates"] == ()
    assert plan.body["reduction_proposals"][0]["remaining_excess"] == 1
    with pytest.raises(PalettePlanError, match="cannot be approved"):
        PalettePlanApproval.approve(plan, reviewed_by="palette-director")


def test_parser_rejects_duplicate_keys_nonfinite_numbers_and_tampering(tmp_path):
    plan = _plan(
        _write_fixture(tmp_path / "checkout", colors=OVER_BUDGET_COLORS)
    )
    with pytest.raises(PalettePlanError, match="duplicate object key"):
        PalettePlan.from_json('{"schema":"one","schema":"two"}')
    with pytest.raises(PalettePlanError, match="non-standard number"):
        PalettePlan.from_json('{"schema": NaN}')

    digest_tamper = plan.to_dict()
    digest_tamper["plan"]["scene"]["display_name"] = "tampered"
    with pytest.raises(PalettePlanError, match="digest mismatch"):
        PalettePlan.from_dict(digest_tamper)

    replay_tamper = plan.to_dict()["plan"]
    merge = replay_tamper["reduction_proposals"][0]["merges"][0]
    merge["target_rgb"] = merge["source_rgb"]
    with pytest.raises(PalettePlanError, match="unreplayable"):
        PalettePlan(replay_tamper)

    native_tamper = plan.to_dict()["plan"]
    native_tamper["slots"][1]["baseline_colors"][0]["native"]["value"] ^= 2
    with pytest.raises(PalettePlanError, match="does not encode"):
        PalettePlan(native_tamper)

    source_tamper = plan.to_dict()["plan"]
    source_tamper["assignments"][0]["source_id"] = "system-profile"
    with pytest.raises(PalettePlanError, match="scene-asset source"):
        PalettePlan(source_tamper)

    target_tamper = plan.to_dict()["plan"]
    target_tamper["scene"]["target_system"] = "snes"
    with pytest.raises(PalettePlanError, match="scene target does not match"):
        PalettePlan(target_tamper)

    baseline_tamper = _plan(_write_fixture(tmp_path / "baseline-tamper")).to_dict()[
        "plan"
    ]
    pal1 = next(
        item for item in baseline_tamper["slots"] if item["legacy_label"] == "PAL1"
    )
    for field in ("baseline_colors", "proposed_colors"):
        pal1[field][0] = {
            "rgb": [73, 0, 0],
            "native": {"format_id": "genesis_cram_word", "value": 4},
        }
    with pytest.raises(PalettePlanError, match="do not match assigned analyses"):
        PalettePlan(baseline_tamper)

    context_tamper = plan.to_dict()["plan"]
    context = context_tamper["capability"]["selected_context"]
    context["palette_access_groups"][0]["bank_indices"] = [1]
    context_tamper["capability"]["selected_context_sha256"] = sha256(
        canonical_console_json(context).encode("ascii")
    ).hexdigest()
    with pytest.raises(PalettePlanError, match="contradicts palette capability"):
        PalettePlan(context_tamper)

    duplicate_selected = plan.to_dict()["plan"]
    selected_context = duplicate_selected["capability"]["selected_context"]
    selected_context["palette_access_groups"].append(
        dict(selected_context["palette_access_groups"][0])
    )
    duplicate_selected["capability"]["selected_context_sha256"] = sha256(
        canonical_console_json(selected_context).encode("ascii")
    ).hexdigest()
    with pytest.raises(PalettePlanError, match="duplicate palette group"):
        PalettePlan(duplicate_selected)

    duplicate_full = plan.to_dict()["plan"]
    full_context = duplicate_full["capability"]["selected_context"]
    full_context["palette_capability"]["access_groups"].append(
        dict(full_context["palette_capability"]["access_groups"][0])
    )
    duplicate_full["capability"]["selected_context_sha256"] = sha256(
        canonical_console_json(full_context).encode("ascii")
    ).hexdigest()
    with pytest.raises(PalettePlanError, match="duplicate access-group"):
        PalettePlan(duplicate_full)


def test_slot_membership_must_match_each_assignment(tmp_path):
    assets = [
        {
            "asset_id": "first",
            "path": "../../assets/hero.png",
            "role": "player",
            "layer": "sprites",
            "palette_role": "PAL1",
        },
        {
            "asset_id": "second",
            "path": "../../assets/hero.png",
            "role": "player",
            "layer": "sprites",
            "palette_role": "PAL2",
        },
    ]
    plan = _plan(_write_fixture(tmp_path / "checkout", assets=assets))
    tampered = plan.to_dict()["plan"]
    pal1 = next(item for item in tampered["slots"] if item["legacy_label"] == "PAL1")
    pal2 = next(item for item in tampered["slots"] if item["legacy_label"] == "PAL2")
    pal1["assignment_ids"], pal2["assignment_ids"] = (
        pal2["assignment_ids"],
        pal1["assignment_ids"],
    )

    with pytest.raises(PalettePlanError, match="membership contradicts"):
        PalettePlan(tampered)


def test_reductions_remain_bound_to_their_slot_and_assignments(tmp_path):
    assets = [
        {
            "asset_id": "first",
            "path": "../../assets/hero.png",
            "role": "player",
            "layer": "sprites",
            "palette_role": "PAL1",
        },
        {
            "asset_id": "second",
            "path": "../../assets/hero.png",
            "role": "player",
            "layer": "sprites",
            "palette_role": "PAL2",
        },
    ]
    plan = _plan(
        _write_fixture(
            tmp_path / "checkout",
            colors=OVER_BUDGET_COLORS,
            assets=assets,
        )
    )

    swapped = plan.to_dict()["plan"]
    pal1 = next(item for item in swapped["slots"] if item["legacy_label"] == "PAL1")
    pal2 = next(item for item in swapped["slots"] if item["legacy_label"] == "PAL2")
    pal1["reduction_id"], pal2["reduction_id"] = (
        pal2["reduction_id"],
        pal1["reduction_id"],
    )
    with pytest.raises(PalettePlanError, match="targets a different slot"):
        PalettePlan(swapped)

    cross_slot = plan.to_dict()["plan"]
    first_reduction = next(
        item
        for item in cross_slot["reduction_proposals"]
        if item["legacy_palette_role"] == "PAL1"
    )
    first_reduction["color_usage"][0]["assignment_ids"] = ["asset:second"]
    with pytest.raises(PalettePlanError, match="another slot"):
        PalettePlan(cross_slot)

    missing = plan.to_dict()["plan"]
    missing_slot = next(
        item for item in missing["slots"] if item["legacy_label"] == "PAL1"
    )
    missing["reduction_proposals"] = [
        item
        for item in missing["reduction_proposals"]
        if item["legacy_palette_role"] != "PAL1"
    ]
    missing_slot["reduction_id"] = None
    missing_slot["proposed_colors"] = missing_slot["baseline_colors"]
    missing_slot["resolution_status"] = "blocked"
    with pytest.raises(PalettePlanError, match="requires a reduction"):
        PalettePlan(missing)


def test_cli_is_dry_run_by_default_and_refuses_implicit_overwrite(
    tmp_path,
    capsys,
):
    paths = _write_fixture(tmp_path / "checkout")
    output = tmp_path / "palette-plan.json"
    protected = _file_hashes(paths)
    arguments = [
        "--system-profile",
        str(paths[0]),
        "--art-direction",
        str(paths[1]),
        "--scene-manifest",
        str(paths[2]),
        "--output",
        str(output),
        "--json",
    ]

    assert plan_palettes_main(arguments) == 0
    dry = capsys.readouterr()
    assert json.loads(dry.out)["schema"] == PALETTE_PLAN_SCHEMA
    assert "DRY RUN" in dry.err
    assert not output.exists()
    assert _file_hashes(paths) == protected

    assert plan_palettes_main([*arguments, "--no-dry-run"]) == 0
    written = capsys.readouterr()
    assert PalettePlan.load(output).to_dict() == json.loads(written.out)
    assert "Wrote palette-plan.json" in written.err
    first_output = output.read_bytes()

    assert plan_palettes_main([*arguments, "--no-dry-run"]) == 2
    refused = capsys.readouterr()
    assert "already exists" in refused.err
    assert output.read_bytes() == first_output

    assert plan_palettes_main([*arguments, "--no-dry-run", "--force"]) == 0
    capsys.readouterr()
    assert output.read_bytes() == first_output
    assert _file_hashes(paths) == protected


@pytest.mark.parametrize("protected_index", range(4))
def test_cli_never_overwrites_profiles_manifest_or_source_asset(
    tmp_path,
    capsys,
    protected_index,
):
    paths = _write_fixture(tmp_path / "checkout")
    before = _file_hashes(paths)
    arguments = [
        "--system-profile",
        str(paths[0]),
        "--art-direction",
        str(paths[1]),
        "--scene-manifest",
        str(paths[2]),
        "--output",
        str(paths[protected_index]),
        "--no-dry-run",
        "--force",
    ]

    assert plan_palettes_main(arguments) == 2
    captured = capsys.readouterr()
    assert "must not replace" in captured.err
    assert _file_hashes(paths) == before


def test_cli_reports_invalid_output_parent_without_emitting_a_plan(tmp_path, capsys):
    paths = _write_fixture(tmp_path / "checkout")
    blocking_file = tmp_path / "not-a-directory"
    blocking_file.write_text("occupied", encoding="utf-8")

    result = plan_palettes_main(
        [
            "--system-profile",
            str(paths[0]),
            "--art-direction",
            str(paths[1]),
            "--scene-manifest",
            str(paths[2]),
            "--output",
            str(blocking_file / "plan.json"),
            "--no-dry-run",
            "--json",
        ]
    )

    captured = capsys.readouterr()
    assert result == 2
    assert captured.out == ""
    assert "unable to write palette plan" in captured.err


def test_cli_never_overwrites_the_console_registry(tmp_path, capsys, monkeypatch):
    paths = _write_fixture(tmp_path / "checkout")
    registry = tmp_path / "console_registry.v1.json"
    registry.write_text("protected registry\n", encoding="utf-8")
    plan_module = importlib.import_module("pipeline.palette_plan")
    monkeypatch.setattr(plan_module, "DEFAULT_REGISTRY_PATH", registry)

    result = plan_palettes_main(
        [
            "--system-profile",
            str(paths[0]),
            "--art-direction",
            str(paths[1]),
            "--scene-manifest",
            str(paths[2]),
            "--output",
            str(registry),
            "--no-dry-run",
            "--force",
        ]
    )

    captured = capsys.readouterr()
    assert result == 2
    assert "must not replace" in captured.err
    assert registry.read_text(encoding="utf-8") == "protected registry\n"


def test_writer_rechecks_exact_protected_inputs_before_replace(tmp_path):
    paths = _write_fixture(tmp_path / "checkout")
    plan = _plan(paths)
    before = paths[3].read_bytes()

    with pytest.raises(PalettePlanError, match="must not replace"):
        write_palette_plan(
            plan,
            paths[3],
            overwrite=True,
            protected_paths=(paths[3].resolve(),),
        )

    assert paths[3].read_bytes() == before


def test_contract_validation_precedes_optimizer_analysis(
    tmp_path,
    monkeypatch,
):
    paths = _write_fixture(tmp_path / "checkout")
    profiles_module = importlib.import_module("pipeline.art_profiles")
    optimizer_module = importlib.import_module("pipeline.art_optimizer")
    contract = profiles_module.load_art_optimization_contract(paths[0], paths[1])
    contract.system.palettes["usable_colors_per_palette"] = 0
    monkeypatch.setattr(
        profiles_module,
        "load_art_optimization_contract",
        lambda *_args: contract,
    )

    def fail_if_analyzed(*_args, **_kwargs):
        pytest.fail("optimizer ran before contract validation")

    monkeypatch.setattr(
        optimizer_module.ArtOptimizer,
        "analyze_scene",
        fail_if_analyzed,
    )

    with pytest.raises(PalettePlanError, match="usable_colors_per_palette"):
        _plan(paths)


def test_ambiguous_optimizer_reduction_labels_are_rejected(tmp_path):
    plan_module = importlib.import_module("pipeline.palette_plan")

    class Asset:
        def __init__(self, path, asset_id):
            self.path = str(path)
            self.asset_id = asset_id

    second_path = tmp_path / "second.png"
    assets = [
        Asset(tmp_path / "first.png", str(second_path)),
        Asset(second_path, None),
    ]

    with pytest.raises(PalettePlanError, match="labels are ambiguous"):
        plan_module._assignment_label_map(assets, ("asset:first", "scene:1"))


def test_cli_reports_malformed_yaml_without_a_traceback(tmp_path, capsys):
    pytest.importorskip("yaml")
    paths = _write_fixture(tmp_path / "checkout")
    malformed_scene = tmp_path / "scene.yaml"
    malformed_scene.write_text("scene_id: [\n", encoding="utf-8")

    result = plan_palettes_main(
        [
            "--system-profile",
            str(paths[0]),
            "--art-direction",
            str(paths[1]),
            "--scene-manifest",
            str(malformed_scene),
        ]
    )

    captured = capsys.readouterr()
    assert result == 2
    assert "Invalid YAML scene manifest" in captured.err
    assert "Traceback" not in captured.err


def test_cli_reports_missing_manifest_fields_without_a_traceback(tmp_path, capsys):
    paths = _write_fixture(tmp_path / "checkout")
    paths[2].write_text('{"assets": []}\n', encoding="utf-8")

    result = plan_palettes_main(
        [
            "--system-profile",
            str(paths[0]),
            "--art-direction",
            str(paths[1]),
            "--scene-manifest",
            str(paths[2]),
        ]
    )

    captured = capsys.readouterr()
    assert result == 2
    assert "invalid input schema" in captured.err
    assert "scene_id" in captured.err
    assert "Traceback" not in captured.err


def test_cli_reports_path_resolution_failures_without_a_traceback(
    tmp_path,
    capsys,
    monkeypatch,
):
    paths = _write_fixture(tmp_path / "checkout")

    def fail_resolution(_path):
        raise RuntimeError("symlink loop")

    monkeypatch.setattr(Path, "resolve", fail_resolution)
    result = plan_palettes_main(
        [
            "--system-profile",
            str(paths[0]),
            "--art-direction",
            str(paths[1]),
            "--scene-manifest",
            str(paths[2]),
        ]
    )

    captured = capsys.readouterr()
    assert result == 2
    assert "symlink loop" in captured.err
    assert "Traceback" not in captured.err


def test_inner_palette_cli_supports_direct_help_execution():
    result = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "tools" / "pipeline" / "plan_palettes.py"),
            "--help",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "plan-palettes" in result.stdout
    assert result.stderr == ""


def test_sega_cd_identity_and_32x_display_selection_are_explicit(tmp_path):
    sega_cd = _plan(
        _write_fixture(tmp_path / "sega-cd", target="genesis+sega_cd")
    )
    capability = sega_cd.body["capability"]
    assert capability["target_id"] == "genesis+sega_cd"
    assert capability["display_domain_id"] == "genesis.vdp"
    assert capability["mode_id"] == "h40_224"
    assert capability["palette_access_group_ids"] == ("sprite",)

    explicit_32x = _plan(
        _write_fixture(tmp_path / "sega-32x", target="genesis+sega_32x")
    )
    assert explicit_32x.body["capability"]["target_id"] == "genesis+sega_32x"
    assert explicit_32x.body["capability"]["display_domain_id"] == "genesis.vdp"

    combined = _plan(
        _write_fixture(
            tmp_path / "sega-cd-32x",
            target="genesis+sega_cd+sega_32x",
        )
    )
    assert combined.body["capability"]["target_id"] == (
        "genesis+sega_cd+sega_32x"
    )
    assert combined.body["capability"]["display_domain_id"] == "genesis.vdp"

    paths = _write_fixture(tmp_path / "ambiguous", target="genesis")
    system = SystemCapabilityProfile.load(paths[0])
    system.system_id = "genesis+sega_32x"
    system.capability_target = "genesis+sega_32x"
    system.display_domain = None
    system.save(paths[0])
    art = GameArtDirectionProfile.load(paths[1])
    art.target_system = "genesis+sega_32x"
    art.save(paths[1])
    scene = json.loads(paths[2].read_text(encoding="utf-8"))
    scene["target_system"] = "genesis+sega_32x"
    paths[2].write_text(json.dumps(scene), encoding="utf-8")
    with pytest.raises(ValueError, match="display"):
        _plan(paths)


def test_32x_framebuffer_domain_is_rejected_by_the_genesis_planner(tmp_path):
    paths = _write_fixture(tmp_path / "framebuffer", target="genesis")
    target = "genesis+sega_32x"
    system = SystemCapabilityProfile.load(paths[0])
    system.system_id = target
    system.capability_target = target
    system.display_domain = "sega_32x.framebuffer"
    system.palette_access_group = None
    system.save(paths[0])
    art = GameArtDirectionProfile.load(paths[1])
    art.target_system = target
    art.save(paths[1])
    scene = json.loads(paths[2].read_text(encoding="utf-8"))
    scene["target_system"] = target
    paths[2].write_text(json.dumps(scene), encoding="utf-8")

    with pytest.raises(PalettePlanError, match="Genesis VDP"):
        _plan(paths)


def test_path_identity_uses_host_normcase_in_both_planner_layers(
    tmp_path,
    monkeypatch,
):
    plan_module = importlib.import_module("pipeline.palette_plan")
    optimizer_module = importlib.import_module("pipeline.art_optimizer")
    monkeypatch.setattr(plan_module.os.path, "normcase", lambda value: value)

    upper = tmp_path / "CaseDistinct.png"
    lower = tmp_path / "casedistinct.png"
    assert plan_module._path_key(upper) != plan_module._path_key(lower)
    assert optimizer_module._path_key(upper) != optimizer_module._path_key(lower)


def test_scene_target_mismatch_cannot_produce_an_approvable_plan(tmp_path):
    paths = _write_fixture(tmp_path / "checkout", target="genesis")
    scene = json.loads(paths[2].read_text(encoding="utf-8"))
    scene["target_system"] = "snes"
    paths[2].write_text(json.dumps(scene), encoding="utf-8")

    with pytest.raises(PalettePlanError, match="scene target does not match"):
        _plan(paths)


def test_pipeline_import_spellings_share_palette_plan_type_identity():
    short = importlib.import_module("pipeline.palette_plan")
    qualified = importlib.import_module("tools.pipeline.palette_plan")
    assert short is qualified
    assert short.PalettePlan is qualified.PalettePlan


def test_checked_in_sample_has_pinned_digest_and_no_absolute_paths():
    plan = plan_palette_scene(
        REPO_ROOT / "profiles" / "systems" / "genesis.json",
        REPO_ROOT / "profiles" / "games" / "example_genesis_style.json",
        REPO_ROOT / "profiles" / "scenes" / "example_genesis_scene.json",
    )
    # Digest shifted twice as the shared colour-grid primitive rolled out:
    # first when the Genesis floor-division bug was fixed (genesis_palettes.py),
    # then again when the SNES/GBC/GBA/cross_platform/palette_manager/
    # genesis_export follow-up migrated the remaining hand-rolled channel
    # conversions onto the same round-based grid. Both changes legitimately
    # shift which snapped colours -- and therefore which plan bytes --
    # this checked-in scene produces.
    assert plan.digest == "b66bdc5cb4dfd1fee00c5019b5b261feb7bc5fa653f90e678dc0cc5a09e533c4"
    assert str(REPO_ROOT) not in plan.to_json()
