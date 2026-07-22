"""PalettePreviewProof exact-byte, portability, and safety coverage."""

from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import importlib
import json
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
from pipeline.palette_plan import (  # noqa: E402
    PalettePlan,
    PalettePlanApproval,
    plan_palette_scene,
)
from pipeline.palettes.genesis_palettes import rgb_to_genesis_vdp  # noqa: E402
from pipeline.palette_preview import (  # noqa: E402
    PalettePreviewBundle,
    PalettePreviewLimits,
    PalettePreviewProof,
    build_palette_preview_bundle,
    load_palette_preview_bundle,
    load_palette_preview_proof,
    preview_palette_scene,
    require_approved_palette_preview,
    require_approved_palette_preview_scene,
    require_palette_preview_proof,
    write_palette_preview_bundle,
)
from pipeline.preview_palettes import main as preview_palettes_main  # noqa: E402
import pipeline.palette_preview as palette_preview_module  # noqa: E402


LEVELS = (0, 36, 72, 109, 145, 182, 218, 255)
TRANSPARENT = (255, 0, 255, 255)
BLACK = (0, 0, 0, 255)
RED = (255, 0, 0, 255)
GREEN = (0, 255, 0, 255)
BLUE = (0, 0, 255, 255)


def _write_png(
    path: Path,
    width: int,
    height: int,
    pixels: list[tuple[int, int, int, int]],
) -> None:
    image = Image.new("RGBA", (width, height))
    image.putdata(pixels)
    image.save(path)


def _write_fixture(
    root: Path,
    *,
    target: str = "genesis",
    images: dict[str, tuple[int, int, list[tuple[int, int, int, int]]]],
    assets: list[dict] | None = None,
    protected_colors: list[dict] | None = None,
) -> tuple[Path, Path, Path, dict[str, Path]]:
    systems = root / "profiles" / "systems"
    games = root / "profiles" / "games"
    scenes = root / "profiles" / "scenes"
    asset_dir = root / "assets"
    for directory in (systems, games, scenes, asset_dir):
        directory.mkdir(parents=True, exist_ok=True)
    (root / ".ardk.yaml").write_text("version: 1\n", encoding="utf-8")

    image_paths: dict[str, Path] = {}
    for name, (width, height, pixels) in images.items():
        path = asset_dir / name
        _write_png(path, width, height, pixels)
        image_paths[name] = path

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
        game_id="preview_test",
        display_name="Palette Preview Test",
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
        }
    ]
    scene_path = scenes / "scene.json"
    scene_path.write_text(
        json.dumps(
            {
                "scene_id": "preview_scene",
                "display_name": "Preview Scene",
                "target_system": target,
                "scene_type": "test",
                "assets": scene_assets,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return system_path, art_path, scene_path, image_paths


def _plan_and_sources(paths) -> tuple[PalettePlan, dict[str, bytes]]:
    plan = plan_palette_scene(paths[0], paths[1], paths[2])
    image_paths = paths[3]
    source_images = {
        "system-profile": paths[0].read_bytes(),
        **{
            source["source_id"]: image_paths[Path(source["locator"]).name].read_bytes()
            for source in plan.body["inputs"]["asset_sources"]
        },
    }
    return plan, source_images


def _proof_body(bundle) -> dict:
    return bundle.proof.to_dict()["proof"]


def _unpack_tiles(
    payload: bytes,
    *,
    tile_columns: int,
    tile_rows: int,
) -> list[int]:
    result = [0] * (tile_columns * 8 * tile_rows * 8)
    image_width = tile_columns * 8
    offset = 0
    for tile_y in range(tile_rows):
        for tile_x in range(tile_columns):
            tile = payload[offset:offset + 32]
            assert len(tile) == 32
            offset += 32
            for y in range(8):
                for x_pair in range(4):
                    packed = tile[y * 4 + x_pair]
                    x = x_pair * 2
                    destination = (tile_y * 8 + y) * image_width + tile_x * 8 + x
                    result[destination] = packed >> 4
                    result[destination + 1] = packed & 0x0F
    assert offset == len(payload)
    return result


def _hardware_color_record(rgb: tuple[int, int, int]) -> dict:
    return {
        "rgb": list(rgb),
        "native": {
            "format_id": "genesis_cram_word",
            "value": rgb_to_genesis_vdp(*rgb),
        },
    }


def test_exact_cram_packed_indices_and_preview_preserve_visible_black(tmp_path):
    row = [
        TRANSPARENT,              # conventional opaque magenta
        (0, 0, 0, 127),          # alpha threshold: transparent
        (0, 0, 0, 128),          # alpha threshold: visible black
        RED,
        GREEN,
        BLUE,
        (123, 45, 67, 0),        # transparent regardless of RGB
        BLACK,
    ]
    paths = _write_fixture(
        tmp_path / "checkout",
        images={"hero.png": (8, 8, row * 8)},
    )
    plan, sources = _plan_and_sources(paths)
    bundle = build_palette_preview_bundle(plan, sources)
    body = _proof_body(bundle)
    assignment = body["assignments"][0]

    # Native-word ordering yields black, red, green, blue at indices 1-4.
    expected_words = [0, 0, 0x000E, 0x00E0, 0x0E00, *([0] * 11)]
    expected_cram = (
        bytes(32)
        + b"".join(word.to_bytes(2, "big") for word in expected_words)
        + bytes(64)
    )
    assert len(expected_cram) == 128
    assert bundle.cram_data == expected_cram

    expected_row = bytes((0x00, 0x12, 0x34, 0x01))
    assert bundle.indices_data == expected_row * 8
    assert assignment["indices_offset"] == 0
    assert assignment["indices_bytes"] == 32
    assert assignment["padded_width"] == assignment["padded_height"] == 8
    assert assignment["cropped_indices_sha256"] == sha256(
        bytes((0, 0, 1, 2, 3, 4, 0, 1)) * 8
    ).hexdigest()
    assert assignment["index_histogram"] == [
        {"index": index, "pixels": count}
        for index, count in enumerate((24, 16, 8, 8, 8, *([0] * 11)))
    ]

    with Image.open(BytesIO(bundle.preview_png)) as preview:
        preview.load()
        assert preview.mode == "RGBA"
        assert preview.size == (8, 8)
        assert preview.getpixel((0, 0)) == (0, 0, 0, 0)
        assert preview.getpixel((1, 0)) == (0, 0, 0, 0)
        # CRAM word zero is visible because the packed index is one, not zero.
        assert preview.getpixel((2, 0)) == BLACK
        assert preview.getpixel((3, 0)) == RED
        assert preview.getpixel((4, 0)) == GREEN
        assert preview.getpixel((5, 0)) == BLUE
        assert preview.getpixel((6, 0)) == (0, 0, 0, 0)
        assert preview.getpixel((7, 0)) == BLACK

    require_palette_preview_proof(plan, bundle, sources)


def test_transparency_is_derived_from_fingerprinted_system_profile(tmp_path):
    convention = (254, 0, 255, 255)
    ordinary_magenta = (255, 0, 255, 255)
    paths = _write_fixture(
        tmp_path / "checkout",
        images={"hero.png": (8, 8, [convention, ordinary_magenta] * 32)},
    )
    system = json.loads(paths[0].read_text(encoding="utf-8"))
    system["palettes"]["conventional_transparency_rgb"] = [254, 0, 255]
    paths[0].write_text(
        json.dumps(system, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    plan, sources = _plan_and_sources(paths)
    bundle = build_palette_preview_bundle(plan, sources)

    assert bundle.indices_data == bytes((0x01,)) * 32
    with Image.open(BytesIO(bundle.preview_png)) as preview:
        preview.load()
        assert preview.getpixel((0, 0)) == (0, 0, 0, 0)
        assert preview.getpixel((1, 0)) == ordinary_magenta


def test_row_major_tiles_pad_right_and_bottom_with_index_zero(tmp_path):
    pixels = [RED] * (9 * 9)
    paths = _write_fixture(
        tmp_path / "checkout",
        images={"hero.png": (9, 9, pixels)},
    )
    plan, sources = _plan_and_sources(paths)
    bundle = build_palette_preview_bundle(plan, sources)
    assignment = _proof_body(bundle)["assignments"][0]

    assert assignment["tile_columns"] == assignment["tile_rows"] == 2
    assert assignment["padded_width"] == assignment["padded_height"] == 16
    assert assignment["indices_bytes"] == 4 * 32

    expected = bytearray()
    expected.extend(bytes((0x11,)) * 32)
    expected.extend(bytes((0x10, 0, 0, 0)) * 8)
    expected.extend(bytes((0x11,)) * 4 + bytes(28))
    expected.extend(bytes((0x10, 0, 0, 0)) + bytes(28))
    assert bundle.indices_data == bytes(expected)

    unpacked = _unpack_tiles(
        bundle.indices_data,
        tile_columns=2,
        tile_rows=2,
    )
    assert all(unpacked[y * 16 + x] == 1 for y in range(9) for x in range(9))
    assert all(
        unpacked[y * 16 + x] == 0
        for y in range(16)
        for x in range(16)
        if x >= 9 or y >= 9
    )


def test_bundle_rejects_nonzero_tile_padding_and_boolean_integer_alias(tmp_path):
    paths = _write_fixture(
        tmp_path / "checkout",
        images={"hero.png": (9, 9, [RED] * 81)},
    )
    plan, sources = _plan_and_sources(paths)
    original = build_palette_preview_bundle(plan, sources)
    body = _proof_body(original)
    padded = bytearray(original.indices_data)
    padded[32] |= 0x01  # low nibble is outside the source-sized right edge
    body["artifacts"]["indices"]["sha256"] = sha256(padded).hexdigest()
    with pytest.raises(ValueError, match="noncanonical|padding"):
        PalettePreviewBundle(
            PalettePreviewProof(body),
            original.cram_data,
            bytes(padded),
            original.preview_png,
        )

    boolean_alias = _proof_body(original)
    boolean_alias["target"]["transparent_index"] = False
    with pytest.raises(ValueError, match="integer|target"):
        PalettePreviewProof(boolean_alias)


def test_reduction_merges_replay_transitively_before_indexing(tmp_path):
    colors = [
        (red, green, 0)
        for red in LEVELS[:5]
        for green in LEVELS[:4]
    ][:17]
    rgba = [(*colors[index % len(colors)], 255) for index in range(64)]
    paths = _write_fixture(
        tmp_path / "checkout",
        images={"hero.png": (8, 8, rgba)},
    )
    original, sources = _plan_and_sources(paths)
    body = original.to_dict()["plan"]
    proposal = body["reduction_proposals"][0]
    slot = next(item for item in body["slots"] if item["reduction_id"])
    before = [tuple(color) for color in proposal["union_colors_before"]]
    first, second, final = before[:3]
    after = [color for color in before if color not in {first, second}]

    for step, (source, target) in enumerate(
        ((first, second), (second, final)),
        start=1,
    ):
        merge = proposal["merges"][step - 1]
        merge["step"] = step
        merge["source_rgb"] = list(source)
        merge["target_rgb"] = list(target)
        merge["source_cluster_colors"] = [
            list(first),
            *([list(second)] if step == 2 else []),
        ]
    proposal["union_colors_after"] = [list(color) for color in after]
    proposal["proposed_unique_colors"] = len(after)
    proposal["required_merges"] = 2
    proposal["remaining_excess"] = 0
    proposal["status"] = "proposed"
    slot["proposed_colors"] = [_hardware_color_record(color) for color in after]
    slot["resolution_status"] = "proposed"
    plan = PalettePlan(body)

    bundle = build_palette_preview_bundle(plan, sources)
    assignment = _proof_body(bundle)["assignments"][0]
    decoded = _unpack_tiles(
        bundle.indices_data,
        tile_columns=assignment["tile_columns"],
        tile_rows=assignment["tile_rows"],
    )
    palette_record = next(
        record
        for record in _proof_body(bundle)["palette_indices"]
        if record["slot_id"] == assignment["slot_id"]
    )
    palette = {
        tuple(entry["rgb"]): int(entry["index"])
        for entry in palette_record["entries"]
        if entry["state"] == "proposed-color"
    }
    assert decoded[0] == decoded[1] == decoded[2] == palette[final]
    assert first not in palette
    assert second not in palette


def test_duplicate_source_assignments_have_separate_scene_order_payloads(tmp_path):
    pixels = [RED] * 64
    assets = [
        {
            "asset_id": "first",
            "path": "../../assets/shared.png",
            "role": "player",
            "layer": "sprites",
            "palette_role": "PAL1",
            "max_simultaneous": 3,
        },
        {
            "asset_id": "second",
            "path": "../../assets/shared.png",
            "role": "enemy",
            "layer": "sprites",
            "palette_role": "PAL2",
        },
    ]
    paths = _write_fixture(
        tmp_path / "checkout",
        images={"shared.png": (8, 8, pixels)},
        assets=assets,
    )
    plan, sources = _plan_and_sources(paths)
    bundle = build_palette_preview_bundle(plan, sources)
    body = _proof_body(bundle)

    assert len(plan.body["inputs"]["asset_sources"]) == 1
    assert len(sources) == 2
    assert [item["scene_index"] for item in body["assignments"]] == [0, 1]
    assert [item["indices_offset"] for item in body["assignments"]] == [0, 32]
    assert [item["slot_id"] for item in body["assignments"]] == [
        "genesis.vdp:bank:1",
        "genesis.vdp:bank:2",
    ]
    assert bundle.indices_data == bytes((0x11,)) * 64
    assert body["assignments"][1]["contact_y"] > body["assignments"][0]["contact_y"]
    # max_simultaneous weights planning only; it does not clone contact entries.
    assert len(body["assignments"]) == 2


def test_total_decoded_pixel_limit_preflights_multiple_sources(tmp_path):
    assets = [
        {
            "asset_id": "first",
            "path": "../../assets/first.png",
            "role": "player",
            "layer": "sprites",
            "palette_role": "PAL1",
        },
        {
            "asset_id": "second",
            "path": "../../assets/second.png",
            "role": "enemy",
            "layer": "sprites",
            "palette_role": "PAL2",
        },
    ]
    paths = _write_fixture(
        tmp_path / "checkout",
        images={
            "first.png": (8, 8, [RED] * 64),
            "second.png": (8, 8, [GREEN] * 64),
        },
        assets=assets,
    )
    plan, sources = _plan_and_sources(paths)
    with pytest.raises(ValueError, match="total preview pixel limit"):
        build_palette_preview_bundle(
            plan,
            sources,
            limits=PalettePreviewLimits(max_total_source_pixels=64),
        )


def test_proof_is_portable_stale_safe_and_artifact_bound(tmp_path):
    row = [TRANSPARENT, BLACK, RED, GREEN, BLUE, TRANSPARENT, BLACK, RED]
    first_paths = _write_fixture(
        tmp_path / "one",
        images={"hero.png": (8, 8, row * 8)},
    )
    second_paths = _write_fixture(
        tmp_path / "two",
        images={"hero.png": (8, 8, row * 8)},
    )
    first_plan, first_sources = _plan_and_sources(first_paths)
    second_plan, second_sources = _plan_and_sources(second_paths)
    first = build_palette_preview_bundle(first_plan, first_sources)
    second = build_palette_preview_bundle(second_plan, second_sources)

    assert first_plan.to_json() == second_plan.to_json()
    assert first.proof.to_json() == second.proof.to_json()
    assert first.cram_data == second.cram_data
    assert first.indices_data == second.indices_data
    assert first.preview_png == second.preview_png
    assert str(tmp_path) not in first.proof.to_json()
    assert "\\" not in first.proof.to_json()

    proof_path = tmp_path / "preview-proof.json"
    proof_path.write_text(first.proof.to_json(), encoding="ascii", newline="\n")
    loaded = load_palette_preview_proof(proof_path)
    assert loaded == first.proof
    assert isinstance(loaded, PalettePreviewProof)

    altered_scene = json.loads(first_paths[2].read_text(encoding="utf-8"))
    altered_scene["display_name"] = "Changed review target"
    first_paths[2].write_text(json.dumps(altered_scene), encoding="utf-8")
    changed_plan = plan_palette_scene(*first_paths[:3])
    with pytest.raises(ValueError, match="plan"):
        require_palette_preview_proof(changed_plan, first, first_sources)

    with pytest.raises(ValueError, match="CRAM|artifact|digest|hash"):
        require_palette_preview_proof(
            first_plan,
            replace(first, cram_data=bytes((first.cram_data[0] ^ 2,)) + first.cram_data[1:]),
            first_sources,
        )
    with pytest.raises(ValueError, match="indices|artifact|digest|hash"):
        require_palette_preview_proof(
            first_plan,
            replace(
                first,
                indices_data=bytes((first.indices_data[0] ^ 0x10,))
                + first.indices_data[1:],
            ),
            first_sources,
        )


def test_source_change_and_blocked_plan_fail_before_preview(tmp_path):
    ordinary = _write_fixture(
        tmp_path / "ordinary",
        images={"hero.png": (8, 8, [RED] * 64)},
    )
    plan, sources = _plan_and_sources(ordinary)
    with pytest.raises(ValueError, match="exactly match|missing"):
        build_palette_preview_bundle(plan, {})
    with pytest.raises(ValueError, match="exactly match|extra"):
        build_palette_preview_bundle(plan, {**sources, "extra": b"not an image"})
    for source_id in ("system-profile", next(
        item for item in sources if item.startswith("asset-source:")
    )):
        changed = dict(sources)
        changed[source_id] = changed[source_id] + b"tamper"
        with pytest.raises(ValueError, match="source|system|SHA|fingerprint|image"):
            build_palette_preview_bundle(plan, changed)

    colors = [
        (red, green, 0)
        for red in LEVELS[:4]
        for green in LEVELS[:4]
    ]
    protected = [
        {"name": f"locked_{index}", "rgb": list(color), "role": "locked"}
        for index, color in enumerate(colors)
    ]
    blocked_paths = _write_fixture(
        tmp_path / "blocked",
        images={
            "hero.png": (
                8,
                8,
                [(*colors[index % len(colors)], 255) for index in range(64)],
            )
        },
        protected_colors=protected,
    )
    blocked, blocked_sources = _plan_and_sources(blocked_paths)
    assert blocked.solver_status == "blocked"
    with pytest.raises(ValueError, match="blocked"):
        build_palette_preview_bundle(blocked, blocked_sources)


def test_proof_parser_rejects_noncanonical_json_and_body_tampering(tmp_path):
    paths = _write_fixture(
        tmp_path / "checkout",
        images={"hero.png": (8, 8, [RED] * 64)},
    )
    plan, sources = _plan_and_sources(paths)
    proof = build_palette_preview_bundle(plan, sources).proof

    with pytest.raises(ValueError, match="duplicate object key"):
        PalettePreviewProof.from_json('{"schema":"one","schema":"two"}')
    with pytest.raises(ValueError, match="non-standard number"):
        PalettePreviewProof.from_json('{"schema": NaN}')

    tampered = proof.to_dict()
    tampered["proof"]["bindings"]["plan_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="digest mismatch"):
        PalettePreviewProof.from_dict(tampered)


def test_approval_and_preview_are_independent_matching_sidecars(tmp_path):
    paths = _write_fixture(
        tmp_path / "checkout",
        images={"hero.png": (8, 8, [RED] * 64)},
    )
    plan, sources = _plan_and_sources(paths)
    bundle = build_palette_preview_bundle(plan, sources)
    original_plan = plan.to_json()

    approved = PalettePlanApproval.approve(plan, reviewed_by="art-director")
    rejected = PalettePlanApproval.reject(plan, reviewed_by="art-director")
    require_palette_preview_proof(plan, bundle, sources)
    require_approved_palette_preview(plan, approved, bundle, sources)
    require_approved_palette_preview_scene(plan, approved, bundle, *paths[:3])
    with pytest.raises(ValueError, match="approved"):
        require_approved_palette_preview(plan, rejected, bundle, sources)

    obsolete_body = plan.to_dict()["plan"]
    obsolete_body["capability"]["target_sha256"] = "0" * 64
    obsolete = PalettePlan(obsolete_body)
    obsolete_bundle = build_palette_preview_bundle(obsolete, sources)
    with pytest.raises(ValueError, match="active registry"):
        require_palette_preview_proof(obsolete, obsolete_bundle, sources)

    assert plan.to_json() == original_plan
    application = _proof_body(bundle)["application"]
    assert application["approval_required_for_generation"] is False
    assert application["approval_included"] is False
    assert set(_proof_body(bundle)["bindings"]) == {
        "plan_schema",
        "plan_sha256",
        "selected_context_sha256",
        "sources",
    }


def test_application_gate_replays_sources_not_only_self_consistent_hashes(tmp_path):
    pixels = [RED] * 16 + [GREEN] * 48
    paths = _write_fixture(
        tmp_path / "checkout",
        images={"hero.png": (8, 8, pixels)},
    )
    plan, sources = _plan_and_sources(paths)
    original = build_palette_preview_bundle(plan, sources)
    body = _proof_body(original)
    assignment = body["assignments"][0]
    decoded = _unpack_tiles(
        original.indices_data,
        tile_columns=assignment["tile_columns"],
        tile_rows=assignment["tile_rows"],
    )
    forged_pixels = bytes(reversed(decoded))
    forged_indices = bytes(
        (forged_pixels[index] << 4) | forged_pixels[index + 1]
        for index in range(0, len(forged_pixels), 2)
    )
    assignment["cropped_indices_sha256"] = sha256(forged_pixels).hexdigest()
    body["artifacts"]["indices"]["sha256"] = sha256(forged_indices).hexdigest()

    bank = next(
        item
        for item in body["palette_indices"]
        if item["bank_index"] == assignment["bank_index"]
    )
    palette = [tuple(entry["rgb"]) for entry in bank["entries"]]
    raw_rgba = b"".join(
        bytes((*palette[index], 255)) if index else bytes(4)
        for index in forged_pixels
    )
    output = BytesIO()
    Image.frombytes("RGBA", (8, 8), raw_rgba).save(
        output,
        format="PNG",
        optimize=False,
        compress_level=9,
    )
    forged_png = output.getvalue()
    body["contact_sheet"]["raw_rgba_sha256"] = sha256(raw_rgba).hexdigest()
    body["artifacts"]["preview"]["bytes"] = len(forged_png)
    body["artifacts"]["preview"]["sha256"] = sha256(forged_png).hexdigest()
    forged = PalettePreviewBundle(
        PalettePreviewProof(body),
        original.cram_data,
        forged_indices,
        forged_png,
    )

    with pytest.raises(ValueError, match="source replay"):
        require_palette_preview_proof(plan, forged, sources)


@pytest.mark.parametrize(
    "target",
    (
        "genesis",
        "genesis+sega_cd",
        "genesis+sega_32x",
        "genesis+sega_cd+sega_32x",
    ),
)
def test_genesis_vdp_preview_payload_is_composition_neutral(tmp_path, target):
    paths = _write_fixture(
        tmp_path / target.replace("+", "_"),
        target=target,
        images={"hero.png": (8, 8, [RED] * 64)},
    )
    plan, sources = _plan_and_sources(paths)
    bundle = build_palette_preview_bundle(plan, sources)

    assert plan.body["capability"]["target_id"] == target
    assert plan.body["capability"]["display_domain_id"] == "genesis.vdp"
    assert bundle.cram_data[32:36] == bytes.fromhex("00 00 00 0e")
    assert bundle.indices_data == bytes((0x11,)) * 32
    require_palette_preview_proof(plan, bundle, sources)


def test_writer_preflights_collisions_and_protects_every_bundle_path(tmp_path):
    paths = _write_fixture(
        tmp_path / "checkout",
        images={"hero.png": (8, 8, [RED] * 64)},
    )
    plan, sources = _plan_and_sources(paths)
    bundle = build_palette_preview_bundle(plan, sources)
    prefix = tmp_path / "out" / "scene"
    collision = Path(f"{prefix}.indices.bin")
    collision.parent.mkdir(parents=True)
    collision.write_bytes(b"keep me")

    with pytest.raises(ValueError, match="exist|overwrite"):
        write_palette_preview_bundle(bundle, prefix)
    assert collision.read_bytes() == b"keep me"
    assert not Path(f"{prefix}.preview-proof.json").exists()
    assert not Path(f"{prefix}.palette.cram.bin").exists()
    assert not Path(f"{prefix}.contact-sheet.png").exists()

    with pytest.raises(ValueError, match="must not replace|protected"):
        write_palette_preview_bundle(
            bundle,
            prefix,
            overwrite=True,
            protected_paths=(collision,),
        )
    assert collision.read_bytes() == b"keep me"

    blocked_parent = tmp_path / "not-a-directory"
    blocked_parent.write_bytes(b"ordinary file")
    with pytest.raises(ValueError, match="unable to write"):
        write_palette_preview_bundle(bundle, blocked_parent / "scene")
    assert blocked_parent.read_bytes() == b"ordinary file"

    written = write_palette_preview_bundle(bundle, prefix, overwrite=True)
    assert set(written) == {"proof", "cram", "indices", "preview"}
    assert collision.read_bytes() == bundle.indices_data
    assert load_palette_preview_bundle(written["proof"]) == bundle
    first = {name: path.read_bytes() for name, path in written.items()}
    with pytest.raises(ValueError, match="exist|overwrite"):
        write_palette_preview_bundle(bundle, prefix)
    assert {name: path.read_bytes() for name, path in written.items()} == first


def test_forced_writer_rolls_back_every_artifact_on_install_failure(
    tmp_path,
    monkeypatch,
):
    paths = _write_fixture(
        tmp_path / "checkout",
        images={"hero.png": (8, 8, [RED] * 64)},
    )
    plan, sources = _plan_and_sources(paths)
    bundle = build_palette_preview_bundle(plan, sources)
    prefix = tmp_path / "out" / "scene"
    written = write_palette_preview_bundle(bundle, prefix)
    original = {name: path.read_bytes() for name, path in written.items()}
    real_replace = palette_preview_module.os.replace
    calls = 0

    def fail_one_install(source, destination):
        nonlocal calls
        calls += 1
        if calls == 7:  # four backups, two installs, then fail the third
            raise OSError("injected install failure")
        return real_replace(source, destination)

    monkeypatch.setattr(palette_preview_module.os, "replace", fail_one_install)
    with pytest.raises(ValueError, match="unable to write"):
        write_palette_preview_bundle(bundle, prefix, overwrite=True)

    assert {name: path.read_bytes() for name, path in written.items()} == original
    assert not [
        path
        for path in prefix.parent.iterdir()
        if path.suffix in {".tmp", ".backup"}
    ]


def test_scene_consumer_rebuilds_the_exact_plan_and_sources(tmp_path, monkeypatch):
    paths = _write_fixture(
        tmp_path / "checkout",
        images={"hero.png": (8, 8, [RED] * 64)},
    )
    plan, sources = _plan_and_sources(paths)
    direct = build_palette_preview_bundle(plan, sources)
    rebuilt = preview_palette_scene(plan, *paths[:3])
    assert rebuilt == direct

    hero_path = paths[3]["hero.png"]
    hero_fingerprint = next(
        item
        for item in plan.body["inputs"]["asset_sources"]
        if item["source_id"].startswith("asset-source:")
    )
    real_read = palette_preview_module._read_bounded_file
    observed: list[tuple[Path, int, str]] = []

    def change_asset_after_rebuild(path, maximum, field):
        observed.append((path, maximum, field))
        data = real_read(path, maximum, field)
        if field == "system profile":
            hero_path.write_bytes(hero_path.read_bytes() + b"late change")
        return data

    monkeypatch.setattr(
        palette_preview_module,
        "_read_bounded_file",
        change_asset_after_rebuild,
    )
    with pytest.raises(ValueError, match="byte limit|changed"):
        preview_palette_scene(plan, *paths[:3])
    assert any(
        path == hero_path.resolve()
        and maximum == hero_fingerprint["bytes"]
        and field == "palette preview source image"
        for path, maximum, field in observed
    )


def test_cli_is_dry_run_by_default_and_refuses_implicit_overwrite(
    tmp_path,
    capsys,
):
    paths = _write_fixture(
        tmp_path / "checkout",
        images={"hero.png": (8, 8, [RED] * 64)},
    )
    plan, _sources = _plan_and_sources(paths)
    plan_path = tmp_path / "artifacts" / "scene.palette-plan.json"
    plan.save(plan_path)
    prefix = tmp_path / "artifacts" / "scene"
    protected = {
        path: sha256(path.read_bytes()).hexdigest()
        for path in (*paths[:3], *paths[3].values(), plan_path)
    }
    arguments = [
        "--palette-plan",
        str(plan_path),
        "--system-profile",
        str(paths[0]),
        "--art-direction",
        str(paths[1]),
        "--scene-manifest",
        str(paths[2]),
        "--output-prefix",
        str(prefix),
        "--json",
    ]

    assert preview_palettes_main(arguments) == 0
    dry = capsys.readouterr()
    assert json.loads(dry.out)["schema"] == "ardk.palette-preview-proof.v1"
    assert "DRY RUN" in dry.err
    assert not Path(f"{prefix}.preview-proof.json").exists()

    assert preview_palettes_main([*arguments, "--no-dry-run"]) == 0
    written = capsys.readouterr()
    assert "Wrote" in written.err
    output_paths = [
        Path(f"{prefix}.preview-proof.json"),
        Path(f"{prefix}.palette.cram.bin"),
        Path(f"{prefix}.indices.bin"),
        Path(f"{prefix}.contact-sheet.png"),
    ]
    first = {path: path.read_bytes() for path in output_paths}

    assert preview_palettes_main([*arguments, "--no-dry-run"]) == 2
    refused = capsys.readouterr()
    assert "already exists" in refused.err
    assert {path: path.read_bytes() for path in output_paths} == first

    assert preview_palettes_main(
        [*arguments, "--no-dry-run", "--force"]
    ) == 0
    capsys.readouterr()
    assert {path: path.read_bytes() for path in output_paths} == first
    assert {
        path: sha256(path.read_bytes()).hexdigest() for path in protected
    } == protected


def test_pipeline_import_spellings_share_preview_type_identity():
    short = importlib.import_module("pipeline.palette_preview")
    qualified = importlib.import_module("tools.pipeline.palette_preview")

    assert short is qualified
    assert short.PalettePreviewProof is qualified.PalettePreviewProof
    assert short.PalettePreviewBundle is qualified.PalettePreviewBundle
