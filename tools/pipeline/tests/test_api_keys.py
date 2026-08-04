"""Coverage for layered API-key resolution.

Keys resolve runtime override -> environment variable -> OS keyring, so a
per-shell export can override the stored value and headless environments
with no keyring backend still work.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from configs import api_keys  # noqa: E402

# Captured before the autouse fixture stubs it out, so the one test that
# exercises the real keyring plumbing can still reach it.
_REAL_READ_KEYRING = api_keys._read_keyring


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    """Isolate each test from the real environment and credential store."""
    api_keys.clear_runtime_keys()
    for variable in api_keys.SERVICE_ENV_VARS.values():
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(api_keys, "_read_keyring", lambda service: "")
    yield
    api_keys.clear_runtime_keys()


def test_environment_variable_supplies_the_key(monkeypatch):
    monkeypatch.setenv("PIXELLAB_API_KEY", "env-value")
    assert api_keys.get_api_key("pixellab") == "env-value"


def test_keyring_supplies_the_key_when_the_environment_is_unset(monkeypatch):
    monkeypatch.setattr(
        api_keys, "_read_keyring",
        lambda service: "stored-value" if service == "pixellab" else "",
    )
    assert api_keys.get_api_key("pixellab") == "stored-value"


def test_environment_variable_overrides_the_keyring(monkeypatch):
    monkeypatch.setenv("PIXELLAB_API_KEY", "env-value")
    monkeypatch.setattr(api_keys, "_read_keyring", lambda service: "stored-value")
    assert api_keys.get_api_key("pixellab") == "env-value"


def test_runtime_override_beats_both(monkeypatch):
    monkeypatch.setenv("PIXELLAB_API_KEY", "env-value")
    monkeypatch.setattr(api_keys, "_read_keyring", lambda service: "stored-value")
    api_keys.set_api_key("pixellab", "runtime-value")
    assert api_keys.get_api_key("pixellab") == "runtime-value"


def test_lookup_is_live_rather_than_captured_at_import(monkeypatch):
    # The old implementation snapshotted os.environ at import time, so a key
    # exported after startup was invisible for the life of the process.
    assert api_keys.get_api_key("pixellab") == ""
    monkeypatch.setenv("PIXELLAB_API_KEY", "set-later")
    assert api_keys.get_api_key("pixellab") == "set-later"


def test_missing_key_resolves_to_empty_string():
    assert api_keys.get_api_key("pixellab") == ""


def test_unknown_service_resolves_to_empty_string():
    assert api_keys.get_api_key("no-such-service") == ""


def test_service_names_are_case_insensitive(monkeypatch):
    monkeypatch.setenv("PIXELLAB_API_KEY", "env-value")
    assert api_keys.get_api_key("PixelLab") == "env-value"


def test_blank_environment_value_falls_through_to_the_keyring(monkeypatch):
    # An exported-but-empty variable is a common shell accident; it must not
    # mask a perfectly good stored credential.
    monkeypatch.setenv("PIXELLAB_API_KEY", "   ")
    monkeypatch.setattr(api_keys, "_read_keyring", lambda service: "stored-value")
    assert api_keys.get_api_key("pixellab") == "stored-value"


def test_a_broken_keyring_backend_does_not_raise(monkeypatch):
    # Headless and CI machines often have no backend at all; that must
    # degrade to "no key", never crash the caller. Restore the real
    # _read_keyring so this exercises its error handling rather than the
    # fixture's stub, which would make the assertion vacuous.
    def explode(service):
        raise RuntimeError("no keyring backend available")

    monkeypatch.setattr(api_keys, "_read_keyring", _REAL_READ_KEYRING)
    monkeypatch.setattr(api_keys, "_read_keyring_raw", explode)
    assert _REAL_READ_KEYRING("pixellab") == ""
    assert api_keys.get_api_key("pixellab") == ""


def _status_for(service: str):
    return {row.service: row for row in api_keys.describe_sources()}[service]


def test_status_reports_unconfigured_services():
    row = _status_for("pixellab")
    assert row.source == "unset"
    assert row.configured is False
    assert row.keyring_shadowed is False
    assert row.env_var == "PIXELLAB_API_KEY"


def test_status_reports_an_environment_supplied_key(monkeypatch):
    monkeypatch.setenv("PIXELLAB_API_KEY", "env-value")
    row = _status_for("pixellab")
    assert row.source == "environment"
    assert row.configured is True
    assert row.keyring_shadowed is False


def test_status_reports_a_keyring_supplied_key(monkeypatch):
    monkeypatch.setattr(api_keys, "_read_keyring", lambda service: "stored-value")
    row = _status_for("pixellab")
    assert row.source == "keyring"
    assert row.configured is True
    assert row.keyring_shadowed is False


def test_status_flags_a_stored_key_shadowed_by_the_environment(monkeypatch):
    # The confusing failure mode: a key is saved, but a stale exported
    # variable keeps winning, so edits to the stored value do nothing.
    monkeypatch.setenv("PIXELLAB_API_KEY", "env-value")
    monkeypatch.setattr(api_keys, "_read_keyring", lambda service: "stored-value")
    row = _status_for("pixellab")
    assert row.source == "environment"
    assert row.keyring_shadowed is True


def test_status_flags_shadowing_by_a_runtime_override(monkeypatch):
    monkeypatch.setattr(api_keys, "_read_keyring", lambda service: "stored-value")
    api_keys.set_api_key("pixellab", "runtime-value")
    row = _status_for("pixellab")
    assert row.source == "runtime"
    assert row.keyring_shadowed is True


def test_status_never_exposes_key_values(monkeypatch):
    monkeypatch.setenv("PIXELLAB_API_KEY", "super-secret-value")
    monkeypatch.setattr(api_keys, "_read_keyring", lambda service: "also-secret")
    rendered = repr(api_keys.describe_sources())
    assert "super-secret-value" not in rendered
    assert "also-secret" not in rendered


def test_status_covers_every_known_service():
    assert {row.service for row in api_keys.describe_sources()} == set(
        api_keys.SERVICE_ENV_VARS
    )


def test_keyring_is_queried_with_a_stable_service_and_account(monkeypatch):
    seen = {}

    def capture(service_name, account):
        seen["service_name"] = service_name
        seen["account"] = account
        return "stored-value"

    monkeypatch.setattr(api_keys, "_keyring_get_password", capture)
    assert _REAL_READ_KEYRING("pixellab") == "stored-value"
    assert seen["service_name"] == api_keys.KEYRING_SERVICE
    assert seen["account"] == "pixellab"
