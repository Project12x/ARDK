"""Deterministic scene-level palette reduction proposal coverage."""

from hashlib import sha256
import json
from pathlib import Path
import sys

from PIL import Image


sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from pipeline.art_optimizer import (  # noqa: E402
    ArtOptimizer,
    ArtSceneManifest,
    SceneAsset,
    main,
)
from pipeline.art_profiles import (  # noqa: E402
    ArtOptimizationContract,
    GameArtDirectionProfile,
    SystemCapabilityProfile,
)
from pipeline.palette_converter import color_distance_lab  # noqa: E402


BLACK = (0, 0, 0)
RED_1 = (36, 0, 0)
RED_2 = (73, 0, 0)
RED_3 = (109, 0, 0)
RED_4 = (146, 0, 0)
BLUE_1 = (0, 0, 36)
GREEN = (0, 255, 0)


def _contract(
    usable_colors: int,
    *,
    protected_colors=None,
    protected_ramps=None,
) -> ArtOptimizationContract:
    system = SystemCapabilityProfile(
        system_id="genesis",
        display_name="Test Genesis",
        palettes={
            "count": 2,
            "colors_per_palette": usable_colors + 1,
            "usable_colors_per_palette": usable_colors,
            "conventional_transparency_rgb": [255, 0, 255],
            "transparent_index": 0,
        },
        tiles={
            "tile_width": 8,
            "tile_height": 8,
            "bytes_per_tile": 32,
            "max_unique_tiles": 2048,
        },
        sprites={
            "max_sprite_width": 32,
            "max_sprite_height": 32,
            "sprites_per_scanline": 20,
        },
        optimization_defaults={
            "preferred_palette_roles": {"PAL0": "background", "PAL1": "sprites"},
            "scoring_weights": {"palette_fit": 1.0, "palette_reuse": 1.0},
        },
    )
    art = GameArtDirectionProfile(
        game_id="palette_test",
        display_name="Palette Test",
        target_system="genesis",
        asset_roles={"player": {"desired_palette": "PAL1"}},
        protected_colors=list(protected_colors or []),
        protected_ramps=list(protected_ramps or []),
        scoring_weights={"palette_fit": 1.0, "palette_reuse": 1.0},
    )
    return ArtOptimizationContract.from_profiles(system, art)


def _write_image(path: Path, color_counts) -> Path:
    pixels = [
        (*rgb, 255)
        for rgb, count in color_counts
        for _ in range(count)
    ]
    assert len(pixels) == 64
    image = Image.new("RGBA", (8, 8))
    image.putdata(pixels)
    image.save(path)
    return path


def _scene(*assets: SceneAsset) -> ArtSceneManifest:
    return ArtSceneManifest(
        scene_id="palette_scene",
        display_name="Palette Scene",
        target_system="genesis",
        assets=list(assets),
    )


def _asset(
    path: Path,
    asset_id: str,
    *,
    max_simultaneous: int = 1,
    role: str = "player",
) -> SceneAsset:
    return SceneAsset(
        path=str(path),
        role=role,
        asset_id=asset_id,
        palette_role="PAL1",
        max_simultaneous=max_simultaneous,
    )


def _proposal(report):
    assert len(report.palette_reduction_proposals) == 1
    return report.palette_reduction_proposals[0]


def _protected_black():
    return {
        "name": "outline_black",
        "rgb": list(BLACK),
        "role": "silhouette_anchor",
    }


def _digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _reference_merge_sequence(color_counts, usable_colors):
    """Small full-rescoring oracle for incremental-queue equivalence tests."""
    weights = {rgb: count for rgb, count in color_counts}
    total_weight = sum(weights.values())
    clusters = {rgb: {rgb} for rgb in weights}
    sequence = []

    while len(clusters) > usable_colors:
        candidates = []
        for source_rgb in sorted(clusters):
            source_members = clusters[source_rgb]
            current_error = sum(
                color_distance_lab(color, source_rgb) * weights[color]
                for color in sorted(source_members)
            )
            for target_rgb in sorted(clusters):
                if source_rgb == target_rgb:
                    continue
                merged_error = sum(
                    color_distance_lab(color, target_rgb) * weights[color]
                    for color in sorted(source_members)
                )
                error_delta = merged_error - current_error
                target_weight = sum(
                    weights[color]
                    for color in clusters[target_rgb]
                )
                reuse_credit = target_weight / total_weight
                score = error_delta / total_weight / (1.0 + reuse_credit)
                candidates.append(
                    (
                        (
                            score,
                            error_delta,
                            source_rgb,
                            target_rgb,
                            ("hero",),
                        ),
                        source_rgb,
                        target_rgb,
                    )
                )

        _, source_rgb, target_rgb = min(candidates)
        sequence.append((source_rgb, target_rgb))
        clusters[target_rgb].update(clusters[source_rgb])
        del clusters[source_rgb]

    return sequence


def test_over_budget_slot_gets_an_exact_non_mutating_merge(tmp_path):
    image_path = _write_image(
        tmp_path / "hero.png",
        [(BLACK, 30), (RED_1, 1), (RED_3, 16), ((255, 0, 0), 17)],
    )
    before = _digest(image_path)
    optimizer = ArtOptimizer(
        _contract(3, protected_colors=[_protected_black()])
    )

    report = optimizer.analyze_scene(_scene(_asset(image_path, "hero")))
    proposal = _proposal(report)
    repeated = optimizer.analyze_scene(_scene(_asset(image_path, "hero")))
    payload = json.loads(report.to_json())

    assert _digest(image_path) == before
    assert report.to_json() == repeated.to_json()
    assert payload == report.to_dict()
    assert proposal.status == "proposed"
    assert proposal.original_unique_colors == 4
    assert proposal.proposed_unique_colors == 3
    assert proposal.required_merges == 1
    assert proposal.remaining_excess == 0
    assert len(proposal.merges) == 1
    assert proposal.merges[0].source_rgb == list(RED_1)
    assert proposal.merges[0].target_rgb == list(BLACK)
    assert proposal.merges[0].weighted_pixels == 1
    assert list(BLACK) in proposal.union_colors_after
    assert next(
        item for item in proposal.protected_colors if item.name == "outline_black"
    ).status == "present"
    assert payload["palette_reduction_proposals"][0]["merges"][0][
        "source_rgb"
    ] == list(RED_1)
    assert payload["palette_reduction_proposals"][0]["color_usage"][0] == {
        "rgb": list(BLACK),
        "pixels": 30,
        "weighted_pixels": 30,
        "assets": ["hero"],
    }
    assert payload["palette_reduction_proposals"][0]["protected_colors"][0][
        "status"
    ] == "present"
    assert "#240000 -> #000000" in report.format_human()


def test_protected_color_resolves_through_genesis_snapping(tmp_path):
    source_cyan = (0, 204, 238)
    snapped_cyan = (0, 219, 255)
    image_path = _write_image(
        tmp_path / "cyan.png",
        [(BLACK, 30), (RED_1, 16), (RED_3, 17), (source_cyan, 1)],
    )
    proposal = _proposal(
        ArtOptimizer(
            _contract(
                3,
                protected_colors=[
                    {
                        "name": "energy_cyan",
                        "rgb": list(source_cyan),
                        "role": "nontransparent_energy",
                    }
                ],
            )
        ).analyze_scene(_scene(_asset(image_path, "hero")))
    )
    assessment = proposal.protected_colors[0]

    assert assessment.status == "present"
    assert assessment.requested_rgb == list(source_cyan)
    assert assessment.snapped_rgb == list(snapped_cyan)
    assert list(snapped_cyan) in proposal.union_colors_after
    assert all(merge.source_rgb != list(snapped_cyan) for merge in proposal.merges)


def test_resolved_ramp_floor_is_hard_and_can_block_completion(tmp_path):
    image_path = _write_image(
        tmp_path / "ramp.png",
        [(RED_1, 10), (RED_2, 10), (RED_3, 10), (RED_4, 10), (GREEN, 24)],
    )
    ramp = {
        "name": "warning_red",
        "role": "threat_readability",
        "asset_roles": ["player"],
        "colors": [list(RED_1), list(RED_2), list(RED_3), list(RED_4)],
        "minimum_steps": 3,
    }

    proposal = _proposal(
        ArtOptimizer(_contract(3, protected_ramps=[ramp])).analyze_scene(
            _scene(_asset(image_path, "hero"))
        )
    )
    assessment = proposal.protected_ramps[0]
    removed_ramp_sources = {
        tuple(merge.source_rgb)
        for merge in proposal.merges
        if tuple(merge.source_rgb) in {RED_1, RED_2, RED_3, RED_4}
    }
    assert proposal.status == "proposed"
    assert proposal.proposed_unique_colors == 3
    assert assessment.status == "preserved"
    assert assessment.remaining_steps == 3
    assert len(removed_ramp_sources) <= 1
    assert list(RED_1) in proposal.union_colors_after
    assert list(RED_4) in proposal.union_colors_after

    blocked_ramp = dict(ramp, minimum_steps=4)
    blocked_report = ArtOptimizer(
        _contract(3, protected_ramps=[blocked_ramp])
    ).analyze_scene(_scene(_asset(image_path, "hero")))
    blocked = _proposal(blocked_report)
    assert blocked.status == "blocked"
    assert blocked.proposed_unique_colors == 4
    assert blocked.remaining_excess == 1
    assert blocked.protected_ramps[0].remaining_steps == 4
    assert any(
        issue.code == "PALETTE_REDUCTION_CONSTRAINT_BLOCKED"
        for issue in blocked_report.issues
    )


def test_scene_multiplicity_weights_damage_without_duplicating_union_entries(tmp_path):
    red_path = _write_image(tmp_path / "red.png", [(BLACK, 63), (RED_1, 1)])
    blue_path = _write_image(tmp_path / "blue.png", [(BLACK, 63), (BLUE_1, 1)])
    optimizer = ArtOptimizer(
        _contract(2, protected_colors=[_protected_black()])
    )

    proposal = _proposal(
        optimizer.analyze_scene(
            _scene(
                _asset(red_path, "red", max_simultaneous=1),
                _asset(blue_path, "blue", max_simultaneous=8),
            )
        )
    )
    usage = {tuple(item.rgb): item for item in proposal.color_usage}
    assert proposal.original_unique_colors == 3
    assert usage[BLACK].weighted_pixels == 63 * 9
    assert usage[RED_1].weighted_pixels == 1
    assert usage[BLUE_1].weighted_pixels == 8
    assert proposal.merges[0].source_rgb == list(RED_1)

    swapped = _proposal(
        optimizer.analyze_scene(
            _scene(
                _asset(red_path, "red", max_simultaneous=8),
                _asset(blue_path, "blue", max_simultaneous=1),
            )
        )
    )
    assert swapped.merges[0].source_rgb == list(BLUE_1)


def test_shared_scene_colors_are_one_union_node_with_combined_usage(tmp_path):
    first_path = _write_image(
        tmp_path / "first.png",
        [(BLACK, 32), (RED_1, 32)],
    )
    second_path = _write_image(
        tmp_path / "second.png",
        [(RED_1, 32), (BLUE_1, 32)],
    )
    proposal = _proposal(
        ArtOptimizer(_contract(2)).analyze_scene(
            _scene(_asset(first_path, "a"), _asset(second_path, "b"))
        )
    )
    usage = {tuple(item.rgb): item for item in proposal.color_usage}

    assert proposal.original_unique_colors == 3
    assert proposal.proposed_unique_colors == 2
    assert usage[RED_1].pixels == 64
    assert usage[RED_1].assets == ["a", "b"]
    assert list(RED_1) in proposal.union_colors_after
    assert len(proposal.merges) == 1


def test_accumulated_target_cluster_reuse_changes_the_second_merge(tmp_path):
    # Uses a red shade further out than RED_3 so RED_2's naive nearest
    # neighbor is unambiguously RED_1 (not this shade) once the corrected,
    # rounded Genesis grid is used -- RED_3 itself (109) sits close enough
    # to RED_2 (73) in CIELab space that the accumulated-reuse-credit
    # margin this test is about would be too thin to demonstrate reliably.
    red_far = (146, 0, 0)
    image_path = _write_image(
        tmp_path / "cluster.png",
        [(BLACK, 16), (RED_1, 16), (RED_2, 16), (red_far, 16)],
    )
    proposal = _proposal(
        ArtOptimizer(_contract(2)).analyze_scene(
            _scene(_asset(image_path, "hero"))
        )
    )

    assert [
        (merge.source_rgb, merge.target_rgb)
        for merge in proposal.merges
    ] == [
        (list(BLACK), list(RED_1)),
        (list(RED_2), list(RED_1)),
    ]
    assert proposal.merges[0].target_cluster_weighted_pixels == 16
    assert proposal.merges[1].target_cluster_weighted_pixels == 32


def test_high_color_scene_reduces_full_genesis_union(tmp_path):
    levels = (0, 36, 73, 109)
    colors = [
        (red, green, blue)
        for red in levels
        for green in levels
        for blue in levels
    ]
    image_path = _write_image(
        tmp_path / "high-color.png",
        [(color, 1) for color in colors],
    )
    proposal = _proposal(
        ArtOptimizer(_contract(15)).analyze_scene(
            _scene(_asset(image_path, "hero"))
        )
    )

    assert proposal.original_unique_colors == 64
    assert proposal.proposed_unique_colors == 15
    assert len(proposal.merges) == 49
    assert proposal.status == "proposed"


def test_incremental_queue_matches_full_rescoring_oracle(tmp_path):
    color_counts = [
        (BLACK, 20),
        (RED_1, 10),
        (RED_2, 8),
        (RED_3, 6),
        (BLUE_1, 5),
        ((0, 36, 0), 4),
        ((0, 0, 73), 3),
        ((36, 36, 36), 8),
    ]
    image_path = _write_image(tmp_path / "queue-oracle.png", color_counts)
    proposal = _proposal(
        ArtOptimizer(_contract(3)).analyze_scene(
            _scene(_asset(image_path, "hero"))
        )
    )
    actual = [
        (tuple(merge.source_rgb), tuple(merge.target_rgb))
        for merge in proposal.merges
    ]

    assert actual == _reference_merge_sequence(color_counts, 3)


def test_duplicate_path_scene_instances_keep_position_role_slot_and_weight(tmp_path):
    image_path = _write_image(
        tmp_path / "shared.png",
        [(BLACK, 32), (RED_1, 16), (BLUE_1, 16)],
    )
    scene = _scene(
        SceneAsset(
            path=str(image_path),
            role="world_background",
            asset_id="background",
            palette_role="PAL0",
            max_simultaneous=1,
        ),
        SceneAsset(
            path=str(image_path),
            role="player",
            asset_id="hero",
            palette_role="PAL1",
            max_simultaneous=3,
        ),
    )

    report = ArtOptimizer(_contract(2)).analyze_scene(scene)
    plans = {slot.palette_role: slot for slot in report.palette_plan}
    proposals = {
        proposal.palette_role: proposal
        for proposal in report.palette_reduction_proposals
    }

    assert [analysis.role for analysis in report.assets] == [
        "world_background",
        "player",
    ]
    assert [item.asset_id for item in plans["PAL0"].assigned_assets] == ["background"]
    assert [item.asset_id for item in plans["PAL1"].assigned_assets] == ["hero"]
    pal0_usage = {tuple(item.rgb): item for item in proposals["PAL0"].color_usage}
    pal1_usage = {tuple(item.rgb): item for item in proposals["PAL1"].color_usage}
    assert pal0_usage[BLACK].weighted_pixels == 32
    assert pal0_usage[BLACK].assets == ["background"]
    assert pal1_usage[BLACK].weighted_pixels == 96
    assert pal1_usage[BLACK].assets == ["hero"]


def test_semantic_only_ramp_is_reported_unresolved_not_guessed(tmp_path):
    image_path = _write_image(
        tmp_path / "semantic.png",
        [(BLACK, 30), (RED_1, 1), (RED_3, 16), ((255, 0, 0), 17)],
    )
    proposal = _proposal(
        ArtOptimizer(
            _contract(
                3,
                protected_ramps=[
                    {
                        "name": "skin_by_name_only",
                        "role": "readability",
                        "minimum_steps": 3,
                    }
                ],
            )
        ).analyze_scene(_scene(_asset(image_path, "hero")))
    )

    assert proposal.protected_ramps[0].status == "unresolved"
    assert proposal.warnings
    assert proposal.status == "proposed"


def test_ramp_reports_colors_that_collapse_after_target_snapping(tmp_path):
    image_path = _write_image(
        tmp_path / "collapsed-ramp.png",
        [(BLACK, 16), (RED_1, 16), (BLUE_1, 16), (GREEN, 16)],
    )
    proposal = _proposal(
        ArtOptimizer(
            _contract(
                3,
                protected_ramps=[
                    {
                        "name": "near_black",
                        "role": "readability",
                        "asset_roles": ["player"],
                        "minimum_steps": 3,
                        "colors": [[1, 0, 0], [2, 0, 0], [3, 0, 0]],
                    }
                ],
            )
        ).analyze_scene(_scene(_asset(image_path, "hero")))
    )
    assessment = proposal.protected_ramps[0]

    assert assessment.status == "below_minimum"
    assert assessment.snapped_colors == [list(BLACK)]
    assert any("collapse to 1 distinct target color" in note for note in assessment.notes)


def test_fit_slots_have_no_proposal_and_json_is_byte_stable(tmp_path):
    image_path = _write_image(
        tmp_path / "fits.png",
        [(BLACK, 32), (RED_1, 16), (BLUE_1, 16)],
    )
    optimizer = ArtOptimizer(_contract(3))
    scene = _scene(_asset(image_path, "hero"))

    first = optimizer.analyze_scene(scene)
    second = optimizer.analyze_scene(scene)

    assert first.palette_reduction_proposals == []
    assert first.to_json() == second.to_json()
    assert json.loads(first.to_json()) == first.to_dict()
    assert "Palette reduction proposals" not in first.format_human()


def test_equal_cost_tie_uses_rgb_order_not_pixel_enumeration(tmp_path):
    image_path = _write_image(
        tmp_path / "ordered.png",
        [(BLACK, 32), (RED_1, 32)],
    )
    optimizer = ArtOptimizer(_contract(1))
    scene = _scene(_asset(image_path, "hero"))
    first = _proposal(optimizer.analyze_scene(scene))

    _write_image(
        image_path,
        [(RED_1, 32), (BLACK, 32)],
    )
    second = _proposal(optimizer.analyze_scene(scene))

    assert first.merges[0].source_rgb == list(BLACK)
    assert first.merges[0].target_rgb == list(RED_1)
    assert [merge.to_dict() for merge in first.merges] == [
        merge.to_dict() for merge in second.merges
    ]
    assert first.union_colors_after == second.union_colors_after


def test_cli_remains_dry_run_and_only_explicit_output_writes(tmp_path, capsys):
    image_path = _write_image(
        tmp_path / "cli.png",
        [(BLACK, 30), (RED_1, 1), (RED_3, 16), ((255, 0, 0), 17)],
    )
    contract = _contract(3, protected_colors=[_protected_black()])
    system_path = tmp_path / "system.json"
    art_path = tmp_path / "art.json"
    scene_path = tmp_path / "scene.json"
    report_path = tmp_path / "report.json"
    contract.system.save(system_path)
    contract.art_direction.save(art_path)
    scene_path.write_text(
        json.dumps(
            {
                "scene_id": "cli_scene",
                "display_name": "CLI Scene",
                "target_system": "genesis",
                "assets": [
                    {
                        "path": str(image_path),
                        "asset_id": "hero",
                        "role": "player",
                        "palette_role": "PAL1",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    protected_inputs = [image_path, system_path, art_path, scene_path]
    before = {path: _digest(path) for path in protected_inputs}

    assert main(
        [
            "--scene-manifest",
            str(scene_path),
            "--system-profile",
            str(system_path),
            "--art-direction",
            str(art_path),
        ]
    ) == 0
    human = capsys.readouterr().out
    assert "Palette reduction proposals (dry-run):" in human
    assert not report_path.exists()

    assert main(
        [
            "--scene-manifest",
            str(scene_path),
            "--system-profile",
            str(system_path),
            "--art-direction",
            str(art_path),
            "--json",
            "--output",
            str(report_path),
        ]
    ) == 0
    stdout_json = capsys.readouterr().out
    assert json.loads(stdout_json)["palette_reduction_proposals"][0]["status"] == "proposed"
    assert json.loads(report_path.read_text(encoding="utf-8")) == json.loads(stdout_json)
    assert {path: _digest(path) for path in protected_inputs} == before


def test_profile_validation_rejects_malformed_explicit_ramps():
    profile = GameArtDirectionProfile(
        game_id="bad_ramp",
        display_name="Bad Ramp",
        target_system="genesis",
        protected_ramps=[
            {
                "name": "broken",
                "minimum_steps": 0,
                "asset_roles": ["player", ""],
                "colors": [[0, 0], [999, 0, 0]],
            }
        ],
        scoring_weights={"nan": float("nan"), "flag": True},
    )

    warnings = profile.validate()
    assert "protected_ramps[0].minimum_steps should be a positive integer" in warnings
    assert "protected_ramps[0].colors entries should be RGB integer triplets" in warnings
    assert "protected_ramps[0].asset_roles should be a list of names" in warnings
    assert "scoring_weights.nan should be a finite non-negative number" in warnings
    assert "scoring_weights.flag should be a finite non-negative number" in warnings


def test_programmatic_scene_multiplicity_is_clamped():
    assert SceneAsset(path="asset.png", max_simultaneous=0).max_simultaneous == 1
    assert SceneAsset(path="asset.png", max_simultaneous=-5).max_simultaneous == 1


def test_system_profile_validates_reducer_budget_and_default_weights():
    system = SystemCapabilityProfile(
        system_id="genesis",
        display_name="Broken Genesis",
        palettes={
            "count": 2,
            "colors_per_palette": 16,
            "usable_colors_per_palette": 0,
        },
        optimization_defaults={
            "scoring_weights": {"nan": float("nan"), "flag": True}
        },
    )

    warnings = system.validate()
    assert (
        "palettes.usable_colors_per_palette should be a positive integer"
        in warnings
    )
    assert (
        "optimization_defaults.scoring_weights.nan should be a finite "
        "non-negative number"
        in warnings
    )
    assert (
        "optimization_defaults.scoring_weights.flag should be a finite "
        "non-negative number"
        in warnings
    )

    system.palettes["usable_colors_per_palette"] = 17
    assert (
        "palettes.usable_colors_per_palette should not exceed "
        "palettes.colors_per_palette"
        in system.validate()
    )
