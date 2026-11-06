from types import SimpleNamespace

import pytest

from app.llamacpp_model_workload_estimator import (
    LlamaCppModelWorkloadEstimator,
)
from app.model_workload_estimator import (
    ModelWorkloadEstimationUnavailable,
    ModelWorkloadEstimator,
)


MODEL_PATH = (
    "/home/user/.lmstudio/models/lmstudio-community/"
    "Qwen3.5-4B-GGUF/Qwen3.5-4B-Q4_K_M.gguf"
)

MIB = 1024 * 1024


def health_ok():
    return {"status": "ok"}


def props(n_ctx=8192):
    return {
        "default_generation_settings": {"n_ctx": n_ctx},
        "model_path": MODEL_PATH,
        "modalities": {"vision": False},
        "build_info": "b12110-cd959bae9",
    }


def models():
    return {
        "object": "list",
        "data": [
            {
                "id": "qwen3.5-4b",
                "object": "model",
                "meta": {
                    "n_ctx": 8192,
                    "n_ctx_train": 262144,
                    "n_params": 4205751296,
                    "size": 2696546304,
                    "ftype": "Q4_K - Medium",
                },
            }
        ],
    }


class FakeHttp:
    def __init__(self, responses):
        self.responses = responses

    def __call__(self, url, timeout):
        for marker, value in self.responses:
            if url.endswith(marker):
                if isinstance(value, Exception):
                    raise value
                return value
        raise AssertionError(f"unexpected URL {url}")


def selection(
    *,
    provider_id="llamacpp",
    endpoint_url="http://127.0.0.1:9931",
    model_key="qwen3.5-4b",
):
    return SimpleNamespace(
        provider_id=provider_id,
        endpoint_url=endpoint_url,
        model_key=model_key,
    )


def make_estimator(responses=None, **kwargs):
    if responses is None:
        responses = [
            ("/health", health_ok()),
            ("/props", props()),
            ("/v1/models", models()),
        ]
    return LlamaCppModelWorkloadEstimator(
        http_get=FakeHttp(responses),
        **kwargs,
    )


def test_satisfies_protocol():
    assert isinstance(
        make_estimator(),
        ModelWorkloadEstimator,
    )


def test_estimate_matches_measured_dell_run():
    """
    The estimate must reproduce the measured 3228 MiB from the Dell
    calibration run (Qwen3.5-4B Q4_K_M, -c 8192 -ngl 99) within 2%.
    """

    estimate = make_estimator().estimate(
        selection()
    )

    measured_mib = 3228
    estimated_mib = (
        estimate.estimated_accelerator_memory_bytes
        / MIB
    )

    assert abs(
        estimated_mib - measured_mib
    ) / measured_mib < 0.02

    assert estimate.provider_id == "llamacpp"
    assert estimate.model_key == "qwen3.5-4b"
    assert (
        estimate.provider_resource_id == MODEL_PATH
    )
    assert estimate.source == (
        "endpoint-metadata+measured-slope"
    )
    assert (
        estimate.estimated_total_memory_bytes
        > estimate.estimated_accelerator_memory_bytes
    )
    assert estimate.notes


def test_estimate_grows_with_context():
    estimator = make_estimator()

    small = estimator.estimate(selection())

    large_http = FakeHttp(
        [
            ("/health", health_ok()),
            ("/props", props(n_ctx=16384)),
            ("/v1/models", models()),
        ]
    )
    large = LlamaCppModelWorkloadEstimator(
        http_get=large_http,
    ).estimate(selection())

    delta = (
        large.estimated_accelerator_memory_bytes
        - small.estimated_accelerator_memory_bytes
    )

    # 8k extra tokens at ~33 MiB/1k -> ~264 MiB
    assert abs(delta / MIB - 264) < 20


def test_wrong_provider_rejected():
    with pytest.raises(
        ModelWorkloadEstimationUnavailable,
        match="provider_id",
    ):
        make_estimator().estimate(
            selection(provider_id="lmstudio")
        )


def test_missing_endpoint_rejected():
    with pytest.raises(
        ModelWorkloadEstimationUnavailable,
        match="endpoint_url",
    ):
        make_estimator().estimate(
            selection(endpoint_url=None)
        )


def test_model_mismatch_fails_closed():
    with pytest.raises(
        ModelWorkloadEstimationUnavailable,
        match="not the selected model",
    ):
        make_estimator().estimate(
            selection(model_key="some-other-model")
        )


def test_discovery_failure_maps_to_unavailable():
    estimator = make_estimator(
        responses=[("/health", ConnectionError("refused"))]
    )

    with pytest.raises(
        ModelWorkloadEstimationUnavailable,
        match="discovery error",
    ):
        estimator.estimate(selection())


def test_calibration_overrides_validate():
    with pytest.raises(ValueError):
        LlamaCppModelWorkloadEstimator(
            http_get=FakeHttp([]),
            kv_slope_bytes_per_1k_tokens=-1,
        )

    with pytest.raises(TypeError):
        LlamaCppModelWorkloadEstimator(
            http_get="not-callable",
        )
