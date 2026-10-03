import pytest

from app.model_workload_estimator import (
    ModelWorkloadEstimate,
)


def test_model_workload_estimate_normalizes_text():
    estimate = ModelWorkloadEstimate(
        provider_id=" lmstudio ",
        endpoint_url=(
            " http://127.0.0.1:1234 "
        ),
        model_key=" model-a ",
        provider_resource_id=" path/a ",
        estimated_accelerator_memory_bytes=10,
        estimated_total_memory_bytes=20,
        source=" estimate-only ",
        confidence=" LOW ",
        notes=(
            " provider estimate ",
        ),
    )

    assert (
        estimate.provider_id
        == "lmstudio"
    )

    assert (
        estimate.endpoint_url
        == "http://127.0.0.1:1234"
    )

    assert (
        estimate.model_key
        == "model-a"
    )

    assert (
        estimate.provider_resource_id
        == "path/a"
    )

    assert estimate.confidence == "low"

    assert estimate.notes == (
        "provider estimate",
    )


def test_model_workload_estimate_allows_zero_accelerator_memory():
    estimate = ModelWorkloadEstimate(
        provider_id="lmstudio",
        endpoint_url="http://host:1234",
        model_key="model-a",
        provider_resource_id="path/a",
        estimated_accelerator_memory_bytes=0,
        estimated_total_memory_bytes=100,
        source="provider",
    )

    assert (
        estimate
        .estimated_accelerator_memory_bytes
        == 0
    )


@pytest.mark.parametrize(
    (
        "accelerator",
        "total",
        "error",
    ),
    (
        (
            -1,
            100,
            "must not be negative",
        ),
        (
            0,
            0,
            "must be positive",
        ),
        (
            101,
            100,
            "cannot exceed",
        ),
    ),
)
def test_model_workload_estimate_rejects_invalid_memory(
    accelerator,
    total,
    error,
):
    with pytest.raises(
        ValueError,
        match=error,
    ):
        ModelWorkloadEstimate(
            provider_id="lmstudio",
            endpoint_url=(
                "http://host:1234"
            ),
            model_key="model-a",
            provider_resource_id=(
                "path/a"
            ),
            estimated_accelerator_memory_bytes=(
                accelerator
            ),
            estimated_total_memory_bytes=(
                total
            ),
            source="provider",
        )


def test_model_workload_estimate_does_not_call_total_memory_ram():
    estimate = ModelWorkloadEstimate(
        provider_id="lmstudio",
        endpoint_url="http://host:1234",
        model_key="model-a",
        provider_resource_id="path/a",
        estimated_accelerator_memory_bytes=40,
        estimated_total_memory_bytes=100,
        source="provider",
    )

    fields = set(
        estimate.__dataclass_fields__
    )

    assert (
        "estimated_system_ram_bytes"
        not in fields
    )

    assert (
        "estimated_total_memory_bytes"
        in fields
    )
