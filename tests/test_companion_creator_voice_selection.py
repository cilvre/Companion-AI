import pytest

from app.creator.voice_selection import (
    CloneSampleLength,
    ClonedVoiceSelection,
    ExistingVoiceSelection,
    MIN_CLONE_SAMPLE_SECONDS,
    STANDARD_CLONE_SAMPLE_SECONDS,
    VoiceCloneSample,
    VoiceSelectionKind,
)


def clone_sample(
    duration=10.0,
):
    return VoiceCloneSample(
        upload_id="upload-123",
        original_filename="reference.wav",
        duration_seconds=duration,
        media_type="audio/wav",
    )


def test_existing_voice_selection_normalizes_identifiers():
    selection = ExistingVoiceSelection(
        provider_id="  local_speech ",
        voice_id=" voice-17 ",
        display_name="  Rowan Voice ",
    )

    assert (
        selection.kind
        is VoiceSelectionKind.EXISTING
    )

    assert selection.provider_id == "local_speech"
    assert selection.voice_id == "voice-17"
    assert selection.display_name == "Rowan Voice"


def test_clone_sample_accepts_six_seconds():
    sample = clone_sample(
        MIN_CLONE_SAMPLE_SECONDS
    )

    assert (
        sample.duration_seconds
        == MIN_CLONE_SAMPLE_SECONDS
    )


def test_clone_sample_rejects_recording_under_six_seconds():
    with pytest.raises(
        ValueError,
        match="at least 6 seconds",
    ):
        clone_sample(
            5.99
        )


def test_clone_sample_accepts_longer_recording():
    sample = clone_sample(
        42.5
    )

    assert sample.duration_seconds == 42.5

    assert (
        sample.length_classification
        is CloneSampleLength.EXTENDED
    )


def test_six_to_fifteen_seconds_is_standard_window():
    for duration in (
        6.0,
        10.0,
        15.0,
    ):
        sample = clone_sample(
            duration
        )

        assert (
            sample.length_classification
            is CloneSampleLength.STANDARD
        )


def test_over_fifteen_seconds_is_extended_not_invalid():
    sample = clone_sample(
        STANDARD_CLONE_SAMPLE_SECONDS
        + 0.01
    )

    assert (
        sample.length_classification
        is CloneSampleLength.EXTENDED
    )


def test_clone_sample_rejects_non_finite_duration():
    with pytest.raises(
        ValueError,
        match="finite",
    ):
        clone_sample(
            float("inf")
        )


def test_clone_sample_stores_filename_not_path():
    with pytest.raises(
        ValueError,
        match="not a path",
    ):
        VoiceCloneSample(
            upload_id="upload-123",
            original_filename=(
                "/tmp/reference.wav"
            ),
            duration_seconds=10,
        )


def test_clone_sample_does_not_require_specific_audio_format():
    sample = VoiceCloneSample(
        upload_id="upload-123",
        original_filename="reference.flac",
        duration_seconds=12,
        media_type="audio/flac",
    )

    assert (
        sample.original_filename
        == "reference.flac"
    )

    assert (
        sample.media_type
        == "audio/flac"
    )


def test_cloned_voice_requires_permission_confirmation():
    with pytest.raises(
        ValueError,
        match="requires confirmation",
    ):
        ClonedVoiceSelection(
            sample=clone_sample(),
            permission_confirmed=False,
        )


def test_cloned_voice_selection_is_backend_neutral():
    selection = ClonedVoiceSelection(
        sample=clone_sample(),
        permission_confirmed=True,
    )

    assert (
        selection.kind
        is VoiceSelectionKind.CLONE
    )

    assert selection.sample == clone_sample()


def test_voice_clone_contract_contains_no_storage_path():
    sample = clone_sample()

    assert not hasattr(
        sample,
        "path",
    )

    assert not hasattr(
        sample,
        "filesystem_path",
    )
