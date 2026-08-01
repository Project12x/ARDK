from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path

import pytest

from tools.pipeline.ai_providers.pixellab import PixelLabV2Provider
from tools.pipeline.ai_providers import pixellab as pixellab_module
from tools.pipeline.generation_contract import GenerationContractError, PaidGenerationPolicy


FIXTURE = Path(__file__).parent / "fixtures" / "pixellab_v2_completed.json"


def test_completed_pixellab_v2_fixture_replays_without_network() -> None:
    completed = PixelLabV2Provider.parse_completed_job(json.loads(FIXTURE.read_text(encoding="utf-8")))

    assert completed.job_id == "job_fixture_01"
    assert completed.status == "completed"
    assert completed.result_url.endswith("job_fixture_01.zip")
    assert completed.request_id == "request_fixture_01"


def test_completed_pixellab_strips_signed_query_and_fragment_from_result_identity() -> None:
    completed = PixelLabV2Provider.parse_completed_job(
        {
            "job_id": "job_fixture_02",
            "status": "completed",
            "progress": 100,
            "result_url": "https://api.pixellab.ai/result.zip?X-Amz-Signature=secret-token#fragment",
            "request_id": "request_fixture_02",
            "seed": 43,
            "cost_usd": "0.01",
        }
    )

    assert completed.result_url == "https://api.pixellab.ai/result.zip"


def test_default_policy_fails_before_pixellab_http_request_construction() -> None:
    provider = PixelLabV2Provider()
    called = False

    def transport_factory(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("transport must not be constructed")

    with pytest.raises(GenerationContractError):
        provider.build_character_request(
            description="retro-modern current bearer",
            policy=PaidGenerationPolicy(),
            transport_factory=transport_factory,
        )
    assert not called


def test_pixellab_status_endpoint_matches_the_current_v2_contract() -> None:
    assert PixelLabV2Provider.status_endpoint("job_fixture_01") == (
        "https://api.pixellab.ai/v2/job-status/job_fixture_01"
    )


def test_pixellab_request_refuses_a_mismatched_shared_visual_tool(monkeypatch) -> None:
    policy = PaidGenerationPolicy(
        execute=True,
        provider_allowlist=("pixellab",),
        max_call_usd=Decimal("1"),
        max_session_usd=Decimal("1"),
        output_root=Path("candidate-output"),
    )

    def reject_pin(_pin_path):
        raise GenerationContractError("shared visual-toolchain pin mismatch")

    monkeypatch.setattr(pixellab_module, "require_visual_toolchain_pin", reject_pin, raising=False)
    with pytest.raises(GenerationContractError, match="pin mismatch"):
        PixelLabV2Provider().build_character_request(
            description="retro-modern current bearer",
            policy=policy,
            transport_factory=lambda *args, **kwargs: (_ for _ in ()).throw(
                AssertionError("transport must not be constructed")
            ),
        )
