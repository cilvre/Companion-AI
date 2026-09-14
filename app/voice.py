import time
import queue
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf

from scipy.signal import resample_poly

from app.config import (
    MIC_FILE,
    CAPTURE_RATE,
    CHANNELS,
    MIC_DEVICE,
    CAPTURE_BLOCK,
    WHISPER_MODEL,
    VAD_RATE,
    VAD_CHUNK,
    VAD_THRESHOLD,
    MIN_SILENCE_MS,
    SPEECH_PAD_MS,
    PRE_ROLL_SECONDS,
    MAX_RECORD_SECONDS,
    COMPANION_DISPLAY_NAME,
)

from app.audio import (
    audio_queue,
    microphone_callback,
)

from faster_whisper import WhisperModel
from silero_vad import load_silero_vad, VADIterator

from app.tts import generate_voice
from app.audio import play_audio

# ============================================================
# Load Whisper
# ============================================================

print("Loading Whisper...")

whisper = WhisperModel(
    WHISPER_MODEL,
    device="cpu",
    compute_type="int8",
)

print("Whisper ready.")


# ============================================================
# Load Silero VAD
# ============================================================

print("Loading Silero VAD...")

vad_model = load_silero_vad(
    onnx=True
)

vad = VADIterator(
    vad_model,
    threshold=VAD_THRESHOLD,
    sampling_rate=VAD_RATE,
    min_silence_duration_ms=MIN_SILENCE_MS,
    speech_pad_ms=SPEECH_PAD_MS,
)

print("VAD ready.")


# ============================================================
# Transcription
# ============================================================

def transcribe():

    print(
        "\nTranscribing..."
    )

    segments, info = whisper.transcribe(
        MIC_FILE,
        language="en",
    )

    text = " ".join(
        segment.text.strip()
        for segment in segments
        if segment.text.strip()
    ).strip()

    return text


# ============================================================
# Companion voice output
# ============================================================

def speak_companion(text):

    if not text or not text.strip():
        print("TTS skipped: empty response.")
        return

    print(f"\nGenerating {COMPANION_DISPLAY_NAME}'s voice...")

    host_output = generate_voice(text)

    if not host_output:
        print("TTS skipped: empty response.")
        return

    play_audio(host_output)

# ============================================================
# Microphone recording
# ============================================================

def record_microphone(vad):

    vad.reset_states()

    print()
    print("Automatic voice detection mode")
    print("Speak normally.")
    print(f"{COMPANION_DISPLAY_NAME} will respond automatically.")
    print("Press Ctrl+C to quit.")
    print()

    vad_buffer = np.array([], dtype=np.float32)

    recorded_chunks = []
    pre_roll = []

    pre_roll_max_chunks = int(
        PRE_ROLL_SECONDS * CAPTURE_RATE / CAPTURE_BLOCK
    )

    speech_detected = False
    recording_start = None

    while True:
        try:
            audio_queue.get_nowait()
        except queue.Empty:
            break

    with sd.InputStream(
        samplerate=CAPTURE_RATE,
        channels=CHANNELS,
        dtype="float32",
        device=MIC_DEVICE,
        blocksize=CAPTURE_BLOCK,
        callback=microphone_callback,
    ):
        while True:
            chunk_48k = audio_queue.get()

            # Keep a short pre-roll so we don't clip
            # the beginning of speech.
            pre_roll.append(chunk_48k)

            if len(pre_roll) > pre_roll_max_chunks:
                pre_roll.pop(0)

            # Always retain incoming audio once speech
            # has started.
            if speech_detected:
                recorded_chunks.append(chunk_48k)

            chunk_16k = resample_poly(
                chunk_48k[:, 0],
                VAD_RATE,
                CAPTURE_RATE,
            )

            vad_buffer = np.concatenate(
                (
                    vad_buffer,
                    chunk_16k.astype(np.float32),
                )
            )

            while len(vad_buffer) >= VAD_CHUNK:
                chunk = vad_buffer[:VAD_CHUNK]
                vad_buffer = vad_buffer[VAD_CHUNK:]

                event = vad(chunk)

                if event is None:
                    continue

                if "start" in event and not speech_detected:
                    speech_detected = True
                    recording_start = time.monotonic()

                    print(
                        "🎤 Speech detected - recording..."
                    )

                    # Include audio captured immediately
                    # before speech detection.
                    recorded_chunks.extend(pre_roll)

                    pre_roll.clear()

                    continue

                if "end" in event and speech_detected:
                    print(
                        "🔇 Silence detected - stopping."
                    )

                    break

            # Check whether VAD ended the recording.
            if (
                speech_detected
                and event is not None
                and "end" in event
            ):
                break

            # Safety timeout.
            if (
                speech_detected
                and recording_start is not None
                and (
                    time.monotonic() - recording_start
                    >= MAX_RECORD_SECONDS
                )
            ):
                print(
                    "Maximum recording length reached."
                )
                break

    if not speech_detected:
        print("I didn't hear anything.")
        return False

    if not recorded_chunks:
        print("No audio was captured.")
        return False

    audio = np.concatenate(recorded_chunks)

    sf.write(
        MIC_FILE,
        audio,
        CAPTURE_RATE,
    )

    duration = len(audio) / CAPTURE_RATE

    print(
        f"Recorded {duration:.2f} seconds."
    )

    return True
