from __future__ import annotations

from decimal import Decimal

import pytest

from tools.pipeline.generation_contract import (
    GenerationContractError,
    GenerationReceipt,
    GenerationRequest,
    PaidGenerationPolicy,
)
from tools.pipeline.security import sanitize_for_logging


def valid_request() -> GenerationRequest:
    return GenerationRequest(
        provider="pixellab",
        endpoint="https://api.pixellab.ai/v2/create-character-8dir",
        model="pixel-lab-v2",
        prompt_sha256="a" * 64,
        parameters={"image_size": {"width": 32, "height": 32}},
        input_sha256=("b" * 64,),
    )


def test_default_policy_blocks_provider_construction_and_execution() -> None:
    policy = PaidGenerationPolicy()

    assert not policy.execute
    with pytest.raises(GenerationContractError):
        policy.require_execution("pixellab")


@pytest.mark.parametrize(
    "policy",
    [
        PaidGenerationPolicy(execute=True, provider_allowlist=("pixellab",)),
        PaidGenerationPolicy(
            execute=True,
            provider_allowlist=("pixellab",),
            max_call_usd=Decimal("1"),
        ),
        PaidGenerationPolicy(
            execute=True,
            provider_allowlist=("pixellab",),
            max_call_usd=Decimal("1"),
            max_session_usd=Decimal("1"),
        ),
    ],
)
def test_execution_requires_positive_budgets_and_explicit_output_root(policy) -> None:
    with pytest.raises(GenerationContractError):
        policy.require_execution("pixellab")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"provider": "", "endpoint": "https://example.invalid", "model": "model"},
        {"provider": "pixellab", "endpoint": "", "model": "model"},
        {"provider": "pixellab", "endpoint": "https://example.invalid", "model": ""},
    ],
)
def test_generation_requests_require_provider_endpoint_and_model(kwargs) -> None:
    with pytest.raises(GenerationContractError):
        GenerationRequest(
            **kwargs,
            prompt_sha256="a" * 64,
            parameters={},
            input_sha256=(),
        )


@pytest.mark.parametrize(
    "overrides",
    [
        {"observed_cost_usd": ""},
        {"request_id": ""},
        {"output_sha256": ("d" * 32,)},
    ],
)
def test_receipts_reject_missing_cost_identity_or_sha256(overrides) -> None:
    fields = {
        "provider": "pixellab",
        "endpoint": "https://api.pixellab.ai/v2/job-status/job_fixture_01",
        "api_version": "v2",
        "model": "pixel-lab-v2",
        "provider_route": "pixellab",
        "request_id": "request_fixture_01",
        "job_id": "job_fixture_01",
        "seed": 42,
        "observed_cost_usd": "0.01",
        "prompt_sha256": "a" * 64,
        "input_sha256": ("b" * 64,),
        "output_sha256": ("c" * 64,),
        "terms_url": "https://example.invalid/terms",
        "terms_checked_utc": "2026-08-01T00:00:00Z",
    }
    fields.update(overrides)
    with pytest.raises(GenerationContractError):
        GenerationReceipt(**fields)


def test_generation_request_carries_only_hashed_prompt_and_inputs() -> None:
    request = valid_request()
    assert request.prompt_sha256 == "a" * 64
    assert "prompt" not in request.to_sanitized_dict()


@pytest.mark.parametrize("field", ["endpoint", "terms_url"])
def test_receipts_reject_query_or_fragment_urls(field) -> None:
    fields = {
        "provider": "pixellab",
        "endpoint": "https://api.pixellab.ai/v2/job-status/job_fixture_01",
        "api_version": "v2",
        "model": "pixel-lab-v2",
        "provider_route": "pixellab",
        "request_id": "request_fixture_01",
        "observed_cost_usd": "0.01",
        "prompt_sha256": "a" * 64,
        "output_sha256": ("c" * 64,),
        "terms_url": "https://example.invalid/terms",
        "terms_checked_utc": "2026-08-01T00:00:00Z",
    }
    fields[field] += "?signature=secret-token#fragment"
    with pytest.raises(GenerationContractError, match="query or fragment"):
        GenerationReceipt(**fields)


def test_logging_strips_signed_urls_and_raw_image_payloads() -> None:
    sanitized = sanitize_for_logging(
        {
            "request_id": "safe-id",
            "signed_url": "https://example.invalid/private",
            "result": {"b64_json": "aGVsbG8="},
        }
    )
    assert sanitized == {
        "request_id": "safe-id",
        "signed_url": "***",
        "result": {"b64_json": "***"},
    }
