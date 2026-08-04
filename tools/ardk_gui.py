"""Entry point for the ARDK desktop shell.

Usage::

    python tools/ardk_gui.py
"""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gui.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
