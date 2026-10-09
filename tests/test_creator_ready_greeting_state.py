import pytest

from app.creator.ready_greeting_state import (
    CreatorReadyGreetingAttempt,
    CreatorReadyGreetingState,
    CreatorReadyGreetingStatus,
    mark_ready_greeting_interrupted,
)


def test_ready_greeting_state_starts_not_started():
    state = CreatorReadyGreetingState()

    assert (
        state.status
        is CreatorReadyGreetingStatus
        .NOT_STARTED
    )

    assert state.attempt_number == 0
    assert state.error_message is None
    assert state.started is False
    assert state.retryable is False
    assert state.ready is False


def test_ready_greeting_state_supports_failure_and_success():
    failed = (
        CreatorReadyGreetingState
        .failed(
            attempt_number=2,
            error_message=(
                "Creator Model unavailable."
            ),
        )
    )

    assert failed.retryable is True

    ready = (
        CreatorReadyGreetingState
        .succeeded(
            attempt_number=3
        )
    )

    assert ready.ready is True
    assert ready.retryable is False


def test_generating_ready_greeting_restores_interrupted():
    state = (
        CreatorReadyGreetingState
        .generating(
            attempt_number=3
        )
    )

    restored = (
        mark_ready_greeting_interrupted(
            state
        )
    )

    assert (
        restored.status
        is CreatorReadyGreetingStatus
        .INTERRUPTED
    )

    assert restored.attempt_number == 3

    assert (
        restored.error_message
        == (
            "Ready greeting generation "
            "was interrupted before completion."
        )
    )


def test_ready_greeting_state_round_trips_mapping():
    state = (
        CreatorReadyGreetingState
        .failed(
            attempt_number=4,
            error_message=(
                "Generation failed."
            ),
        )
    )

    assert (
        CreatorReadyGreetingState
        .from_mapping(
            state.to_mapping()
        )
        == state
    )


@pytest.mark.parametrize(
    "payload",
    (
        {
            "status": "not_started",
            "attempt_number": 1,
            "error_message": None,
        },
        {
            "status": "generating",
            "attempt_number": 0,
            "error_message": None,
        },
        {
            "status": "generating",
            "attempt_number": 1,
            "error_message": "wrong",
        },
        {
            "status": "failed",
            "attempt_number": 1,
            "error_message": None,
        },
        {
            "status": "ready",
            "attempt_number": 1,
            "error_message": "wrong",
        },
    ),
)
def test_ready_greeting_state_rejects_invalid_combinations(
    payload,
):
    with pytest.raises(
        ValueError
    ):
        CreatorReadyGreetingState(
            **payload
        )


def test_ready_greeting_state_mapping_is_strict():
    with pytest.raises(
        ValueError,
        match="unknown field",
    ):
        CreatorReadyGreetingState.from_mapping(
            {
                "status": "not_started",
                "attempt_number": 0,
                "error_message": None,
                "provider_id": "must-not-exist",
            }
        )


@pytest.mark.parametrize(
    "attempt_number",
    (
        0,
        -1,
        True,
    ),
)
def test_ready_greeting_attempt_requires_positive_integer(
    attempt_number,
):
    with pytest.raises(
        ValueError
    ):
        CreatorReadyGreetingAttempt(
            attempt_number=(
                attempt_number
            )
        )
