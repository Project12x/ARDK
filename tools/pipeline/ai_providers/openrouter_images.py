"""Fixture-first OpenRouter dedicated-images request contract."""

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
OPENROUTER_IMAGES_ENDPOINT = "https://openrouter.ai/api/v1/images"


@dataclass(frozen=True)
class OpenRouterCompletedImage:
    request_id: str
    model: str
    output_urls: tuple[str, ...]


class OpenRouterImageProvider:
    """Builds explicit private image routes only after a positive policy gate."""

    @staticmethod
    def parse_completed_response(payload: Mapping[str, Any]) -> OpenRouterCompletedImage:
        request_id = str(payload.get("id", ""))
        model = str(payload.get("model", ""))
        data = payload.get("data")
        if not request_id or not model or not isinstance(data, list) or not data:
            raise GenerationContractError("OpenRouter completed fixture is incomplete")
        urls: list[str] = []
        for item in data:
            if not isinstance(item, Mapping) or set(item) != {"url"}:
                raise GenerationContractError("fixtures may retain URL identities but not raw image payloads")
            urls.append(sanitize_https_identity(item.get("url"), field="OpenRouter image URL"))
        return OpenRouterCompletedImage(request_id, model, tuple(urls))

    def build_image_request(
        self,
        *,
        prompt: str,
        model: str,
        policy: PaidGenerationPolicy,
        transport_factory: Callable[[str, Mapping[str, Any]], T],
        provider_routes: tuple[str, ...] = ("openai",),
    ) -> T:
        policy.require_execution("openrouter")
        require_visual_toolchain_pin(Path(__file__).resolve().parents[3] / "VISUAL_TOOLCHAIN_PIN.txt")
        if not prompt or len(prompt) > 8_192 or not model or not provider_routes:
            raise GenerationContractError("OpenRouter prompt, model, and provider route are required")
        if any(not route or not route.replace("-", "").replace("_", "").isalnum() for route in provider_routes):
            raise GenerationContractError("OpenRouter provider routes must be simple slugs")
        body = {
            "model": model,
            "prompt": prompt,
            "provider": {
                "only": list(provider_routes),
                "allow_fallbacks": False,
                "require_parameters": True,
                "data_collection": "deny",
                "zdr": True,
            },
        }
        return transport_factory(OPENROUTER_IMAGES_ENDPOINT, body)


__all__ = ["OPENROUTER_IMAGES_ENDPOINT", "OpenRouterCompletedImage", "OpenRouterImageProvider"]
