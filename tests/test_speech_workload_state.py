import pytest

from app.speech_workload_state import (
    NOT_RESIDENT,
    RESIDENT,
    UNKNOWN,
    SpeechWorkloadState,
)


def test_speech_workload_state_accepts_each_residency():
    for residency in (
        RESIDENT,
        NOT_RESIDENT,
        UNKNOWN,
    ):
        value = SpeechWorkloadState(
            workload_id="speech:test",
            residency=residency,
        )

        assert (
            value.residency
            == residency
        )


def test_speech_workload_state_normalizes_residency():
    value = SpeechWorkloadState(
        workload_id="speech:test",
        residency=" RESIDENT ",
    )

    assert (
        value.residency
        == RESIDENT
    )


def test_resident_workload_does_not_require_resource_identity():
    value = SpeechWorkloadState(
        workload_id="speech:test",
        residency=RESIDENT,
        resource_id=None,
    )

    assert value.resource_id is None


def test_speech_workload_state_preserves_exact_resource_identity():
    value = SpeechWorkloadState(
        workload_id="speech:test",
        residency=RESIDENT,
        resource_id=(
            "nvidia:GPU-example"
        ),
    )

    assert value.resource_id == (
        "nvidia:GPU-example"
    )


def test_unknown_is_distinct_from_not_resident():
    unknown = SpeechWorkloadState(
        workload_id="speech:test",
        residency=UNKNOWN,
    )

    absent = SpeechWorkloadState(
        workload_id="speech:test",
        residency=NOT_RESIDENT,
    )

    assert (
        unknown.residency
        != absent.residency
    )


def test_speech_workload_state_rejects_unknown_residency_value():
    with pytest.raises(
        ValueError,
        match="residency must be one of",
    ):
        SpeechWorkloadState(
            workload_id="speech:test",
            residency="maybe",
        )


def test_speech_workload_state_rejects_duplicate_notes():
    with pytest.raises(
        ValueError,
        match="duplicates",
    ):
        SpeechWorkloadState(
            workload_id="speech:test",
            residency=UNKNOWN,
            notes=(
                "same note",
                "same note",
            ),
        )
