from pathlib import Path

import pytest

from app.creator.voice_clone import (
    CreatorVoiceCloneRequest,
    CreatorVoiceCloneSample,
)
from app.creator.voice_upload import (
    StoredCreatorVoiceUpload,
)
from app.creator.voice_upload_processing import (
    CreatorVoiceTranscriptDraft,
    CreatorVoiceUploadNoSpeech,
    CreatorVoiceUploadProcessingError,
    CreatorVoiceUploadProcessor,
)


def sample():
    return CreatorVoiceCloneSample(
        upload_id=(
            "b340661b-46a2-4ae8-"
            "81cc-e9a92d2b879a"
        ),
        original_filename="reference.wav",
        duration_seconds=8.0,
        media_type="audio/wav",
    )


def stored_upload(
    tmp_path,
):
    audio_path = (
        tmp_path
        / "reference.wav"
    )

    audio_path.write_bytes(
        b"audio"
    )

    return StoredCreatorVoiceUpload(
        sample=sample(),
        audio_path=audio_path,
    )


def test_processor_checks_speech_before_transcribing(
    tmp_path,
):
    value = stored_upload(
        tmp_path
    )

    calls = []

    def detect(path):
        calls.append(
            (
                "detect",
                path,
            )
        )

        return True

    def transcribe(path):
        calls.append(
            (
                "transcribe",
                path,
            )
        )

        return (
            "This is the uploaded "
            "reference transcript."
        )

    result = (
        CreatorVoiceUploadProcessor(
            speech_detector=detect,
            transcriber=transcribe,
        )
        .process(
            value
        )
    )

    assert calls == [
        (
            "detect",
            value.audio_path,
        ),
        (
            "transcribe",
            value.audio_path,
        ),
    ]

    assert isinstance(
        result,
        CreatorVoiceTranscriptDraft,
    )

    assert result.sample == (
        value.sample
    )

    assert result.reference_text == (
        "This is the uploaded "
        "reference transcript."
    )

    assert result.language == "English"


def test_processor_rejects_no_speech_before_transcription(
    tmp_path,
):
    value = stored_upload(
        tmp_path
    )

    transcribed = []

    processor = (
        CreatorVoiceUploadProcessor(
            speech_detector=(
                lambda path: False
            ),
            transcriber=(
                lambda path: (
                    transcribed.append(
                        path
                    )
                    or "should not run"
                )
            ),
        )
    )

    with pytest.raises(
        CreatorVoiceUploadNoSpeech,
        match="usable speech",
    ):
        processor.process(
            value
        )

    assert transcribed == []


def test_processor_rejects_empty_transcript(
    tmp_path,
):
    value = stored_upload(
        tmp_path
    )

    processor = (
        CreatorVoiceUploadProcessor(
            speech_detector=(
                lambda path: True
            ),
            transcriber=(
                lambda path: "   "
            ),
        )
    )

    with pytest.raises(
        CreatorVoiceUploadNoSpeech,
        match="No speech was recognized",
    ):
        processor.process(
            value
        )


def test_processor_wraps_speech_detector_failure(
    tmp_path,
):
    value = stored_upload(
        tmp_path
    )

    def fail(path):
        raise OSError(
            "decoder failed"
        )

    processor = (
        CreatorVoiceUploadProcessor(
            speech_detector=fail,
            transcriber=(
                lambda path: "text"
            ),
        )
    )

    with pytest.raises(
        CreatorVoiceUploadProcessingError,
        match="inspection failed",
    ) as captured:
        processor.process(
            value
        )

    assert isinstance(
        captured.value.__cause__,
        OSError,
    )


def test_processor_wraps_transcription_failure(
    tmp_path,
):
    value = stored_upload(
        tmp_path
    )

    def fail(path):
        raise RuntimeError(
            "whisper failed"
        )

    processor = (
        CreatorVoiceUploadProcessor(
            speech_detector=(
                lambda path: True
            ),
            transcriber=fail,
        )
    )

    with pytest.raises(
        CreatorVoiceUploadProcessingError,
        match="transcription failed",
    ) as captured:
        processor.process(
            value
        )

    assert isinstance(
        captured.value.__cause__,
        RuntimeError,
    )


def test_processor_rejects_non_text_transcription(
    tmp_path,
):
    value = stored_upload(
        tmp_path
    )

    processor = (
        CreatorVoiceUploadProcessor(
            speech_detector=(
                lambda path: True
            ),
            transcriber=(
                lambda path: None
            ),
        )
    )

    with pytest.raises(
        CreatorVoiceUploadProcessingError,
        match="invalid text",
    ):
        processor.process(
            value
        )


def test_processor_rejects_missing_audio(
    tmp_path,
):
    value = StoredCreatorVoiceUpload(
        sample=sample(),
        audio_path=(
            tmp_path
            / "missing.wav"
        ),
    )

    with pytest.raises(
        CreatorVoiceUploadProcessingError,
        match="missing or unsafe",
    ):
        CreatorVoiceUploadProcessor(
            speech_detector=(
                lambda path: True
            ),
            transcriber=(
                lambda path: "text"
            ),
        ).process(
            value
        )


def test_processor_rejects_symlink_audio(
    tmp_path,
):
    target = (
        tmp_path
        / "target.wav"
    )

    target.write_bytes(
        b"audio"
    )

    link = (
        tmp_path
        / "reference.wav"
    )

    link.symlink_to(
        target
    )

    value = StoredCreatorVoiceUpload(
        sample=sample(),
        audio_path=link,
    )

    with pytest.raises(
        CreatorVoiceUploadProcessingError,
        match="missing or unsafe",
    ):
        CreatorVoiceUploadProcessor(
            speech_detector=(
                lambda path: True
            ),
            transcriber=(
                lambda path: "text"
            ),
        ).process(
            value
        )


def test_processor_requires_stored_upload_contract():
    with pytest.raises(
        TypeError,
        match="StoredCreatorVoiceUpload",
    ):
        CreatorVoiceUploadProcessor(
            speech_detector=(
                lambda path: True
            ),
            transcriber=(
                lambda path: "text"
            ),
        ).process(
            "reference.wav"
        )


def test_processor_requires_callable_dependencies():
    with pytest.raises(
        TypeError,
        match="speech_detector",
    ):
        CreatorVoiceUploadProcessor(
            speech_detector="detector",
            transcriber=(
                lambda path: "text"
            ),
        )

    with pytest.raises(
        TypeError,
        match="transcriber",
    ):
        CreatorVoiceUploadProcessor(
            speech_detector=(
                lambda path: True
            ),
            transcriber="transcriber",
        )


def test_transcript_draft_is_not_clone_permission(
    tmp_path,
):
    result = (
        CreatorVoiceUploadProcessor(
            speech_detector=(
                lambda path: True
            ),
            transcriber=(
                lambda path: (
                    "Reference transcript."
                )
            ),
        )
        .process(
            stored_upload(
                tmp_path
            )
        )
    )

    assert not isinstance(
        result,
        CreatorVoiceCloneRequest,
    )

    assert not hasattr(
        result,
        "permission_confirmed",
    )


def test_transcript_draft_contains_no_storage_or_voice_identity(
    tmp_path,
):
    result = (
        CreatorVoiceUploadProcessor(
            speech_detector=(
                lambda path: True
            ),
            transcriber=(
                lambda path: (
                    "Reference transcript."
                )
            ),
        )
        .process(
            stored_upload(
                tmp_path
            )
        )
    )

    for field_name in (
        "audio_path",
        "path",
        "provider_id",
        "candidate_id",
        "canonical_voice_id",
        "voice_id",
        "model",
    ):
        assert not hasattr(
            result,
            field_name,
        )


def test_transcript_draft_normalizes_language_and_text():
    result = CreatorVoiceTranscriptDraft(
        sample=sample(),
        reference_text=(
            "  Reference transcript.  "
        ),
        language=" English ",
    )

    assert result.reference_text == (
        "Reference transcript."
    )

    assert result.language == "English"


def test_processor_normalizes_supported_english_language(
    tmp_path,
):
    processor = (
        CreatorVoiceUploadProcessor(
            speech_detector=(
                lambda path: True
            ),
            transcriber=(
                lambda path: (
                    "Reference transcript."
                )
            ),
            language=" english ",
        )
    )

    assert processor.language == (
        "English"
    )

    result = processor.process(
        stored_upload(
            tmp_path
        )
    )

    assert result.language == (
        "English"
    )


def test_processor_rejects_language_not_supported_by_transcription_boundary():
    with pytest.raises(
        ValueError,
        match="English only",
    ):
        CreatorVoiceUploadProcessor(
            speech_detector=(
                lambda path: True
            ),
            transcriber=(
                lambda path: "Bonjour."
            ),
            language="French",
        )


def test_processing_is_read_only_for_audio_file(
    tmp_path,
):
    value = stored_upload(
        tmp_path
    )

    before = (
        value.audio_path
        .read_bytes()
    )

    CreatorVoiceUploadProcessor(
        speech_detector=(
            lambda path: True
        ),
        transcriber=(
            lambda path: (
                "Reference transcript."
            )
        ),
    ).process(
        value
    )

    after = (
        value.audio_path
        .read_bytes()
    )

    assert after == before


def test_transcript_draft_sample_has_no_path():
    result = CreatorVoiceTranscriptDraft(
        sample=sample(),
        reference_text=(
            "Reference transcript."
        ),
        language="English",
    )

    assert not hasattr(
        result.sample,
        "path",
    )

    assert not hasattr(
        result.sample,
        "audio_path",
    )


def test_processor_passes_path_objects_to_dependencies(
    tmp_path,
):
    value = stored_upload(
        tmp_path
    )

    seen = []

    def detect(path):
        seen.append(
            isinstance(
                path,
                Path,
            )
        )
        return True

    def transcribe(path):
        seen.append(
            isinstance(
                path,
                Path,
            )
        )
        return "Reference transcript."

    CreatorVoiceUploadProcessor(
        speech_detector=detect,
        transcriber=transcribe,
    ).process(
        value
    )

    assert seen == [
        True,
        True,
    ]
