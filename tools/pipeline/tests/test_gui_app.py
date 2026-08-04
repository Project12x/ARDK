"""Smoke coverage for the ARDK desktop shell.

Guards the wiring rather than the look: that every registered pane still
imports and constructs, and that the credentials pane never renders key
material. Skipped where no display is available.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

tk = pytest.importorskip("tkinter")

from gui.app import PANES, build_window  # noqa: E402
from gui import credentials as _credentials  # noqa: E402

# Bind to the module instance the GUI actually resolved. ARDK's mixed
# sys.path roots can load tools/configs/api_keys.py twice, as both
# "configs.api_keys" and "tools.configs.api_keys"; patching the other copy
# silently does nothing.
api_keys = sys.modules[_credentials.describe_sources.__module__]


@pytest.fixture
def root():
    try:
        window = tk.Tk()
    except tk.TclError as error:  # pragma: no cover - headless machines
        pytest.skip(f"no display available: {error}")
    window.withdraw()
    yield window
    window.destroy()


def test_every_registered_pane_constructs(root):
    notebook = build_window(root)
    root.update_idletasks()
    assert len(notebook.tabs()) == len(PANES)
    assert [notebook.tab(tab, "text") for tab in notebook.tabs()] == [
        label for label, _ in PANES
    ]


def test_pane_registry_is_not_empty():
    assert PANES, "the shell would open an empty window"


def test_credentials_pane_lists_every_known_service(root, monkeypatch):
    monkeypatch.setattr(api_keys, "_read_keyring", lambda service: "")
    from gui.credentials import CredentialsPane

    pane = CredentialsPane(root)
    root.update_idletasks()
    assert set(pane._tree.get_children()) == set(api_keys.SERVICE_ENV_VARS)


def test_credentials_pane_never_displays_key_material(root, monkeypatch):
    monkeypatch.setenv("PIXELLAB_API_KEY", "env-secret-value")
    monkeypatch.setattr(api_keys, "_read_keyring", lambda service: "stored-secret")
    from gui.credentials import CredentialsPane

    pane = CredentialsPane(root)
    root.update_idletasks()
    rendered = []
    for item in pane._tree.get_children():
        rendered.append(pane._tree.item(item, "text"))
        rendered.extend(str(value) for value in pane._tree.item(item, "values"))
    blob = " ".join(rendered)
    assert "env-secret-value" not in blob
    assert "stored-secret" not in blob


def test_credentials_pane_warns_when_the_environment_shadows_a_stored_key(
    root, monkeypatch
):
    monkeypatch.setenv("PIXELLAB_API_KEY", "env-secret-value")
    monkeypatch.setattr(api_keys, "_read_keyring", lambda service: "stored-secret")
    from gui.credentials import CredentialsPane

    pane = CredentialsPane(root)
    root.update_idletasks()
    note = pane._tree.item("pixellab", "values")[1]
    assert "shadow" in note.lower()
    assert "PIXELLAB_API_KEY" in note


def test_credentials_entry_masks_input(root):
    from gui.credentials import CredentialsPane

    pane = CredentialsPane(root)
    root.update_idletasks()
    entries = [
        child for child in _walk(pane)
        if child.winfo_class() == "TEntry"
    ]
    assert entries, "expected a key entry widget"
    assert all(str(entry.cget("show")) not in ("", "None") for entry in entries)


def _walk(widget):
    for child in widget.winfo_children():
        yield child
        yield from _walk(child)
