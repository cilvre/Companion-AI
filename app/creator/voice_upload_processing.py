from dataclasses import dataclass
import unicodedata

from app.creator.voice_clone import (
    CreatorVoiceCloneSample,
)
from app.creator.voice_upload import (
    StoredCreatorVoiceUpload,
)


def _required_text(
    value,
    *,
    field_name,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{field_name} must be a string"
        )

    value = unicodedata.normalize(
        "NFKC",
        value,
    ).strip()

    if not value:
        raise ValueError(
            f"{field_name} is required"
        )

    return value


class CreatorVoiceUploadNoSpeech(
    ValueError
):
    """
    An uploaded clone reference does not contain usable recognized speech.
    """


class CreatorVoiceUploadProcessingError(
    RuntimeError
):
    """
    A stored creator voice upload could not be inspected or transcribed.
    """


@dataclass(frozen=True)
class CreatorVoiceTranscriptDraft:
    """
    Initial transcript paired with one uploaded clone reference.

    This is a draft for user review, not permission to clone and not a
    CreatorVoiceCloneRequest. The user may correct reference_text before
    explicitly authorizing clone candidate generation.

    No filesystem path, provider identity, candidate identity, or canonical
    voice identity belongs in this browser-safe processing result.
    """

    sample: CreatorVoiceCloneSample
    reference_text: str
    language: str

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.sample,
            CreatorVoiceCloneSample,
        ):
            raise TypeError(
                "sample must be a "
                "CreatorVoiceCloneSample"
            )

        object.__setattr__(
            self,
            "reference_text",
            _required_text(
                self.reference_text,
                field_name="reference_text",
            ),
        )

        object.__setattr__(
            self,
            "language",
            _required_text(
                self.language,
                field_name="language",
            ),
        )


class CreatorVoiceUploadProcessor:
    """
    Inspect and transcribe one already-stored creator clone reference.

    The implementation reuses Companion AI's existing speech-signal detector
    and English Whisper transcription boundary. Because that transcription
    boundary is currently English-only, this processor must not label output
    as another language.

    Dependencies may be injected for testing. Broader language support belongs
    behind a transcription capability that actually accepts the requested
    language before this processor advertises it.

    Processing is read-only with respect to creator state and voice canon.
    It does not persist transcript edits, confirm cloning permission, create a
    CreatorVoiceCloneRequest, generate candidates, accept canon, or provision
    delivery assets.
    """

    def __init__(
        self,
        *,
        speech_detector=None,
        transcriber=None,
        language="English",
    ):
        if speech_detector is None:
            from app.transcription import (
                has_speech_signal,
            )

            speech_detector = (
                has_speech_signal
            )

        if transcriber is None:
            from app.transcription import (
                transcribe_audio,
            )

            transcriber = (
                transcribe_audio
            )

        if not callable(
            speech_detector
        ):
            raise TypeError(
                "speech_detector must be callable"
            )

        if not callable(
            transcriber
        ):
            raise TypeError(
                "transcriber must be callable"
            )

        self._speech_detector = (
            speech_detector
        )

        self._transcriber = (
            transcriber
        )

        language = (
            _required_text(
                language,
                field_name="language",
            )
        )

        if (
            language.casefold()
            != "english"
        ):
            raise ValueError(
                "Current creator voice upload "
                "transcription supports English only"
            )

        self._language = "English"

    @property
    def language(
        self,
    ):
        return self._language

    def process(
        self,
        stored_upload,
    ):
        if not isinstance(
            stored_upload,
            StoredCreatorVoiceUpload,
        ):
            raise TypeError(
                "stored_upload must be a "
                "StoredCreatorVoiceUpload"
            )

        audio_path = (
            stored_upload.audio_path
        )

        if (
            not audio_path.exists()
            or audio_path.is_symlink()
            or not audio_path.is_file()
        ):
            raise CreatorVoiceUploadProcessingError(
                "Stored creator voice audio "
                "is missing or unsafe"
            )

        try:
            has_speech = bool(
                self._speech_detector(
                    audio_path
                )
            )
        except Exception as exc:
            raise CreatorVoiceUploadProcessingError(
                "Creator voice upload speech "
                "inspection failed"
            ) from exc

        if not has_speech:
            raise CreatorVoiceUploadNoSpeech(
                "Uploaded voice reference does "
                "not contain enough usable speech"
            )

        try:
            reference_text = (
                self._transcriber(
                    audio_path
                )
            )
        except Exception as exc:
            raise CreatorVoiceUploadProcessingError(
                "Creator voice upload "
                "transcription failed"
            ) from exc

        if not isinstance(
            reference_text,
            str,
        ):
            raise CreatorVoiceUploadProcessingError(
                "Creator voice upload transcriber "
                "returned invalid text"
            )

        reference_text = (
            reference_text.strip()
        )

        if not reference_text:
            raise CreatorVoiceUploadNoSpeech(
                "No speech was recognized in "
                "the uploaded voice reference"
            )

        return CreatorVoiceTranscriptDraft(
            sample=stored_upload.sample,
            reference_text=reference_text,
            language=self._language,
        )
