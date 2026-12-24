"""Deterministic tests for the qwen-image-v1 workflow mode, the
caption-style prompt templates, and the shared PhotoService.

No network access occurs: the provider runs on the scripted fake
transport, and artifacts land in a tmp_path store root.
"""

import json
import time

import pytest

from app.image_generation import (
    ComfyUIConfig,
    ComfyUIProvider,
    ImageContractError,
    ImageRequest,
    ImageSize,
    QWEN_WORKFLOW_VERSION,
)
from app.image_generation.service import PhotoService, PhotoServiceError
from app.image_generation.templates import (
    HAIR_DEFAULT,
    MOONLIT_BACKLIT,
    PromptTemplateError,
    TRIGGER,
    compose_prompt,
)

ENDPOINT = "http://192.168.1.50:8189"

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class FakeTransport:
    def __init__(self):
        self.post_outcomes = []
        self.get_outcomes = []
        self.calls = []

    def post_json(self, url, payload):
        self.calls.append(("POST", url, payload))
        outcome = self.post_outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def get(self, url):
        self.calls.append(("GET", url, None))
        outcome = self.get_outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def qwen_config(**overrides):
    values = dict(
        endpoint=ENDPOINT,
        workflow_mode=QWEN_WORKFLOW_VERSION,
        unet="split_files/diffusion_models/qwen_image_fp8_e4m3fn.safetensors",
        clip="qwen_2.5_vl_7b_fp8_scaled.safetensors",
        vae="qwen_image_vae.safetensors",
        lora_name="vlnry_v5b_ship.safetensors",
        lora_strength=0.9,
        steps=25,
        cfg=3.1,
        sampler_name="euler",
        scheduler="simple",
    )
    values.update(overrides)
    return ComfyUIConfig(**values)


def make_request(**overrides):
    values = {
        "companion_id": "ava",
        "prompt": f"{TRIGGER}, portrait, facing forward",
        "size": ImageSize(1024, 1024),
    }
    values.update(overrides)
    return ImageRequest(**values)


# --- qwen configuration -------------------------------------------------


def test_qwen_mode_requires_unet_clip_vae():
    for missing in ("unet", "clip", "vae"):
        kwargs = {
            "endpoint": ENDPOINT,
            "workflow_mode": QWEN_WORKFLOW_VERSION,
            "unet": "u.safetensors",
            "clip": "c.safetensors",
            "vae": "v.safetensors",
        }
        kwargs[missing] = None
        with pytest.raises(ImageContractError):
            ComfyUIConfig(**kwargs)


def test_qwen_lora_strength_bounds():
    with pytest.raises(ImageContractError):
        qwen_config(lora_strength=2.5)
    with pytest.raises(ImageContractError):
        qwen_config(lora_strength="high")


# --- qwen graph shape ----------------------------------------------------


def test_qwen_graph_matches_validated_eval_graph():
    provider = ComfyUIProvider(qwen_config(), transport=FakeTransport())
    graph = provider.build_qwen_workflow(make_request(), 42)

    assert graph["1"]["class_type"] == "UNETLoader"
    assert graph["67"]["class_type"] == "ModelSamplingAuraFlow"
    assert graph["67"]["inputs"]["shift"] == 3.1
    assert graph["64"]["class_type"] == "CFGNorm"
    assert graph["61"]["inputs"]["type"] == "qwen_image"

    lora = graph["90"]
    assert lora["class_type"] == "LoraLoader"
    assert lora["inputs"]["strength_model"] == 0.9
    assert lora["inputs"]["strength_clip"] == 0.9

    sampler = graph["65"]["inputs"]
    assert sampler["model"] == ["90", 0]
    assert sampler["sampler_name"] == "euler"
    assert sampler["scheduler"] == "simple"
    assert sampler["cfg"] == 3.1
    assert sampler["steps"] == 25
    assert sampler["seed"] == 42

    # LoRA clip feeds the text encoders.
    assert graph["62"]["inputs"]["clip"] == ["90", 1]


def test_qwen_graph_without_lora_skips_lora_node():
    provider = ComfyUIProvider(
        qwen_config(lora_name=None), transport=FakeTransport()
    )
    graph = provider.build_qwen_workflow(make_request(), 7)
    assert "90" not in graph
    assert graph["65"]["inputs"]["model"] == ["64", 0]
    assert graph["62"]["inputs"]["clip"] == ["61", 0]


def test_qwen_model_name_is_unet():
    provider = ComfyUIProvider(qwen_config(), transport=FakeTransport())
    assert provider.model_name.endswith("qwen_image_fp8_e4m3fn.safetensors")
    assert provider.workflow_version == QWEN_WORKFLOW_VERSION


# --- templates -----------------------------------------------------------


def test_description_route_prefixes_trigger():
    prompt = compose_prompt(
        "close-up portrait, soft warm smile, grey hoodie, warm indoor light"
    )
    assert prompt.startswith(TRIGGER + ", ")
    assert "grey hoodie" in prompt


def test_description_route_keeps_existing_trigger():
    prompt = compose_prompt(f"{TRIGGER}, portrait, neutral")
    assert prompt == f"{TRIGGER}, portrait, neutral"


def test_slot_route_defaults_to_bun_persona():
    prompt = compose_prompt()
    assert prompt.startswith(TRIGGER)
    assert HAIR_DEFAULT in prompt
    assert "portrait" in prompt


def test_slot_route_order_is_caption_style():
    prompt = compose_prompt(
        shot="close-up portrait",
        expression="neutral expression",
        wardrobe="black sleeveless top",
        lighting="soft warm lighting",
    )
    parts = [p.strip() for p in prompt.split(",")]
    assert parts[0] == TRIGGER
    order = [
        parts.index("close-up portrait"),
        parts.index("facing forward"),
        parts.index("neutral expression"),
        parts.index(HAIR_DEFAULT),
        parts.index("black sleeveless top"),
        parts.index("soft warm lighting"),
    ]
    assert order == sorted(order)


def test_moonlit_wording_is_positive_physics():
    assert "out of frame" not in MOONLIT_BACKLIT
    assert "backlit by moonlight" in MOONLIT_BACKLIT


def test_oversized_slot_raises():
    with pytest.raises(PromptTemplateError):
        compose_prompt(wardrobe="x" * 200)
    with pytest.raises(PromptTemplateError):
        compose_prompt("d" * 500)


# --- service --------------------------------------------------------------


def completed_history(prompt_id):
    return json.dumps(
        {
            prompt_id: {
                "status": {"status_str": "success"},
                "outputs": {
                    "9": {
                        "images": [
                            {
                                "filename": "companion/ava_0001.png",
                                "subfolder": "",
                                "type": "output",
                            }
                        ]
                    }
                },
            }
        }
    ).encode("utf-8")


def make_service(tmp_path, transport):
    provider = ComfyUIProvider(qwen_config(), transport=transport)
    return PhotoService(
        provider,
        poll_interval=0.001,
        timeout=5.0,
        sleep=lambda _s: None,
        store_root=tmp_path,
    )


def test_service_happy_path_stores_artifact(tmp_path):
    transport = FakeTransport()
    transport.post_outcomes.append(
        (200, json.dumps({"prompt_id": "job-1", "node_errors": {}}).encode())
    )
    transport.get_outcomes.append((200, json.dumps({}).encode()))
    transport.get_outcomes.append((200, completed_history("job-1")))
    transport.get_outcomes.append((200, PNG_BYTES))

    service = make_service(tmp_path, transport)
    result = service.request_photo(
        "ava", description="portrait, soft warm smile", seed=123
    )

    assert result["ok"] is True
    assert result["seed"] == 123
    assert result["prompt"].startswith(TRIGGER)
    assert result["artifact"]["format"] == "png"

    stored = list((tmp_path / "images").glob("*.png"))
    assert len(stored) == 1

    # The submitted graph is the qwen graph with the LoRA node.
    submit_call = transport.calls[0]
    graph = submit_call[2]["prompt"]
    assert graph["90"]["inputs"]["strength_model"] == 0.9


def test_service_reports_unreachable(tmp_path):
    from urllib.error import URLError

    transport = FakeTransport()
    transport.post_outcomes.append(URLError("connection refused"))

    service = make_service(tmp_path, transport)
    result = service.request_photo("ava", description="portrait")

    assert result["ok"] is False
    assert result["error_code"] == "provider_unreachable"


def test_service_timeout(tmp_path):
    transport = FakeTransport()
    transport.post_outcomes.append(
        (200, json.dumps({"prompt_id": "job-2", "node_errors": {}}).encode())
    )
    # History never appears: poll keeps returning running.
    while len(transport.get_outcomes) < 50:
        transport.get_outcomes.append((200, json.dumps({}).encode()))

    provider = ComfyUIProvider(qwen_config(), transport=transport)
    service = PhotoService(
        provider,
        poll_interval=0.005,
        timeout=0.02,
        cold_timeout=0.02,
        sleep=time.sleep,
        store_root=tmp_path,
    )
    result = service.request_photo("ava", description="portrait")

    assert result["ok"] is False
    assert result["error_code"] == "timeout"


def test_service_rejects_bad_companion():
    service = PhotoService(
        ComfyUIProvider(qwen_config(), transport=FakeTransport()),
        sleep=lambda _s: None,
    )
    result = service.request_photo("   ", description="portrait")
    assert result["ok"] is False
    assert result["error_code"] == "invalid_request"


def test_service_requires_provider():
    with pytest.raises(PhotoServiceError):
        PhotoService(None)


class TestWarmColdBudget:
    """Milestone-12 punch: cold ComfyUI renders (~5 min model staging)
    must not be killed by the warm 180s budget, while warm renders keep
    the tight budget so real hangs fail fast."""

    def test_never_succeeded_is_cold(self):
        from app.image_generation import service as svc

        svc.reset_provider_warmth()
        provider = ComfyUIProvider(qwen_config(), transport=FakeTransport())
        service = PhotoService(
            provider,
            timeout=10.0,
            cold_timeout=420.0,
            sleep=lambda _s: None,
        )
        assert service._effective_budget(time.monotonic()) == 420.0

    def test_recent_success_is_warm(self):
        from app.image_generation import service as svc

        now = time.monotonic()
        svc.note_render_success(now=now)
        provider = ComfyUIProvider(qwen_config(), transport=FakeTransport())
        service = PhotoService(
            provider,
            timeout=10.0,
            cold_timeout=420.0,
            sleep=lambda _s: None,
        )
        assert service._effective_budget(now + 60.0) == 10.0

    def test_idle_beyond_window_is_cold(self):
        from app.image_generation import service as svc

        now = time.monotonic()
        svc.note_render_success(now=now)
        provider = ComfyUIProvider(qwen_config(), transport=FakeTransport())
        service = PhotoService(
            provider,
            timeout=10.0,
            cold_timeout=420.0,
            sleep=lambda _s: None,
        )
        idle = svc.COLD_AFTER_IDLE_SECONDS + 1.0
        assert service._effective_budget(now + idle) == 420.0
        svc.reset_provider_warmth()

    def test_cold_timeout_below_timeout_rejected(self):
        provider = ComfyUIProvider(qwen_config(), transport=FakeTransport())
        with pytest.raises(PhotoServiceError):
            PhotoService(provider, timeout=10.0, cold_timeout=5.0)
