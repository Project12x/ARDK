"""API key configuration for AI services.

Keys resolve in three layers, first hit wins:

1. A runtime override set by :func:`set_api_key` (process-local, not stored).
2. The service's environment variable, for per-shell overrides and CI.
3. The OS credential store via ``keyring`` -- Windows Credential Manager,
   macOS Keychain, or Secret Service on Linux.

The credential store is the preferred home for a developer machine: unlike
a ``.env`` file the secret never sits in the working tree, so it cannot be
committed by accident, swept into a backup, or read out of the repository
by tooling that has file access. It is not a defence against code running
as the same user, which can read the store just as easily.

Lookup is live on every call. An earlier version snapshotted ``os.environ``
at import time, which meant a key exported after the process started stayed
invisible for the life of that process.

Store a key (prompts without echoing, nothing is written to disk)::

    python tools/configs/api_keys.py store pixellab

Usage::

    from configs.api_keys import get_api_key
    key = get_api_key('pixellab')
"""

from __future__ import annotations

import os
from typing import NamedTuple

#: Environment variable consulted for each known service.
SERVICE_ENV_VARS = {
    "pollinations": "POLLINATIONS_API_KEY",
    "bfl": "BFL_API_KEY",
    "pixellab": "PIXELLAB_API_KEY",
}

#: Collection name used for every ARDK secret in the OS credential store;
#: the service name (e.g. "pixellab") is the account within it.
KEYRING_SERVICE = "ardk"

_RUNTIME_KEYS: dict[str, str] = {}


def _keyring_get_password(service_name: str, account: str) -> str | None:
    """Indirection point so tests can observe the keyring call."""
    import keyring

    return keyring.get_password(service_name, account)


def _read_keyring_raw(service: str) -> str:
    return _keyring_get_password(KEYRING_SERVICE, service) or ""


def _read_keyring(service: str) -> str:
    """Read a stored credential, treating any backend problem as absence.

    Machines without a credential store -- CI images, bare containers --
    raise on import or lookup. That is a normal "no key here" condition,
    not an error worth propagating to a caller who still has the
    environment variable layer to fall back on.
    """
    try:
        return _read_keyring_raw(service)
    except Exception:
        return ""


def get_api_key(service: str) -> str:
    """Return the API key for a service, or an empty string if unset."""
    name = service.lower()

    runtime = _RUNTIME_KEYS.get(name, "")
    if runtime.strip():
        return runtime

    variable = SERVICE_ENV_VARS.get(name)
    if variable:
        from_env = os.environ.get(variable, "")
        if from_env.strip():
            return from_env
        stored = _read_keyring(name)
        if stored.strip():
            return stored

    return ""


def set_api_key(service: str, key: str) -> None:
    """Override a key for this process only; nothing is persisted."""
    _RUNTIME_KEYS[service.lower()] = key


def clear_runtime_keys() -> None:
    """Drop every runtime override, restoring environment/keyring lookup."""
    _RUNTIME_KEYS.clear()


def store_api_key(service: str, key: str) -> None:
    """Persist a key to the OS credential store."""
    import keyring

    keyring.set_password(KEYRING_SERVICE, service.lower(), key)


def delete_stored_key(service: str) -> bool:
    """Remove a stored credential. Returns False if there was none."""
    import keyring

    if not _read_keyring(service.lower()).strip():
        return False
    try:
        keyring.delete_password(KEYRING_SERVICE, service.lower())
    except Exception:
        return False
    return True


class KeyStatus(NamedTuple):
    """Where one service's key resolves from. Carries no key material."""

    service: str
    env_var: str
    source: str          # "runtime" | "environment" | "keyring" | "unset"
    configured: bool
    keyring_shadowed: bool


def describe_sources() -> list[KeyStatus]:
    """Report where each known service's key resolves from, without values.

    ``keyring_shadowed`` marks the confusing case where a credential is
    stored but a runtime override or exported variable outranks it, so
    editing the stored value appears to do nothing.
    """
    rows = []
    for name, variable in sorted(SERVICE_ENV_VARS.items()):
        has_runtime = bool(_RUNTIME_KEYS.get(name, "").strip())
        has_env = bool(os.environ.get(variable, "").strip())
        has_stored = bool(_read_keyring(name).strip())

        if has_runtime:
            source = "runtime"
        elif has_env:
            source = "environment"
        elif has_stored:
            source = "keyring"
        else:
            source = "unset"

        rows.append(KeyStatus(
            service=name,
            env_var=variable,
            source=source,
            configured=source != "unset",
            keyring_shadowed=has_stored and (has_runtime or has_env),
        ))
    return rows


# Deprecated: import-time snapshots kept so existing callers keep working.
# New code should call get_api_key(), which sees keys configured after
# import and consults the credential store.
POLLINATIONS_API_KEY = get_api_key("pollinations")
BFL_API_KEY = get_api_key("bfl")
PIXELLAB_API_KEY = get_api_key("pixellab")


def _main(argv: list[str] | None = None) -> int:
    import argparse
    import getpass

    parser = argparse.ArgumentParser(description="Manage ARDK API keys.")
    sub = parser.add_subparsers(dest="command", required=True)
    store = sub.add_parser("store", help="save a key to the OS credential store")
    store.add_argument("service", choices=sorted(SERVICE_ENV_VARS))
    sub.add_parser("status", help="show where each key resolves from")
    args = parser.parse_args(argv)

    if args.command == "status":
        for row in describe_sources():
            detail = {
                "runtime": "runtime override",
                "environment": f"environment ({row.env_var})",
                "keyring": f"keyring ({KEYRING_SERVICE}/{row.service})",
                "unset": "not configured",
            }[row.source]
            note = "  [stored key is shadowed]" if row.keyring_shadowed else ""
            print(f"{row.service:14} {detail}{note}")
        return 0

    # Read without echoing; the value is handed straight to the credential
    # store and never printed, logged, or written to the working tree.
    secret = getpass.getpass(f"Paste the {args.service} API key (input hidden): ")
    if not secret.strip():
        print("No key entered; nothing stored.")
        return 1
    store_api_key(args.service, secret.strip())
    print(f"Stored {args.service} in {KEYRING_SERVICE} credential store.")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
