"""Coverage for the enhanced-sprite quality gate.

The gate exists because generative enhancement can silently wreck a sprite
in ways that still look plausible in isolation: the pose shifts, fine
detail mushes, or the palette leaves what the hardware can encode. Judging
that by eye does not scale past a handful of frames.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from PIL import Image  # noqa: E402

from pipeline.sprite_quality import (  # noqa: E402
    SpriteQualityError,
    compare_sprites,
    gate_batch,
    grid_checker,
    is_blank,
    pce_grid_checker,
)


def _sprite(pattern: list[str], colors: dict[str, tuple[int, int, int]]) -> Image.Image:
    """Build a sprite from an ASCII pattern; '.' is transparent."""
    image = Image.new("RGBA", (len(pattern[0]), len(pattern)), (0, 0, 0, 0))
    for y, row in enumerate(pattern):
        for x, key in enumerate(row):
            if key != ".":
                image.putpixel((x, y), (*colors[key], 255))
    return image


BLOB = [
    "....",
    ".aa.",
    ".aa.",
    "....",
]
SHIFTED = [
    "....",
    "....",
    "..aa",
    "..aa",
]
# Colours must sit on the PCE 3-3-3 grid {0,36,73,109,146,182,219,255}.
# The raw NES green (136,216,0) is NOT on it -- using that here made the
# illegal-colour test pass for the wrong reason.
FLAT = {"a": (146, 219, 0)}
SHADED = {"a": (146, 219, 0), "b": (73, 109, 0), "c": (182, 255, 0)}


def test_identical_sprites_score_perfectly():
    sprite = _sprite(BLOB, FLAT)
    report = compare_sprites(sprite, sprite)
    assert report.silhouette_iou == pytest.approx(1.0)
    assert report.structural_similarity == pytest.approx(1.0)
    assert report.passed is True
    assert report.failures == []


def test_a_moved_silhouette_fails_the_gate():
    # Pose drift is the failure that breaks collision and animation code,
    # so it must fail even though the art may look fine on its own.
    report = compare_sprites(_sprite(BLOB, FLAT), _sprite(SHIFTED, FLAT))
    assert report.silhouette_iou < 0.5
    assert report.passed is False
    assert any("silhouette" in failure for failure in report.failures)


def test_recolouring_within_the_same_silhouette_passes():
    original = _sprite(BLOB, FLAT)
    shaded = _sprite(["....", ".bc.", ".ca.", "...."], SHADED)
    report = compare_sprites(original, shaded)
    assert report.silhouette_iou == pytest.approx(1.0)
    assert report.passed is True


def test_counts_colours_and_reports_the_gain():
    original = _sprite(BLOB, FLAT)
    shaded = _sprite(["....", ".bc.", ".ca.", "...."], SHADED)
    report = compare_sprites(original, shaded)
    assert report.original_colors == 1
    assert report.enhanced_colors == 3
    assert report.added_colors == 2


def test_a_palette_that_did_not_grow_is_reported_not_hidden():
    sprite = _sprite(BLOB, FLAT)
    report = compare_sprites(sprite, sprite, min_added_colors=1)
    assert report.added_colors == 0
    assert report.passed is False
    assert any("colour" in f or "color" in f for f in report.failures)


def test_exceeding_the_target_palette_budget_fails():
    original = _sprite(BLOB, FLAT)
    busy = _sprite(["....", ".bc.", ".ca.", "...."], SHADED)
    report = compare_sprites(original, busy, max_colors=2)
    assert report.passed is False
    assert any("max" in failure.lower() for failure in report.failures)


def test_off_grid_colours_fail_the_legality_check():
    original = _sprite(BLOB, FLAT)
    illegal = _sprite(BLOB, {"a": (147, 219, 0)})   # 147 is one off the grid
    report = compare_sprites(original, illegal, palette_checker=pce_grid_checker())
    assert report.palette_legal is False
    assert report.passed is False
    assert any("legal" in failure for failure in report.failures)


def test_on_grid_colours_pass_the_legality_check():
    sprite = _sprite(BLOB, FLAT)
    report = compare_sprites(sprite, sprite, palette_checker=pce_grid_checker())
    assert report.palette_legal is True


def test_grid_checker_reconstructs_by_rounding_not_flooring():
    # Pins the exact bug: grid_checker used to reconstruct a legal channel
    # value with floor division (`* 255 // (levels - 1)`), which legalises
    # {0,36,72,109,145,182,218,255} for 8 levels instead of the
    # hardware-correct, round-derived {0,36,73,109,146,182,219,255}. A
    # checker built on floor division wrongly accepts the old (145,182,218)
    # trio and wrongly rejects the true (146,182,219) trio -- this test
    # would have caught that regression directly.
    checker = pce_grid_checker()
    assert checker([(146, 73, 219)]) is True
    assert checker([(145, 72, 218)]) is False


def test_grid_checker_is_correct_for_other_level_counts():
    # The reconstruction must round for any levels, not just the PCE's 8 --
    # a hardcoded 8-value special case would hide the same bug elsewhere.
    checker = grid_checker(5)  # step = 255/4 = 63.75
    legal = [round(i * 255 / 4) for i in range(5)]
    assert checker([tuple(legal)]) is True
    off_grid = tuple(v + 1 if v < 255 else v - 1 for v in legal)
    assert checker([off_grid]) is False


def test_structural_similarity_drops_when_interior_detail_is_lost():
    # Same silhouette, but the interior is flattened to one tone: exactly
    # the "face turned to mush" failure that silhouette IoU cannot see.
    detailed = _sprite(
        ["abca", "bcab", "cabc", "abca"],
        {"a": (0, 0, 0), "b": (255, 255, 255), "c": (128, 128, 128)},
    )
    flattened = _sprite(
        ["aaaa", "aaaa", "aaaa", "aaaa"], {"a": (128, 128, 128)}
    )
    report = compare_sprites(detailed, flattened)
    assert report.silhouette_iou == pytest.approx(1.0)
    assert report.structural_similarity < 0.5


def test_mismatched_sizes_are_rejected():
    with pytest.raises(SpriteQualityError, match="size"):
        compare_sprites(_sprite(BLOB, FLAT), Image.new("RGBA", (8, 8)))


def test_a_fully_transparent_enhancement_is_rejected():
    # A blank result would otherwise score 0 IoU and merely "fail", hiding
    # that the generation returned nothing at all.
    with pytest.raises(SpriteQualityError, match="empty"):
        compare_sprites(_sprite(BLOB, FLAT), Image.new("RGBA", (4, 4)))


def test_thresholds_are_configurable():
    original = _sprite(BLOB, FLAT)
    shifted = _sprite(SHIFTED, FLAT)
    strict = compare_sprites(original, shifted, min_iou=0.9)
    # SSIM is bounded [-1, 1] and goes negative on anti-correlated images,
    # so 0.0 is not actually the permissive floor.
    lenient = compare_sprites(original, shifted, min_iou=0.0, min_ssim=-1.0)
    assert strict.passed is False
    assert lenient.passed is True


def _tile(colors: dict[str, tuple[int, int, int]], pattern: list[str]) -> Image.Image:
    image = Image.new("RGBA", (len(pattern[0]), len(pattern)))
    for y, row in enumerate(pattern):
        for x, key in enumerate(row):
            image.putpixel((x, y), (*colors[key], 255))
    return image


def test_ssim_is_reported_unreliable_on_tiny_images():
    # An 8x8 background tile admits only a handful of SSIM windows, so the
    # score is statistically meaningless -- it lands near zero or negative
    # on perfectly good shading. Gating on it there fails valid work.
    noisy = _tile({"a": (0, 0, 0), "b": (255, 255, 255)},
                  ["abababab", "babababa"] * 4)
    shaded = _tile({"a": (72, 72, 72), "b": (182, 182, 182)},
                   ["abababab", "babababa"] * 4)
    report = compare_sprites(noisy, shaded)
    assert report.structural_similarity_reliable is False
    assert not any("detail" in failure for failure in report.failures)


def test_ssim_is_reliable_at_sprite_size():
    sprite = _sprite(BLOB, FLAT)
    big = sprite.resize((16, 16), Image.NEAREST)
    report = compare_sprites(big, big)
    assert report.structural_similarity_reliable is True


def test_an_unreliable_ssim_still_gates_everything_else():
    tiny = _tile({"a": (145, 218, 0)}, ["aa", "aa"])
    report = compare_sprites(tiny, tiny, min_added_colors=1)
    assert report.structural_similarity_reliable is False
    assert report.passed is False      # colour gain still enforced


def test_is_blank_identifies_padding_cells():
    # Sprite banks contain unused cells. They are padding, not failures,
    # and counting them as either passes or failures distorts a bulk run.
    assert is_blank(Image.new("RGBA", (8, 8))) is True
    assert is_blank(_sprite(BLOB, FLAT)) is False


def test_gate_batch_summarises_a_whole_sheet():
    good = _sprite(["....", ".bc.", ".ca.", "...."], SHADED)
    drifted = _sprite(SHIFTED, FLAT)
    original = _sprite(BLOB, FLAT)
    report = gate_batch([
        ("cell0", original, good),
        ("cell1", original, drifted),
        ("cell2", original, Image.new("RGBA", (4, 4))),   # blank output
    ])
    assert report.total == 3
    assert report.blank == 1
    assert report.gated == 2
    assert report.passed == 1
    assert report.pass_rate == pytest.approx(0.5)


def test_gate_batch_names_the_failures():
    original = _sprite(BLOB, FLAT)
    report = gate_batch([("bad", original, _sprite(SHIFTED, FLAT))])
    assert [name for name, _ in report.failures] == ["bad"]
    assert any("silhouette" in reason
               for _name, reasons in report.failures for reason in reasons)


def test_gate_batch_histograms_failure_reasons():
    # A bulk run needs to know which failure dominates, not just the count.
    original = _sprite(BLOB, FLAT)
    drifted = _sprite(SHIFTED, FLAT)
    report = gate_batch([("a", original, drifted), ("b", original, drifted)])
    assert report.reason_counts["silhouette drifted"] == 2


def test_gate_batch_passes_thresholds_through():
    original = _sprite(BLOB, FLAT)
    drifted = _sprite(SHIFTED, FLAT)
    lenient = gate_batch([("a", original, drifted)], min_iou=0.0, min_ssim=-1.0)
    assert lenient.passed == 1


def test_gate_batch_of_nothing_is_empty_not_an_error():
    report = gate_batch([])
    assert report.total == 0
    assert report.pass_rate == 0.0


def test_report_renders_a_readable_summary():
    sprite = _sprite(BLOB, FLAT)
    summary = compare_sprites(sprite, sprite).summary()
    assert "iou" in summary.lower()
    assert "PASS" in summary
