"""Coverage for processing.py's sprite detectors.

Currently narrow by design: this module has no dedicated test file, and this
file exists to pin down one specific regression (see below) rather than
provide comprehensive coverage of the whole module.
"""

from __future__ import annotations

from pathlib import Path
import sys

from PIL import Image

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.platforms import BoundingBox  # noqa: E402
from pipeline.processing import FloodFillBackgroundDetector  # noqa: E402


def test_flood_fill_detector_finds_a_real_sprite_without_crashing():
    # BoundingBox is constructed live in FloodFillBackgroundDetector's
    # _get_tight_bounds whenever it actually finds content, but processing.py
    # never imported it (only PlatformConfig/NESConfig/GenesisConfig/
    # SNESConfig/GameBoyConfig were imported from .platforms) -- so any real
    # (non-empty) detection crashed with NameError: name 'BoundingBox' is not
    # defined. Nothing in this repo's test suite previously ran real,
    # non-dry-run sprite detection end to end, so this was never caught.
    img = Image.new("RGBA", (32, 32), (0, 0, 0, 255))
    pixels = img.load()
    for y in range(8, 24):
        for x in range(8, 24):
            pixels[x, y] = (255, 0, 0, 255)

    boxes = FloodFillBackgroundDetector().detect(img)

    assert len(boxes) >= 1
    assert all(isinstance(box, BoundingBox) for box in boxes)
    box = boxes[0]
    assert box.width > 4
    assert box.height > 4
