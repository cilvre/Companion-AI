from threading import Lock

import numpy as np
import soundfile as sf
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


def has_speech_signal(
    audio_file,
    *,
    minimum_duration=0.20,
    minimum_rms=0.0015,
    active_amplitude=0.01,
    minimum_active_fraction=0.005,
) -> bool:
    """
    Reject recordings that contain too little acoustic energy to be
    useful for speech recognition.

    This deliberately runs before Whisper so silence/noise cannot turn
    into a hallucinated transcript.
    """

    samples, sample_rate = sf.read(
        audio_file,
        dtype="float32",
        always_2d=True,
    )

    if (
        sample_rate <= 0
        or samples.size == 0
    ):
        return False

    mono = samples.mean(axis=1)

    duration = (
        mono.size / sample_rate
    )

    if duration < minimum_duration:
        return False

    values = mono.astype(
        np.float64,
        copy=False,
    )

    rms = float(
        np.sqrt(
            np.mean(values * values)
        )
    )

    active_fraction = float(
        np.count_nonzero(
            np.abs(values) >= active_amplitude
        )
        / values.size
    )

    return (
        rms >= minimum_rms
        and active_fraction
        >= minimum_active_fraction
    )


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
