from threading import Lock

from faster_whisper import WhisperModel

from app.config import WHISPER_MODEL


_whisper = None
_whisper_lock = Lock()


def _get_whisper():
    global _whisper

    if _whisper is not None:
        return _whisper

    with _whisper_lock:
        if _whisper is not None:
            return _whisper

        print("Loading Whisper...")

        _whisper = WhisperModel(
            WHISPER_MODEL,
            device="cpu",
            compute_type="int8",
        )

        print("Whisper ready.")

        return _whisper


def transcribe_audio(
    audio_file,
) -> str:
    """
    Transcribe one audio file into normalized English text.

    Model loading is lazy so interfaces that do not use speech input do
    not pay the Whisper startup cost.
    """

    whisper = _get_whisper()

    segments, _ = whisper.transcribe(
        audio_file,
        language="en",
    )

    return " ".join(
        segment.text.strip()
        for segment in segments
        if segment.text.strip()
    ).strip()
