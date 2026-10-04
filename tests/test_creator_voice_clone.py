from dataclasses import (
    FrozenInstanceError,
)

import pytest

from app.creator.voice_candidates import (
    CreatorVoiceCandidateListing,
)
from app.creator.voice_clone import (
    CreatorVoiceCloneGenerator,
    CreatorVoiceCloneRequest,
    CreatorVoiceCloneResult,
    CreatorVoiceCloneSample,
    CreatorVoiceCloneUnavailable,
    MIN_CREATOR_CLONE_SAMPLE_SECONDS,
)
from app.creator.voice_identity import (
    CreatorVoiceCandidate,
    CreatorVoiceCandidateKind,
)


def sample(
    *,
    duration_seconds=12.0,
):
    return CreatorVoiceCloneSample(
        upload_id="upload-123",
        original_filename="reference.wav",
        duration_seconds=duration_seconds,
        media_type="audio/wav",
    )


def cloned_listing(
    *,
    candidate_id="clone-preview-1",
):
    return CreatorVoiceCandidateListing(
        candidate=(
            CreatorVoiceCandidate(
                provider_id="qwen",
                candidate_id=candidate_id,
                kind="cloned",
            )
        ),
        label="Cloned preview",
    )


def test_clone_sample_accepts_companion_minimum_duration():
    value = sample(
        duration_seconds=(
            MIN_CREATOR_CLONE_SAMPLE_SECONDS
        )
    )

    assert (
        value.duration_seconds
        == MIN_CREATOR_CLONE_SAMPLE_SECONDS
    )


def test_clone_sample_rejects_short_recording():
    with pytest.raises(
        ValueError,
        match="at least",
    ):
        sample(
            duration_seconds=(
                MIN_CREATOR_CLONE_SAMPLE_SECONDS
                - 0.01
            )
        )


@pytest.mark.parametrize(
    "duration",
    (
        float("nan"),
        float("inf"),
        float("-inf"),
    ),
)
def test_clone_sample_rejects_nonfinite_duration(
    duration,
):
    with pytest.raises(
        ValueError,
        match="finite",
    ):
        sample(
            duration_seconds=duration
        )


def test_clone_sample_rejects_filename_path():
    with pytest.raises(
        ValueError,
        match="filename",
    ):
        CreatorVoiceCloneSample(
            upload_id="upload-123",
            original_filename=(
                "/tmp/reference.wav"
            ),
            duration_seconds=12.0,
            media_type="audio/wav",
        )


def test_clone_sample_accepts_audio_media_types_without_provider_format_lock():
    value = CreatorVoiceCloneSample(
        upload_id="upload-123",
        original_filename="reference.flac",
        duration_seconds=12.0,
        media_type="audio/flac",
    )

    assert (
        value.media_type
        == "audio/flac"
    )


def test_clone_sample_rejects_non_audio_media_type():
    with pytest.raises(
        ValueError,
        match="audio media type",
    ):
        CreatorVoiceCloneSample(
            upload_id="upload-123",
            original_filename="reference.bin",
            duration_seconds=12.0,
            media_type=(
                "application/octet-stream"
            ),
        )


def test_clone_sample_contains_no_storage_or_provider_identity():
    value = sample()

    for field_name in (
        "path",
        "storage_path",
        "audio",
        "audio_bytes",
        "provider_id",
        "model",
        "candidate_id",
        "canonical_voice_id",
    ):
        assert not hasattr(
            value,
            field_name,
        )


def test_clone_request_keeps_reference_transcript_and_language():
    request = CreatorVoiceCloneRequest(
        sample=sample(),
        reference_text=(
            "  This is the exact "
            "reference transcript.  "
        ),
        language=" English ",
        permission_confirmed=True,
    )

    assert request.reference_text == (
        "This is the exact "
        "reference transcript."
    )

    assert request.language == "English"

    assert (
        request.permission_confirmed
        is True
    )


def test_clone_request_requires_permission_confirmation():
    with pytest.raises(
        ValueError,
        match="confirmation",
    ):
        CreatorVoiceCloneRequest(
            sample=sample(),
            reference_text=(
                "Reference transcript."
            ),
            language="English",
            permission_confirmed=False,
        )


def test_clone_request_requires_reference_text():
    with pytest.raises(
        ValueError,
        match="reference_text",
    ):
        CreatorVoiceCloneRequest(
            sample=sample(),
            reference_text=" ",
            language="English",
            permission_confirmed=True,
        )


def test_clone_request_requires_sample_contract():
    with pytest.raises(
        TypeError,
        match="CreatorVoiceCloneSample",
    ):
        CreatorVoiceCloneRequest(
            sample="upload-123",
            reference_text=(
                "Reference transcript."
            ),
            language="English",
            permission_confirmed=True,
        )


def test_clone_result_accepts_only_cloned_candidates():
    listing = cloned_listing()

    result = CreatorVoiceCloneResult(
        candidates=(
            listing,
        )
    )

    assert result.candidates == (
        listing,
    )

    assert (
        result
        .candidates[0]
        .candidate
        .kind
        is CreatorVoiceCandidateKind.CLONED
    )


def test_clone_result_rejects_designed_candidate():
    listing = CreatorVoiceCandidateListing(
        candidate=(
            CreatorVoiceCandidate(
                provider_id="qwen",
                candidate_id="design-1",
                kind="designed",
            )
        ),
        label="Designed preview",
    )

    with pytest.raises(
        ValueError,
        match="only cloned",
    ):
        CreatorVoiceCloneResult(
            candidates=(
                listing,
            )
        )


def test_clone_result_rejects_empty_candidate_set():
    with pytest.raises(
        ValueError,
        match="at least one",
    ):
        CreatorVoiceCloneResult(
            candidates=()
        )


def test_clone_result_rejects_duplicate_candidate_identity():
    first = cloned_listing(
        candidate_id="clone-preview-1"
    )

    second = (
        CreatorVoiceCandidateListing(
            candidate=(
                CreatorVoiceCandidate(
                    provider_id="qwen",
                    candidate_id=(
                        "clone-preview-1"
                    ),
                    kind="cloned",
                )
            ),
            label="Duplicate label",
        )
    )

    with pytest.raises(
        ValueError,
        match="duplicate",
    ):
        CreatorVoiceCloneResult(
            candidates=(
                first,
                second,
            )
        )


def test_clone_contracts_are_immutable():
    value = sample()

    with pytest.raises(
        FrozenInstanceError
    ):
        value.upload_id = "other"


def test_clone_generator_protocol_is_runtime_checkable():
    class FakeGenerator:
        def generate_candidates(
            self,
            request,
        ):
            return CreatorVoiceCloneResult(
                candidates=(
                    cloned_listing(),
                )
            )

    assert isinstance(
        FakeGenerator(),
        CreatorVoiceCloneGenerator,
    )


def test_clone_generator_protocol_rejects_missing_operation():
    class NotAGenerator:
        pass

    assert not isinstance(
        NotAGenerator(),
        CreatorVoiceCloneGenerator,
    )


def test_clone_unavailable_is_runtime_error():
    error = CreatorVoiceCloneUnavailable(
        "clone unavailable"
    )

    assert isinstance(
        error,
        RuntimeError,
    )
