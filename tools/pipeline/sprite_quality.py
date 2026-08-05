"""Automated quality gate for enhanced sprite art.

Generative enhancement can wreck a sprite in ways that still look fine in
isolation, so this measures the three failures that matter and that a
human eye misses at scale:

- **Silhouette drift.** The pose or outline moved. This is the serious one:
  a port's collision and animation code is written against the original
  shape, so a sprite that merely *looks* good but occupies different pixels
  is a bug, not a style choice. Measured as intersection-over-union of the
  opaque masks.
- **Lost interior detail.** The silhouette is intact but the inside turned
  to mush -- readable eyes become a smear. Invisible to IoU, so measured
  with structural similarity over the luminance channel.
- **Palette violations.** More colours than the target can encode, or
  colours the target hardware cannot represent at all.

Colour *gain* is also reported, since an enhancement pass that returns the
input unchanged is a silently wasted call rather than a success.
"""

from __future__ import annotations

from typing import Callable, NamedTuple, Sequence  # noqa: F401

import numpy as np
from PIL import Image
from skimage.metrics import structural_similarity

__all__ = [
    "BatchReport",
    "QualityReport",
    "SpriteQualityError",
    "compare_sprites",
    "gate_batch",
    "grid_checker",
    "is_blank",
    "pce_grid_checker",
]

PaletteChecker = Callable[[Sequence[tuple[int, int, int]]], bool]

#: Smallest edge length at which an SSIM score carries enough windows to
#: be meaningful. 8x8 background tiles fall below it.
MIN_SSIM_SIZE = 16


class SpriteQualityError(ValueError):
    """Raised when the inputs cannot be compared at all."""


class QualityReport(NamedTuple):
    """Measurements plus the pass/fail verdict and why it failed."""

    silhouette_iou: float
    structural_similarity: float
    structural_similarity_reliable: bool
    original_colors: int
    enhanced_colors: int
    added_colors: int
    palette_legal: bool
    passed: bool
    failures: list[str]

    def summary(self) -> str:
        verdict = "PASS" if self.passed else "FAIL"
        mark = "" if self.structural_similarity_reliable else "?"
        line = (
            f"{verdict}  iou={self.silhouette_iou:.3f} "
            f"ssim={self.structural_similarity:.3f}{mark} "
            f"colours={self.original_colors}->{self.enhanced_colors} "
            f"legal={self.palette_legal}"
        )
        if self.failures:
            line += "\n  " + "\n  ".join(self.failures)
        return line


class BatchReport(NamedTuple):
    """Aggregate verdict over a sheet or bank of sprites."""

    total: int
    blank: int
    gated: int
    passed: int
    results: list[tuple[str, QualityReport]]
    failures: list[tuple[str, list[str]]]
    reason_counts: dict[str, int]

    @property
    def pass_rate(self) -> float:
        return self.passed / self.gated if self.gated else 0.0

    def summary(self) -> str:
        line = (f"{self.passed}/{self.gated} passed "
                f"({self.pass_rate * 100:.1f}%)")
        if self.blank:
            line += f", {self.blank} blank skipped"
        for reason, count in sorted(
            self.reason_counts.items(), key=lambda item: -item[1]
        ):
            line += f"\n  {count:4}  {reason}"
        return line


def is_blank(image: Image.Image) -> bool:
    """True when nothing is drawn. Sprite banks pad with unused cells."""
    return not _opaque_mask(image).any()


def gate_batch(
    items: Sequence[tuple[str, Image.Image, Image.Image]],
    **thresholds,
) -> BatchReport:
    """Gate many original/enhanced pairs and aggregate the verdicts.

    ``items`` is ``(name, original, enhanced)``. Pairs where either image
    is blank are counted separately rather than passed or failed: unused
    cells are padding in the source bank, and scoring them either way
    distorts the rate a bulk run reports.

    Extra keyword arguments are forwarded to :func:`compare_sprites`.
    """
    results: list[tuple[str, QualityReport]] = []
    failures: list[tuple[str, list[str]]] = []
    reason_counts: dict[str, int] = {}
    blank = 0

    for name, original, enhanced in items:
        if is_blank(original) or is_blank(enhanced):
            blank += 1
            continue
        report = compare_sprites(original, enhanced, **thresholds)
        results.append((name, report))
        if not report.passed:
            failures.append((name, report.failures))
            for reason in report.failures:
                key = reason.split(":")[0]
                reason_counts[key] = reason_counts.get(key, 0) + 1

    return BatchReport(
        total=len(items),
        blank=blank,
        gated=len(results),
        passed=sum(1 for _name, report in results if report.passed),
        results=results,
        failures=failures,
        reason_counts=reason_counts,
    )


def grid_checker(levels: int) -> PaletteChecker:
    """Accept only colours lying on an evenly spaced per-channel grid.

    A channel is legal when snapping it to the nearest of ``levels``
    evenly spaced steps and re-expanding that step back to 0-255
    reproduces the channel exactly. Both the snap and the re-expansion
    round to the nearest integer -- symmetric roundtripping is what makes
    this a *grid membership* test rather than a lossy requantization, so
    it must not floor-divide on the way back out, or it silently
    legalises the wrong values on the low side of every step.
    """
    step = 255 / (levels - 1)

    def check(colors: Sequence[tuple[int, int, int]]) -> bool:
        return all(
            round(round(channel / step) * step) == channel
            for color in colors
            for channel in color
        )

    return check


def pce_grid_checker() -> PaletteChecker:
    """PC Engine colours are 3 bits per channel, so 8 levels each."""
    return grid_checker(8)


def _opaque_mask(image: Image.Image) -> np.ndarray:
    return np.array(image.convert("RGBA"))[:, :, 3] > 0


def _colors(image: Image.Image) -> list[tuple[int, int, int]]:
    pixels = np.array(image.convert("RGBA")).reshape(-1, 4)
    opaque = pixels[pixels[:, 3] > 0][:, :3]
    return [tuple(int(c) for c in color) for color in np.unique(opaque, axis=0)]


def compare_sprites(
    original: Image.Image,
    enhanced: Image.Image,
    *,
    min_iou: float = 0.95,
    min_ssim: float = 0.35,
    min_added_colors: int = 0,
    max_colors: int | None = None,
    palette_checker: PaletteChecker | None = None,
) -> QualityReport:
    """Measure an enhanced sprite against the art it was derived from.

    ``min_ssim`` defaults low because legitimate shading changes interior
    pixels a great deal; it is tuned to catch detail collapsing, not to
    demand the interior stay similar.
    """
    if original.size != enhanced.size:
        raise SpriteQualityError(
            f"sprites must share a size; got {original.size} and {enhanced.size}"
        )

    original_mask = _opaque_mask(original)
    enhanced_mask = _opaque_mask(enhanced)
    if not original_mask.any():
        raise SpriteQualityError("the original sprite is empty (fully transparent)")
    if not enhanced_mask.any():
        raise SpriteQualityError("the enhanced sprite is empty (fully transparent)")

    union = np.logical_or(original_mask, enhanced_mask).sum()
    intersection = np.logical_and(original_mask, enhanced_mask).sum()
    iou = float(intersection / union) if union else 0.0

    # Compare luminance only where either sprite has pixels, so the
    # transparent surround cannot inflate the score.
    def luminance(image: Image.Image) -> np.ndarray:
        rgba = np.array(image.convert("RGBA")).astype(float)
        grey = rgba[:, :, :3] @ np.array([0.299, 0.587, 0.114])
        return np.where(rgba[:, :, 3] > 0, grey, 0.0)

    # SSIM compares local windows, so it needs enough of them to mean
    # anything. An 8x8 background tile admits only a handful and scores
    # near zero -- even negative -- on shading that is demonstrably fine.
    # Below this size the number is reported but not gated on.
    ssim_reliable = min(original.size) >= MIN_SSIM_SIZE

    first, second = luminance(original), luminance(enhanced)
    span = max(first.max(), second.max()) - min(first.min(), second.min())
    if span == 0:
        ssim = 1.0
    else:
        side = min(first.shape)
        window = min(7, side if side % 2 else side - 1)
        ssim = float(structural_similarity(
            first, second, data_range=span,
            win_size=max(3, window),
        ))

    original_colors = _colors(original)
    enhanced_colors = _colors(enhanced)
    legal = palette_checker(enhanced_colors) if palette_checker else True

    failures: list[str] = []
    if iou < min_iou:
        failures.append(
            f"silhouette drifted: IoU {iou:.3f} below {min_iou:.3f}"
        )
    if ssim_reliable and ssim < min_ssim:
        failures.append(
            f"interior detail lost: SSIM {ssim:.3f} below {min_ssim:.3f}"
        )
    added = len(enhanced_colors) - len(original_colors)
    if added < min_added_colors:
        failures.append(
            f"colour depth did not increase: gained {added}, "
            f"expected at least {min_added_colors}"
        )
    if max_colors is not None and len(enhanced_colors) > max_colors:
        failures.append(
            f"palette too wide: {len(enhanced_colors)} colours exceeds "
            f"the max of {max_colors}"
        )
    if not legal:
        failures.append("palette not legal for the target hardware grid")

    return QualityReport(
        silhouette_iou=iou,
        structural_similarity=ssim,
        structural_similarity_reliable=ssim_reliable,
        original_colors=len(original_colors),
        enhanced_colors=len(enhanced_colors),
        added_colors=added,
        palette_legal=legal,
        passed=not failures,
        failures=failures,
    )
