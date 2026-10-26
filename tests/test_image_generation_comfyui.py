"""Deterministic tests for the ComfyUI provider using a fake HTTP
transport. No network access occurs in these tests.
"""

import json
from urllib.error import HTTPError, URLError

import pytest

from app.image_generation import (
    ComfyUIConfig,
    ComfyUIProvider,
    DEFAULT_NEGATIVE_PROMPT,
    ImageContractError,
    ImageRequest,
    ImageSize,
)


ENDPOINT = "http://192.168.1.114:8188"


class FakeTransport:
    """Scripted transport: each call pops the next scripted outcome.

    An outcome is either (status, body_bytes) or an exception
    instance to raise.
    """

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


def make_provider(transport=None, **config_kwargs):
    config_kwargs.setdefault("endpoint", ENDPOINT)
    return ComfyUIProvider(
        ComfyUIConfig(**config_kwargs),
        transport=transport or FakeTransport(),
    )


def make_request(**overrides):
    values = {
        "companion_id": "test-companion",
        "prompt": "a quiet morning by the window",
        "size": ImageSize(768, 1344),
    }
    values.update(overrides)
    return ImageRequest(**values)


def http_error(code, body):
    return HTTPError(
        ENDPOINT,
        code,
        "error",
        {},
        __import__("io").BytesIO(json.dumps(body).encode("utf-8")),
    )


# --- configuration ------------------------------------------------------


def test_config_requires_declared_http_endpoint():
    ComfyUIConfig(ENDPOINT)

    for bad in ("", "  ", "ftp://x", "192.168.1.114:8188"):
        with pytest.raises(ImageContractError):
            ComfyUIConfig(bad)


def test_config_rejects_bad_sampler_values():
    with pytest.raises(ImageContractError):
        ComfyUIConfig(ENDPOINT, steps=0)

    with pytest.raises(ImageContractError):
        ComfyUIConfig(ENDPOINT, cfg=0)

    with pytest.raises(ImageContractError):
        ComfyUIConfig(ENDPOINT, checkpoint=" ")


def test_capabilities_declare_sizes_and_no_reference_support():
    provider = make_provider()
    capabilities = provider.capabilities

    assert capabilities.provider_id == "comfyui"
    assert capabilities.endpoint == ENDPOINT
    assert ImageSize(768, 1344) in capabilities.supported_sizes
    assert ImageSize(1024, 1024) in capabilities.supported_sizes
    assert ImageSize(1024, 768) in capabilities.supported_sizes
    assert capabilities.supports_reference_images is False


# --- workflow template ----------------------------------------------------


def test_build_workflow_uses_request_and_config_values():
    provider = make_provider()
    request = make_request(seed=4404)

    workflow = provider.build_workflow(request, 4404)

    assert workflow["1"]["inputs"]["ckpt_name"] == (
        "juggernautXL_ragnarok.safetensors"
    )
    assert workflow["2"]["inputs"]["text"] == request.prompt
    assert workflow["3"]["inputs"]["text"] == DEFAULT_NEGATIVE_PROMPT
    assert workflow["4"]["inputs"]["width"] == 768
    assert workflow["4"]["inputs"]["height"] == 1344
    assert workflow["5"]["inputs"]["seed"] == 4404
    assert workflow["5"]["inputs"]["steps"] == 35
    assert workflow["5"]["inputs"]["cfg"] == 6.0
    assert workflow["5"]["inputs"]["sampler_name"] == "dpmpp_2m"
    assert workflow["7"]["class_type"] == "SaveImage"
    assert workflow["7"]["inputs"]["filename_prefix"] == (
        "companion/test-companion"
    )


def test_build_workflow_negative_prompt_override():
    provider = make_provider()
    request = make_request(negative_prompt="custom negative")

    workflow = provider.build_workflow(request, 1)

    assert workflow["3"]["inputs"]["text"] == "custom negative"


def test_request_negative_prompt_validation():
    make_request(negative_prompt="custom negative")

    with pytest.raises(ImageContractError):
        make_request(negative_prompt="   ")

    with pytest.raises(ImageContractError):
        make_request(negative_prompt=5)


# --- submit ---------------------------------------------------------------


def test_submit_success_returns_queued_job():
    transport = FakeTransport()
    transport.post_outcomes.append(
        (200, json.dumps({"prompt_id": "prompt-1"}).encode())
    )
    provider = make_provider(transport)

    job = provider.submit(make_request(seed=7))

    assert job.state == "queued"
    assert job.job_id == "prompt-1"
    assert provider.seed_used("prompt-1") == 7

    method, url, payload = transport.calls[0]
    assert url == f"{ENDPOINT}/prompt"
    assert payload["prompt"]["5"]["inputs"]["seed"] == 7


def test_submit_generates_seed_when_not_requested():
    transport = FakeTransport()
    transport.post_outcomes.append(
        (200, json.dumps({"prompt_id": "prompt-2"}).encode())
    )
    provider = make_provider(transport)

    job = provider.submit(make_request())

    assert job.state == "queued"
    seed = provider.seed_used(job.job_id)
    assert isinstance(seed, int)
    assert seed >= 0


def test_submit_unreachable_endpoint_is_provider_unreachable():
    transport = FakeTransport()
    transport.post_outcomes.append(URLError("connection refused"))
    provider = make_provider(transport)

    job = provider.submit(make_request())

    assert job.state == "failed"
    assert job.error_code == "provider_unreachable"


def test_submit_http_error_maps_missing_model():
    transport = FakeTransport()
    transport.post_outcomes.append(
        http_error(400, {"error": "Checkpoint not found: missing.safetensors"})
    )
    provider = make_provider(transport)

    job = provider.submit(make_request())

    assert job.state == "failed"
    assert job.error_code == "model_not_loaded"


def test_submit_http_error_generic_is_invalid_request():
    transport = FakeTransport()
    transport.post_outcomes.append(http_error(400, {"error": "bad prompt"}))
    provider = make_provider(transport)

    job = provider.submit(make_request())

    assert job.state == "failed"
    assert job.error_code == "invalid_request"


def test_submit_200_without_prompt_id_is_invalid_request():
    transport = FakeTransport()
    transport.post_outcomes.append((200, b"{}"))
    provider = make_provider(transport)

    job = provider.submit(make_request())

    assert job.state == "failed"
    assert job.error_code == "invalid_request"


def test_submit_node_errors_fail_closed():
    transport = FakeTransport()
    transport.post_outcomes.append(
        (
            200,
            json.dumps(
                {
                    "prompt_id": "prompt-3",
                    "node_errors": {"5": {"errors": ["bad"]}},
                }
            ).encode(),
        )
    )
    provider = make_provider(transport)

    job = provider.submit(make_request())

    assert job.state == "failed"
    assert job.error_code == "invalid_request"


def test_submit_rejects_reference_images_before_network():
    transport = FakeTransport()
    provider = make_provider(transport)

    with pytest.raises(ImageContractError, match="reference"):
        provider.submit(make_request(reference_images=("artifact-1",)))

    assert transport.calls == []


def test_submit_rejects_unsupported_size_before_network():
    transport = FakeTransport()
    provider = make_provider(transport)

    with pytest.raises(ImageContractError, match="size"):
        provider.submit(make_request(size=ImageSize(512, 512)))

    assert transport.calls == []


# --- poll ------------------------------------------------------------------


def make_queued_job(provider=None, transport=None):
    if transport is None:
        transport = FakeTransport()
    if provider is None:
        provider = make_provider(transport)
    transport.post_outcomes.append(
        (200, json.dumps({"prompt_id": "prompt-1"}).encode())
    )
    return provider, provider.submit(make_request())


def completed_history(prompt_id="prompt-1"):
    return {
        prompt_id: {
            "status": {"status_str": "success", "completed": True},
            "outputs": {
                "7": {
                    "images": [
                        {
                            "filename": (
                                "companion/test-companion_0001_.png"
                            ),
                            "subfolder": "",
                            "type": "output",
                        }
                    ]
                }
            },
        }
    }


def test_poll_unknown_history_is_running():
    provider, job = make_queued_job()
    provider._transport.get_outcomes.append((200, b"{}"))

    polled = provider.poll(job)

    assert polled.state == "running"


def test_poll_completed_history_returns_completed_job():
    provider, job = make_queued_job()
    provider._transport.get_outcomes.append(
        (200, json.dumps(completed_history()).encode())
    )

    polled = provider.poll(job)

    assert polled.state == "completed"
    assert polled.artifact_id == "prompt-1"


def test_poll_error_history_maps_model_not_loaded():
    provider, job = make_queued_job()
    provider._transport.get_outcomes.append(
        (
            200,
            json.dumps(
                {
                    "prompt-1": {
                        "status": {
                            "status_str": "error",
                            "messages": [
                                [
                                    "execution_error",
                                    {
                                        "exception_message": (
                                            "Checkpoint not found: x"
                                        )
                                    },
                                ]
                            ],
                        },
                        "outputs": {},
                    }
                }
            ).encode(),
        )
    )

    polled = provider.poll(job)

    assert polled.state == "failed"
    assert polled.error_code == "model_not_loaded"


def test_poll_error_history_generic_is_generation_failed():
    provider, job = make_queued_job()
    provider._transport.get_outcomes.append(
        (
            200,
            json.dumps(
                {
                    "prompt-1": {
                        "status": {
                            "status_str": "error",
                            "messages": [["execution_error", {"x": 1}]],
                        },
                        "outputs": {},
                    }
                }
            ).encode(),
        )
    )

    polled = provider.poll(job)

    assert polled.state == "failed"
    assert polled.error_code == "generation_failed"


def test_poll_success_history_without_image_fails_closed():
    provider, job = make_queued_job()
    provider._transport.get_outcomes.append(
        (
            200,
            json.dumps(
                {
                    "prompt-1": {
                        "status": {"status_str": "success"},
                        "outputs": {},
                    }
                }
            ).encode(),
        )
    )

    polled = provider.poll(job)

    assert polled.state == "failed"
    assert polled.error_code == "generation_failed"


def test_poll_unreachable_is_provider_unreachable():
    provider, job = make_queued_job()
    provider._transport.get_outcomes.append(URLError("timeout"))

    polled = provider.poll(job)

    assert polled.state == "failed"
    assert polled.error_code == "provider_unreachable"


def test_poll_terminal_job_passes_through_without_network():
    provider, job = make_queued_job()
    transport = provider._transport

    from app.image_generation import ImageJob

    terminal = ImageJob(
        job_id=job.job_id,
        request=job.request,
        provider_id="comfyui",
        state="failed",
        error_code="timeout",
    )

    assert provider.poll(terminal) is terminal
    assert not [call for call in transport.calls if call[0] == "GET"]


# --- fetch_image -------------------------------------------------------------


def test_fetch_image_returns_bytes_after_completion():
    provider, job = make_queued_job()
    provider._transport.get_outcomes.append(
        (200, json.dumps(completed_history()).encode())
    )
    completed = provider.poll(job)

    png = b"\x89PNG\r\n\x1a\n" + b"image-bytes"
    provider._transport.get_outcomes.append((200, png))

    data, image_ref = provider.fetch_image(completed)

    assert data == png
    assert image_ref["filename"] == (
        "companion/test-companion_0001_.png"
    )

    method, url, _ = provider._transport.calls[-1]
    assert url.startswith(f"{ENDPOINT}/view?filename=")
    assert "type=output" in url


def test_fetch_image_requires_completed_job():
    provider, job = make_queued_job()

    with pytest.raises(ImageContractError):
        provider.fetch_image(job)


def test_fetch_image_missing_reference_fails_closed():
    provider, job = make_queued_job()

    from app.image_generation import ImageJob

    completed = ImageJob(
        job_id="unknown-job",
        request=job.request,
        provider_id="comfyui",
        state="completed",
        artifact_id="unknown-job",
    )

    with pytest.raises(ImageContractError):
        provider.fetch_image(completed)


def test_fetch_image_network_error_raises_contract_error():
    provider, job = make_queued_job()
    provider._transport.get_outcomes.append(
        (200, json.dumps(completed_history()).encode())
    )
    completed = provider.poll(job)
    provider._transport.get_outcomes.append(URLError("gone"))

    with pytest.raises(ImageContractError):
        provider.fetch_image(completed)
