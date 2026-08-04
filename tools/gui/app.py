"""ARDK desktop shell.

A tabbed window that hosts panes. Panes are registered in ``PANES`` and
constructed lazily, so adding one is a single entry plus a Frame subclass
taking a parent widget -- the shell itself stays unaware of what any pane
does.

Tkinter is used deliberately: it ships with Python, so the toolkit adds no
dependency to a repository whose other entry points are all CLI.

Run::

    python tools/ardk_gui.py
    python tools/ardk_gui.py --self-test   # build widgets, exit, no window
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import tkinter as tk
from tkinter import ttk

TOOLS_ROOT = Path(__file__).resolve().parents[1]
if str(TOOLS_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOLS_ROOT))

from gui.credentials import TITLE as CREDENTIALS_TITLE  # noqa: E402
from gui.credentials import CredentialsPane  # noqa: E402

#: (tab label, factory) in display order.
PANES = [
    (CREDENTIALS_TITLE, CredentialsPane),
]


def build_window(root: tk.Misc) -> ttk.Notebook:
    """Populate a root window with every registered pane."""
    notebook = ttk.Notebook(root)
    notebook.pack(fill="both", expand=True)
    for label, factory in PANES:
        notebook.add(factory(notebook), text=label)
    return notebook


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ARDK desktop shell.")
    parser.add_argument(
        "--self-test", action="store_true",
        help="build every pane and exit, without showing a window",
    )
    args = parser.parse_args(argv)

    root = tk.Tk()
    root.title("ARDK")
    root.minsize(720, 420)
    try:
        notebook = build_window(root)
        if args.self_test:
            root.update_idletasks()
            print(f"built {len(notebook.tabs())} pane(s): "
                  f"{', '.join(label for label, _ in PANES)}")
            return 0
        root.mainloop()
    finally:
        if args.self_test:
            root.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
