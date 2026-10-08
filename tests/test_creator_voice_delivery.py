import pytest

from app.creator.voice_delivery import (
    CreatorVoiceDeliveryAttempt,
    CreatorVoiceDeliveryState,
    CreatorVoiceDeliveryStatus,
    mark_voice_delivery_interrupted,
)


def test_delivery_attempt_normalizes_provider_identity():
    attempt = CreatorVoiceDeliveryAttempt(
        provider_id=" qwen ",
        attempt_number=3,
    )

    assert attempt.provider_id == "qwen"
    assert attempt.attempt_number == 3


@pytest.mark.parametrize(
    "attempt_number",
    (
        0,
        -1,
        True,
        1.5,
    ),
)
def test_delivery_attempt_requires_positive_integer(
    attempt_number,
):
    with pytest.raises(
        ValueError,
        match="positive integer",
    ):
        CreatorVoiceDeliveryAttempt(
            provider_id="qwen",
            attempt_number=attempt_number,
        )


def test_delivery_attempt_requires_provider():
    with pytest.raises(
        ValueError,
        match="provider_id",
    ):
        CreatorVoiceDeliveryAttempt(
            provider_id="   ",
            attempt_number=1,
        )


def test_delivery_defaults_to_not_started():
    state = CreatorVoiceDeliveryState()

    assert (
        state.status
        is CreatorVoiceDeliveryStatus
        .NOT_STARTED
    )

    assert state.attempt_number == 0
    assert state.provider_id is None
    assert state.operation_id is None
    assert state.voice_id is None
    assert state.error_message is None
    assert state.started is False
    assert state.retryable is False
    assert state.ready is False


def test_provisioning_identifies_provider_and_attempt():
    state = (
        CreatorVoiceDeliveryState
        .provisioning(
            " qwen ",
            operation_id="operation-2",
            attempt_number=2,
        )
    )

    assert (
        state.status
        is CreatorVoiceDeliveryStatus
        .PROVISIONING
    )

    assert state.provider_id == "qwen"
    assert state.attempt_number == 2
    assert state.operation_id == "operation-2"
    assert state.voice_id is None
    assert state.error_message is None


def test_ready_delivery_owns_provider_runtime_identity():
    state = (
        CreatorVoiceDeliveryState
        .provisioned(
            "qwen",
            "rowan-runtime-001",
            operation_id="operation-3",
            attempt_number=3,
        )
    )

    assert state.ready is True
    assert state.provider_id == "qwen"
    assert state.operation_id == "operation-3"
    assert (
        state.voice_id
        == "rowan-runtime-001"
    )

    for field_name in (
        "canonical_voice",
        "canonical_voice_id",
        "source_candidate_id",
        "source_provider_id",
        "source_kind",
        "audio_path",
        "reference_text",
    ):
        assert not hasattr(
            state,
            field_name,
        )


@pytest.mark.parametrize(
    "factory,status",
    (
        (
            lambda: (
                CreatorVoiceDeliveryState
                .interrupted(
                    "qwen",
                    operation_id="operation-1",
                    attempt_number=1,
                    error_message=(
                        "Request was interrupted."
                    ),
                )
            ),
            CreatorVoiceDeliveryStatus
            .INTERRUPTED,
        ),
        (
            lambda: (
                CreatorVoiceDeliveryState
                .failed(
                    "qwen",
                    operation_id="operation-1",
                    attempt_number=1,
                    error_message=(
                        "Provider unavailable."
                    ),
                )
            ),
            CreatorVoiceDeliveryStatus
            .FAILED,
        ),
    ),
)
def test_failed_and_interrupted_delivery_are_retryable(
    factory,
    status,
):
    state = factory()

    assert state.status is status
    assert state.retryable is True
    assert state.ready is False
    assert state.voice_id is None


def test_inflight_delivery_becomes_interrupted():
    inflight = (
        CreatorVoiceDeliveryState
        .provisioning(
            "qwen",
            operation_id="operation-4",
            attempt_number=4,
        )
    )

    restored = (
        mark_voice_delivery_interrupted(
            inflight
        )
    )

    assert (
        restored.status
        is CreatorVoiceDeliveryStatus
        .INTERRUPTED
    )

    assert restored.attempt_number == 4
    assert restored.provider_id == "qwen"
    assert restored.operation_id == "operation-4"

    assert (
        restored.error_message
        == (
            "Voice delivery provisioning "
            "was interrupted before completion."
        )
    )


def test_delivery_public_mapping_hides_operation_identity():
    state = (
        CreatorVoiceDeliveryState
        .provisioned(
            "qwen",
            "rowan-runtime-001",
            operation_id="operation-2",
            attempt_number=2,
        )
    )

    assert state.to_public_mapping() == {
        "status": "ready",
        "attempt_number": 2,
        "provider_id": "qwen",
        "voice_id": "rowan-runtime-001",
        "error_message": None,
    }

    assert (
        "operation_id"
        not in state.to_public_mapping()
    )


def test_delivery_mapping_round_trips_ready_state():
    state = (
        CreatorVoiceDeliveryState
        .provisioned(
            "qwen",
            "rowan-runtime-001",
            operation_id="operation-2",
            attempt_number=2,
        )
    )

    restored = (
        CreatorVoiceDeliveryState
        .from_mapping(
            state.to_mapping()
        )
    )

    assert restored == state


def test_started_delivery_requires_operation_identity():
    with pytest.raises(
        ValueError,
        match="operation_id",
    ):
        CreatorVoiceDeliveryState(
            status="provisioning",
            attempt_number=1,
            provider_id="qwen",
        )


def test_not_started_rejects_operation_identity():
    with pytest.raises(
        ValueError,
        match="not-started",
    ):
        CreatorVoiceDeliveryState(
            operation_id="operation-1",
        )


def test_not_started_rejects_provider_identity():
    with pytest.raises(
        ValueError,
        match="not-started",
    ):
        CreatorVoiceDeliveryState(
            provider_id="qwen",
        )


def test_provisioning_rejects_runtime_voice_id():
    with pytest.raises(
        ValueError,
        match="result data",
    ):
        CreatorVoiceDeliveryState(
            status="provisioning",
            attempt_number=1,
            provider_id="qwen",
            operation_id="operation-1",
            voice_id="too-early",
        )


def test_failed_delivery_requires_error():
    with pytest.raises(
        ValueError,
        match="error_message",
    ):
        CreatorVoiceDeliveryState(
            status="failed",
            attempt_number=1,
            provider_id="qwen",
            operation_id="operation-1",
        )


def test_ready_delivery_requires_runtime_voice_id():
    with pytest.raises(
        ValueError,
        match="voice_id",
    ):
        CreatorVoiceDeliveryState(
            status="ready",
            attempt_number=1,
            provider_id="qwen",
            operation_id="operation-1",
        )


def test_delivery_mapping_rejects_unknown_field():
    payload = (
        CreatorVoiceDeliveryState()
        .to_mapping()
    )

    payload[
        "canonical_voice_id"
    ] = "wrong-boundary"

    with pytest.raises(
        ValueError,
        match="unknown field",
    ):
        CreatorVoiceDeliveryState.from_mapping(
            payload
        )
