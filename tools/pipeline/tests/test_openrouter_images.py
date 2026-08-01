from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path

import pytest

from tools.pipeline.ai_providers.openrouter_images import OpenRouterImageProvider
from tools.pipeline.ai_providers import openrouter_images as openrouter_module
from tools.pipeline.generation_contract import GenerationContractError, PaidGenerationPolicy


FIXTURE = Path(__file__).parent / "fixtures" / "openrouter_image_completed.json"


def test_openrouter_completed_fixture_replays_without_image_payload() -> None:
    completed = OpenRouterImageProvider.parse_completed_response(
        json.loads(FIXTURE.read_text(encoding="utf-8"))
    )

    assert completed.request_id == "img_fixture_01"
    assert completed.model == "openai/gpt-image-1-mini"
    assert completed.output_urls == ("https://openrouter.ai/generated/img_fixture_01.png",)


def test_openrouter_completed_fixture_strips_signed_query_and_fragment() -> None:
    completed = OpenRouterImageProvider.parse_completed_response(
        {
            "id": "img_fixture_02",
            "model": "openai/gpt-image-1-mini",
            "data": [
                {"url": "https://openrouter.ai/generated/img.png?signature=secret-token#fragment"},
            ],
        }
    )

    assert completed.output_urls == ("https://openrouter.ai/generated/img.png",)


def test_default_policy_fails_before_openrouter_http_request_construction() -> None:
    provider = OpenRouterImageProvider()
    with pytest.raises(GenerationContractError):
        provider.build_image_request(
            prompt="retro-modern Current treaty sprite",
            model="openai/gpt-image-1-mini",
            policy=PaidGenerationPolicy(),
            transport_factory=lambda *args, **kwargs: (_ for _ in ()).throw(
                AssertionError("transport must not be constructed")
            ),
        )


def test_openrouter_request_disables_fallbacks_and_requests_privacy_controls() -> None:
    policy = PaidGenerationPolicy(
        execute=True,
        provider_allowlist=("openrouter",),
        max_call_usd=Decimal("1"),
        max_session_usd=Decimal("1"),
        output_root=Path("candidate-output"),
    )
    request = OpenRouterImageProvider().build_image_request(
        prompt="retro-modern Current treaty sprite",
        model="openai/gpt-image-1-mini",
        policy=policy,
        transport_factory=lambda endpoint, body: (endpoint, body),
    )
    endpoint, body = request
    assert endpoint == "https://openrouter.ai/api/v1/images"
    assert body["provider"] == {
        "only": ["openai"],
        "allow_fallbacks": False,
        "require_parameters": True,
        "data_collection": "deny",
        "zdr": True,
    }


def test_openrouter_request_refuses_a_mismatched_shared_visual_tool(monkeypatch) -> None:
    policy = PaidGenerationPolicy(
        execute=True,
        provider_allowlist=("openrouter",),
        max_call_usd=Decimal("1"),
        max_session_usd=Decimal("1"),
        output_root=Path("candidate-output"),
    )

    def reject_pin(_pin_path):
        raise GenerationContractError("shared visual-toolchain pin mismatch")

    monkeypatch.setattr(openrouter_module, "require_visual_toolchain_pin", reject_pin, raising=False)
    with pytest.raises(GenerationContractError, match="pin mismatch"):
        OpenRouterImageProvider().build_image_request(
            prompt="retro-modern Current treaty sprite",
            model="openai/gpt-image-1-mini",
            policy=policy,
            transport_factory=lambda *args, **kwargs: (_ for _ in ()).throw(
                AssertionError("transport must not be constructed")
            ),
        )
