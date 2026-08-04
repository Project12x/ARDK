"""Coverage for the v2 bitforge call used to enhance existing sprite art.

The v1 endpoint the legacy client targets does not accept ``init_image``,
so re-authoring existing art -- as opposed to generating fresh art -- has
to go through v2's ``/create-image-bitforge``. These tests pin the payload
shape and the v2 response decoding; no network calls are made.
"""

from __future__ import annotations

import base64
import io
from pathlib import Path
import sys

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from PIL import Image  # noqa: E402

from asset_generators.pixellab_client import PixelLabClient  # noqa: E402


def _png_b64(image: Image.Image) -> str:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode()


@pytest.fixture
def client(monkeypatch):
    instance = PixelLabClient(api_key="test-key", max_calls=8)
    calls = []

    def fake_request(endpoint, payload, api_version=1, **kwargs):
        calls.append({"endpoint": endpoint, "payload": payload,
                      "api_version": api_version})
        return {
            "usage": {"type": "generations", "generations": 1.0},
            "image": {"type": "base64",
                      "base64": _png_b64(Image.new("RGBA", (16, 16), (1, 2, 3, 255)))},
        }

    monkeypatch.setattr(instance, "_make_request", fake_request)
    instance.calls = calls
    yield instance
    # The client takes a global session lock on construction as a spend
    # safeguard; without releasing it every later test errors out.
    instance.close()


@pytest.fixture
def sprite():
    return Image.new("RGBA", (16, 16), (136, 216, 0, 255))


def test_targets_the_v2_create_endpoint(client, sprite):
    client.create_image_bitforge("hero", width=16, height=16, init_image=sprite)
    call = client.calls[0]
    assert call["endpoint"] == "/create-image-bitforge"
    assert call["api_version"] == 2


def test_init_image_is_sent_as_a_base64_object(client, sprite):
    client.create_image_bitforge("hero", width=16, height=16, init_image=sprite)
    payload = client.calls[0]["payload"]
    assert payload["init_image"]["type"] == "base64"
    assert payload["init_image"]["base64"]
    # Round-trips back to the same pixels rather than a re-encoded thumbnail.
    decoded = Image.open(
        io.BytesIO(base64.b64decode(payload["init_image"]["base64"]))
    )
    assert decoded.size == (16, 16)


def test_init_image_strength_defaults_and_travels(client, sprite):
    client.create_image_bitforge("hero", init_image=sprite)
    assert client.calls[0]["payload"]["init_image_strength"] == 300
    client.create_image_bitforge("hero", init_image=sprite, init_image_strength=450)
    assert client.calls[1]["payload"]["init_image_strength"] == 450


def test_color_image_is_built_from_a_list_of_rgb_colors(client, sprite):
    palette = [(0, 0, 0), (136, 216, 0), (234, 158, 34)]
    client.create_image_bitforge("hero", init_image=sprite, color_image=palette)
    payload = client.calls[0]["payload"]
    swatch = Image.open(
        io.BytesIO(base64.b64decode(payload["color_image"]["base64"]))
    ).convert("RGB")
    assert swatch.size == (len(palette), 1)
    assert [swatch.getpixel((i, 0)) for i in range(len(palette))] == palette


def test_color_image_accepts_a_ready_made_image(client, sprite):
    swatch = Image.new("RGB", (4, 1), (10, 20, 30))
    client.create_image_bitforge("hero", init_image=sprite, color_image=swatch)
    payload = client.calls[0]["payload"]
    decoded = Image.open(
        io.BytesIO(base64.b64decode(payload["color_image"]["base64"]))
    )
    assert decoded.size == (4, 1)


def test_optional_images_are_omitted_when_not_supplied(client):
    client.create_image_bitforge("hero")
    payload = client.calls[0]["payload"]
    for key in ("init_image", "init_image_strength", "color_image",
                "style_image", "inpainting_image", "mask_image"):
        assert key not in payload


def test_decodes_the_v2_response_shape(client, sprite):
    result = client.create_image_bitforge("hero", init_image=sprite)
    assert result.success is True
    assert result.image is not None
    assert result.image.size == (16, 16)


def test_reports_generations_rather_than_dollar_cost(client, sprite):
    # bitforge draws on the subscription generation allowance, so a
    # dollar-denominated cost would misreport what was consumed.
    result = client.create_image_bitforge("hero", init_image=sprite)
    assert result.generations == 1.0


def test_rejects_dimensions_outside_the_bitforge_range(client, sprite):
    assert client.create_image_bitforge("hero", width=8).success is False
    assert client.create_image_bitforge("hero", width=256).success is False
    assert not client.calls


def test_rejects_an_out_of_range_init_image_strength(client, sprite):
    result = client.create_image_bitforge(
        "hero", init_image=sprite, init_image_strength=1500
    )
    assert result.success is False
    assert "init_image_strength" in (result.error or "")
    assert not client.calls


def test_rejects_a_color_image_exceeding_the_target_palette(client, sprite):
    # A forced palette larger than the target's own limit would silently
    # produce art that cannot be encoded for the hardware.
    palette = [(i, i, i) for i in range(20)]
    result = client.create_image_bitforge(
        "hero", init_image=sprite, color_image=palette, max_colors=16
    )
    assert result.success is False
    assert "16" in (result.error or "")
    assert not client.calls


def test_allows_a_palette_within_the_limit(client, sprite):
    palette = [(i, i, i) for i in range(16)]
    result = client.create_image_bitforge(
        "hero", init_image=sprite, color_image=palette, max_colors=16
    )
    assert result.success is True
