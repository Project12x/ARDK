"""Safe, provider-neutral contracts for opt-in paid image generation.

This module deliberately holds hashes and sanitized metadata, never prompts,
credentials, executable paths, raw images, or network clients.  Provider code
must call :meth:`PaidGenerationPolicy.require_execution` before it constructs a
transport or creates an output directory.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
from importlib import import_module
import json
import math
from pathlib import Path
import re
from typing import Any, Literal, Mapping, TypeAlias
from urllib.parse import urlsplit, urlunsplit


JSONScalar: TypeAlias = str | int | float | bool | None
JSONValue: TypeAlias = JSONScalar | list["JSONValue"] | dict[str, "JSONValue"]

GENERATION_RECEIPT_SCHEMA = "gamedev.generation-receipt.v1"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_SECRET_OR_PAYLOAD = (
    "authorization",
    "api_key",
    "apikey",
    "token",
    "secret",
    "password",
    "base64",
    "image_data",
    "image_bytes",
    "data_url",
)


class GenerationContractError(ValueError):
    """Raised before a proposal can spend credits, write output, or persist data."""


def _is_sha256(value: str) -> bool:
    return bool(_SHA256.fullmatch(value))


def _unsigned_https_identity(value: object, *, field: str, reject_query: bool) -> str:
    if not isinstance(value, str):
        raise GenerationContractError(f"{field} must be an HTTPS URL")
    parts = urlsplit(value)
    if (
        parts.scheme != "https"
        or not parts.netloc
        or parts.username is not None
        or parts.password is not None
    ):
        raise GenerationContractError(f"{field} must be an HTTPS URL")
    if reject_query and (parts.query or parts.fragment):
        raise GenerationContractError(f"{field} may not contain a query or fragment")
    return urlunsplit(("https", parts.netloc, parts.path, "", ""))


def sanitize_https_identity(value: object, *, field: str) -> str:
    """Retain only the non-secret origin-and-path identity of an HTTPS URL."""
    return _unsigned_https_identity(value, field=field, reject_query=False)


def _is_finite_json(value: JSONValue) -> bool:
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, (str, int, bool)) or value is None:
        return True
    if isinstance(value, list):
        return all(_is_finite_json(item) for item in value)
    if isinstance(value, dict):
        return all(
            isinstance(key, str)
            and not any(word in key.lower() for word in _SECRET_OR_PAYLOAD)
            and _is_finite_json(item)
            for key, item in value.items()
        )
    return False


def _validate_hashes(values: tuple[str, ...], *, field: str, allow_empty: bool = True) -> None:
    if not allow_empty and not values:
        raise GenerationContractError(f"{field} must not be empty")
    if len(values) > 64 or any(not _is_sha256(value) for value in values):
        raise GenerationContractError(f"{field} must contain at most 64 SHA-256 values")


@dataclass(frozen=True)
class PaidGenerationPolicy:
    execute: bool = False
    provider_allowlist: tuple[str, ...] = ()
    max_call_usd: Decimal = Decimal("0")
    max_session_usd: Decimal = Decimal("0")
    output_root: Path | None = None
    require_zdr: bool = True
    deny_data_collection: bool = True
    allow_fallbacks: bool = False

    def require_execution(self, provider: str) -> None:
        if not self.execute:
            raise GenerationContractError("paid generation requires explicit execute=True")
        if provider not in self.provider_allowlist:
            raise GenerationContractError("provider is not in the explicit allowlist")
        if self.max_call_usd <= 0 or self.max_session_usd <= 0:
            raise GenerationContractError("positive per-call and session cost ceilings are required")
        if self.output_root is None or not str(self.output_root).strip():
            raise GenerationContractError("an explicit output root is required")
        if not self.require_zdr or not self.deny_data_collection or self.allow_fallbacks:
            raise GenerationContractError("privacy and no-fallback safeguards may not be relaxed")


@dataclass(frozen=True)
class GenerationRequest:
    provider: str
    endpoint: str
    model: str
    prompt_sha256: str
    parameters: Mapping[str, JSONValue]
    input_sha256: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.provider.strip() or not self.endpoint.strip() or not self.model.strip():
            raise GenerationContractError("provider, endpoint, and model must be non-empty")
        _unsigned_https_identity(self.endpoint, field="generation endpoint", reject_query=True)
        if not _is_sha256(self.prompt_sha256):
            raise GenerationContractError("prompts must be represented by SHA-256 only")
        _validate_hashes(self.input_sha256, field="input_sha256")
        if len(self.parameters) > 32 or not _is_finite_json(dict(self.parameters)):
            raise GenerationContractError("parameters must be bounded, finite, and sanitized JSON")

    def to_sanitized_dict(self) -> dict[str, JSONValue]:
        return {
            "provider": self.provider,
            "endpoint": self.endpoint,
            "model": self.model,
            "prompt_sha256": self.prompt_sha256,
            "parameters": dict(self.parameters),
            "input_sha256": list(self.input_sha256),
        }


@dataclass(frozen=True)
class GenerationReceipt:
    schema: Literal["gamedev.generation-receipt.v1"] = GENERATION_RECEIPT_SCHEMA
    provider: str = ""
    endpoint: str = ""
    api_version: str = ""
    model: str = ""
    provider_route: str = ""
    request_id: str = ""
    job_id: str | None = None
    seed: int | None = None
    observed_cost_usd: str = ""
    prompt_sha256: str = ""
    input_sha256: tuple[str, ...] = ()
    output_sha256: tuple[str, ...] = ()
    terms_url: str = ""
    terms_checked_utc: str = ""

    def __post_init__(self) -> None:
        if self.schema != GENERATION_RECEIPT_SCHEMA:
            raise GenerationContractError("receipt must use the shared generation receipt schema")
        for field in ("provider", "endpoint", "api_version", "model", "provider_route", "request_id", "terms_url", "terms_checked_utc"):
            if not getattr(self, field).strip():
                raise GenerationContractError(f"receipt field {field} is required")
        _unsigned_https_identity(self.endpoint, field="receipt endpoint", reject_query=True)
        _unsigned_https_identity(self.terms_url, field="receipt terms URL", reject_query=True)
        if self.job_id is not None and not self.job_id.strip():
            raise GenerationContractError("job_id must be non-empty when present")
        if not _is_sha256(self.prompt_sha256):
            raise GenerationContractError("receipt prompt identity must be SHA-256")
        _validate_hashes(self.input_sha256, field="input_sha256")
        _validate_hashes(self.output_sha256, field="output_sha256", allow_empty=False)
        try:
            cost = Decimal(self.observed_cost_usd)
        except (InvalidOperation, ValueError) as error:
            raise GenerationContractError("receipt requires an observed decimal cost") from error
        if not self.observed_cost_usd.strip() or cost < 0:
            raise GenerationContractError("receipt requires a non-negative observed cost")

    def canonical_bytes(self) -> bytes:
        body: dict[str, JSONValue] = {
            "schema": self.schema,
            "provider": self.provider,
            "endpoint": self.endpoint,
            "api_version": self.api_version,
            "model": self.model,
            "provider_route": self.provider_route,
            "request_id": self.request_id,
            "job_id": self.job_id,
            "seed": self.seed,
            "observed_cost_usd": self.observed_cost_usd,
            "prompt_sha256": self.prompt_sha256,
            "input_sha256": list(self.input_sha256),
            "output_sha256": list(self.output_sha256),
            "terms_url": self.terms_url,
            "terms_checked_utc": self.terms_checked_utc,
        }
        return json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")


def prompt_hash(prompt: str) -> str:
    if not prompt or len(prompt) > 8_192:
        raise GenerationContractError("prompt must be present and bounded before hashing")
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def _load_visual_toolchain():
    """Load the optional shared package only at the opt-in generation seam."""
    try:
        shared = import_module("visual_toolchain")
        schemas = import_module("visual_toolchain.schemas")
    except ImportError as error:
        raise GenerationContractError(
            "visual-toolchain must be installed from the commit in VISUAL_TOOLCHAIN_PIN.txt"
        ) from error
    return shared.tool_identity, schemas.load_schema


def require_visual_toolchain_pin(pin_path: Path) -> str:
    try:
        pin = pin_path.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise GenerationContractError("visual-toolchain pin file is required") from error
    if not _COMMIT.fullmatch(pin):
        raise GenerationContractError("visual-toolchain pin must be one lowercase 40-character commit")
    identity_loader, schema_loader = _load_visual_toolchain()
    identity = identity_loader()
    if not identity.is_pinned or identity.source_commit != pin:
        raise GenerationContractError("installed visual-toolchain does not match the exact committed pin")
    if b"gamedev.generation-receipt.v1" not in schema_loader("generation-receipt.v1.json"):
        raise GenerationContractError("installed visual-toolchain is missing the shared receipt schema")
    return pin


__all__ = [
    "GENERATION_RECEIPT_SCHEMA",
    "GenerationContractError",
    "GenerationReceipt",
    "GenerationRequest",
    "JSONValue",
    "PaidGenerationPolicy",
    "prompt_hash",
    "require_visual_toolchain_pin",
    "sanitize_https_identity",
]
