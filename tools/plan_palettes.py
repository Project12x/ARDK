#!/usr/bin/env python3
"""Generate an immutable, source-pinned PalettePlan for one scene."""

from __future__ import annotations

from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).parent))

from pipeline.plan_palettes import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
