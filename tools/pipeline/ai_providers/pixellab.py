"""Fixture-first PixelLab v2 request contract.

No network client is constructed at import or planning time. The current
official v2 asynchronous status route is `/job-status/{job_id}`.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, TypeVar

from ..generation_contract import (
    GenerationContractError,
    PaidGenerationPolicy,
    require_visual_toolchain_pin,
    sanitize_https_identity,
)


T = TypeVar("T")
PIXELLAB_V2 = "https://api.pixellab.ai/v2"


@dataclass(frozen=True)
class PixelLabCompletedJob:
    job_id: str
    status: str
    progress: int
    result_url: str
    request_id: str
    seed: int | None
    observed_cost_usd: str


class PixelLabV2Provider:
    """Builds explicit v2 requests only after a positive paid policy gate."""

    @staticmethod
    def status_endpoint(job_id: str) -> str:
        if not job_id or "/" in job_id or "\\" in job_id:
            raise GenerationContractError("PixelLab job IDs must be simple identifiers")
        return f"{PIXELLAB_V2}/job-status/{job_id}"

    @staticmethod
    def parse_completed_job(payload: Mapping[str, Any]) -> PixelLabCompletedJob:
        job_id = str(payload.get("job_id", ""))
        status = str(payload.get("status", ""))
        result_url = sanitize_https_identity(payload.get("result_url"), field="PixelLab result URL")
        request_id = str(payload.get("request_id", ""))
        if status != "completed" or not job_id or not request_id:
            raise GenerationContractError("PixelLab completed fixture is incomplete or unsafe")
        progress = payload.get("progress")
        if not isinstance(progress, int) or not 0 <= progress <= 100:
            raise GenerationContractError("PixelLab progress must be an integer percentage")
        seed = payload.get("seed")
        if seed is not None and not isinstance(seed, int):
            raise GenerationContractError("PixelLab seed must be an integer when present")
        cost = str(payload.get("cost_usd", ""))
        if not cost:
            raise GenerationContractError("PixelLab fixture must record observed cost")
        return PixelLabCompletedJob(job_id, status, progress, result_url, request_id, seed, cost)

    def build_character_request(
        self,
        *,
        description: str,
        policy: PaidGenerationPolicy,
        transport_factory: Callable[[str, Mapping[str, Any]], T],
    ) -> T:
        policy.require_execution("pixellab")
        require_visual_toolchain_pin(Path(__file__).resolve().parents[3] / "VISUAL_TOOLCHAIN_PIN.txt")
        if not description or len(description) > 8_192:
            raise GenerationContractError("PixelLab description must be present and bounded")
        return transport_factory(
            f"{PIXELLAB_V2}/create-character-8dir",
            {"description": description},
        )


__all__ = ["PIXELLAB_V2", "PixelLabCompletedJob", "PixelLabV2Provider"]
