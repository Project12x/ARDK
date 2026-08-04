"""Credentials pane: store API keys in the OS credential store.

Deliberately write-only about key material. The pane reports *where* each
key resolves from and never renders a stored value, because a reveal
control would reintroduce exactly the shoulder-surfing and screenshot
exposure that moving secrets out of the working tree removes.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from configs.api_keys import (
    KEYRING_SERVICE,
    SERVICE_ENV_VARS,
    delete_stored_key,
    describe_sources,
    store_api_key,
)

TITLE = "Credentials"

_SOURCE_LABELS = {
    "runtime": "runtime override",
    "environment": "environment variable",
    "keyring": "credential store",
    "unset": "not configured",
}


class CredentialsPane(ttk.Frame):
    """Store and inspect API keys without ever displaying them."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, padding=12)
        self._service = tk.StringVar(value=sorted(SERVICE_ENV_VARS)[0])
        self._secret = tk.StringVar()
        self._message = tk.StringVar()
        self._build()
        self.refresh()

    def _build(self) -> None:
        self.columnconfigure(0, weight=1)

        intro = ttk.Label(
            self,
            text=(
                f"Keys are stored in your OS credential store under "
                f"'{KEYRING_SERVICE}'. Values are never displayed here.\n"
                "Lookup order: runtime override, then environment variable, "
                "then credential store."
            ),
            justify="left",
        )
        intro.grid(row=0, column=0, sticky="w", pady=(0, 10))

        table = ttk.Frame(self)
        table.grid(row=1, column=0, sticky="nsew")
        table.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        self._tree = ttk.Treeview(
            table, columns=("source", "note"), show="tree headings", height=6
        )
        self._tree.heading("#0", text="Service")
        self._tree.heading("source", text="Resolves from")
        self._tree.heading("note", text="Note")
        self._tree.column("#0", width=140, stretch=False)
        self._tree.column("source", width=180, stretch=False)
        self._tree.column("note", width=320)
        self._tree.grid(row=0, column=0, sticky="nsew")
        self._tree.bind("<<TreeviewSelect>>", self._on_select)

        form = ttk.LabelFrame(self, text="Store a key", padding=10)
        form.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        form.columnconfigure(1, weight=1)

        ttk.Label(form, text="Service").grid(row=0, column=0, sticky="w", padx=(0, 8))
        chooser = ttk.Combobox(
            form, textvariable=self._service,
            values=sorted(SERVICE_ENV_VARS), state="readonly", width=18,
        )
        chooser.grid(row=0, column=1, sticky="w")
        chooser.bind("<<ComboboxSelected>>", lambda _event: self._clear_message())

        ttk.Label(form, text="API key").grid(
            row=1, column=0, sticky="w", padx=(0, 8), pady=(8, 0)
        )
        entry = ttk.Entry(form, textvariable=self._secret, show="•", width=48)
        entry.grid(row=1, column=1, sticky="ew", pady=(8, 0))
        entry.bind("<Return>", lambda _event: self._save())

        buttons = ttk.Frame(form)
        buttons.grid(row=2, column=1, sticky="w", pady=(10, 0))
        ttk.Button(buttons, text="Save", command=self._save).grid(row=0, column=0)
        ttk.Button(buttons, text="Delete stored", command=self._delete).grid(
            row=0, column=1, padx=(8, 0)
        )
        ttk.Button(buttons, text="Refresh", command=self.refresh).grid(
            row=0, column=2, padx=(8, 0)
        )

        ttk.Label(self, textvariable=self._message, justify="left").grid(
            row=3, column=0, sticky="w", pady=(10, 0)
        )

    def refresh(self) -> None:
        """Re-read resolution status for every known service."""
        selected = self._service.get()
        for item in self._tree.get_children():
            self._tree.delete(item)
        for row in describe_sources():
            note = ""
            if row.keyring_shadowed:
                note = f"stored key is shadowed by {row.env_var}"
            elif row.source == "environment":
                note = f"from {row.env_var}"
            elif row.source == "unset":
                note = "no key available"
            self._tree.insert(
                "", "end", iid=row.service, text=row.service,
                values=(_SOURCE_LABELS[row.source], note),
            )
        if selected in self._tree.get_children():
            self._tree.selection_set(selected)

    def _on_select(self, _event: object) -> None:
        selection = self._tree.selection()
        if selection:
            self._service.set(selection[0])
            self._clear_message()

    def _clear_message(self) -> None:
        self._message.set("")

    def _save(self) -> None:
        service = self._service.get()
        secret = self._secret.get().strip()
        if not secret:
            messagebox.showwarning(
                "No key entered", "Paste a key before saving.", parent=self
            )
            return
        try:
            store_api_key(service, secret)
        except Exception as error:
            messagebox.showerror(
                "Could not store key",
                f"The credential store rejected the write:\n\n{error}",
                parent=self,
            )
            return

        self._secret.set("")
        self.refresh()

        # Saving into a shadowed slot looks like a no-op from the caller's
        # side, so say so rather than reporting a bare success.
        status = {row.service: row for row in describe_sources()}[service]
        if status.keyring_shadowed:
            self._message.set(
                f"Saved {service}, but {status.env_var} is set and still wins. "
                "Clear that variable for the stored key to take effect."
            )
        else:
            self._message.set(f"Saved {service} to the credential store.")

    def _delete(self) -> None:
        service = self._service.get()
        if not messagebox.askyesno(
            "Delete stored key",
            f"Remove the stored {service} key from the credential store?",
            parent=self,
        ):
            return
        removed = delete_stored_key(service)
        self.refresh()
        self._message.set(
            f"Deleted the stored {service} key."
            if removed
            else f"No stored {service} key to delete."
        )
