"""Opt-in live smoke test against a real ComfyUI endpoint.

Skipped unless .testrun/live_comfy.json exists in the repository and
contains {"endpoint": "http://..."}. That file is written only when
the operator deliberately enables a live run, so the normal suite
never touches the network.

The test performs one full contract round trip: submit a small text-
to-image request, poll to completion, fetch the bytes, and store
them in a temporary gallery to prove the increment 1 + increment 2
seams work against the real service. Nothing is written to a real
companion gallery.
"""

from datetime import datetime, timezone
from pathlib import Path
import json
import time

import pytest

from app.image_generation import (
    ComfyUIConfig,
    ComfyUIProvider,
    CompanionGallery,
    ImageProvenance,
    ImageRequest,
    ImageSize,
)


LIVE_CONFIG_PATH = (
    Path(__file__).resolve().parents[1]
    / ".testrun"
    / "live_comfy.json"
)

POLL_INTERVAL_SECONDS = 3
POLL_DEADLINE_SECONDS = 240


def live_config():
    if not LIVE_CONFIG_PATH.exists():
        pytest.skip(
            "live ComfyUI smoke test disabled; write "
            ".testrun/live_comfy.json to enable"
        )

    payload = json.loads(LIVE_CONFIG_PATH.read_text(encoding="utf-8"))
    endpoint = payload.get("endpoint")

    if not endpoint:
        pytest.skip("live_comfy.json has no endpoint")

    return endpoint


def test_live_comfyui_round_trip(tmp_path):
    endpoint = live_config()

    provider = ComfyUIProvider(
        ComfyUIConfig(
            endpoint=endpoint,
            request_timeout=30.0,
        )
    )

    request = ImageRequest(
        companion_id="test-companion",
        prompt=(
            "a calm cinematic portrait of a woman with dark hair"
            " standing by a rain-streaked window at dusk, soft"
            " warm interior light, shallow depth of field"
        ),
        size=ImageSize(768, 1344),
        seed=4404,
    )

    job = provider.submit(request)

    assert job.state == "queued", (
        f"submit failed: {job.error_code}"
    )

    deadline = time.monotonic() + POLL_DEADLINE_SECONDS
    polled = job

    while polled.state in ("queued", "running"):
        if time.monotonic() > deadline:
            pytest.fail(
                f"live generation exceeded "
                f"{POLL_DEADLINE_SECONDS}s; last state "
                f"{polled.state}"
            )
        time.sleep(POLL_INTERVAL_SECONDS)
        polled = provider.poll(polled)

    assert polled.state == "completed", (
        f"generation failed: {polled.error_code}"
    )

    data, image_ref = provider.fetch_image(polled)

    assert len(data) > 10_000, "image bytes look too small"
    assert bytes(data[:8]) == b"\x89PNG\r\n\x1a\n", (
        "expected PNG bytes from ComfyUI SaveImage"
    )

    gallery = CompanionGallery(
        "test-companion",
        root=tmp_path,
    )

    record = gallery.store_image(
        data=data,
        width=request.size.width,
        height=request.size.height,
        provenance=ImageProvenance(
            provider_id=provider.provider_id,
            model=provider.model_name,
            workflow_version=provider.workflow_version,
            prompt=request.prompt,
            seed=provider.seed_used(polled.job_id),
            reference_images=(),
        ),
    )

    assert gallery.read_image_bytes(record.artifact_id) == data

    print(
        "LIVE SMOKE OK: "
        f"job={polled.job_id} "
        f"file={image_ref.get('filename')} "
        f"bytes={len(data)} "
        f"sha256={record.content_hash[:12]} "
        f"at {datetime.now(timezone.utc).isoformat()}"
    )
