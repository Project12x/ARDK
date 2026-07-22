#!/usr/bin/env python3
"""Generate a digest-bound indexed preview for one PalettePlan."""

from __future__ import annotations

from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).parent))

from pipeline.preview_palettes import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
