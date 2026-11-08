from copy import deepcopy
import io
from pathlib import Path
import re
import tempfile
import wave

import requests

from app.paths import runtime_data_dir
from app.speech_provider import (
    SpeechSynthesisRequest,
)


_DEFAULT_TIMEOUT_SECONDS = 300.0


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

    value = value.strip()

    if not value:
        raise ValueError(
            f"{field_name} is required"
        )

    return value


def _runtime_config(
    config,
):
    """
    Extract only Qwen configuration needed for ordinary runtime synthesis.

    Other provider-owned sections, such as VoiceDesign or provisioning
    configuration, deliberately remain outside the runtime request.
    """

    if config is None:
        config = {}

    if not isinstance(
        config,
        dict,
    ):
        raise TypeError(
            "config must be an object or null"
        )

    runtime = config.get(
        "runtime"
    )

    if not isinstance(
        runtime,
        dict,
    ):
        raise ValueError(
            "config.runtime must be an object"
        )

    runtime = deepcopy(
        runtime
    )

    if "model" not in runtime:
        raise ValueError(
            "config.runtime.model is required"
        )

    runtime["model"] = _required_text(
        runtime["model"],
        field_name="config.runtime.model",
    )

    return runtime


def _qwen_output_prefix(
    companion_id,
):
    safe_id = re.sub(
        r"[^A-Za-z0-9_]+",
        "_",
        companion_id,
    ).strip("_")

    if not safe_id:
        safe_id = "companion"

    return (
        f"{safe_id}_conversation_"
    )


def _raise_for_qwen_error(
    response,
):
    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        detail = response.text.strip()

        message = (
            "Qwen TTS request failed: "
            f"{exc}"
        )

        if detail:
            message += (
                f" Response: {detail[:1000]}"
            )

        raise RuntimeError(
            message
        ) from exc


def _wav_bytes(
    response,
):
    content = response.content

    if not isinstance(
        content,
        (bytes, bytearray),
    ):
        raise RuntimeError(
            "Qwen TTS returned invalid "
            "audio data."
        )

    content = bytes(
        content
    )

    if (
        len(content) < 12
        or content[:4] != b"RIFF"
        or content[8:12] != b"WAVE"
    ):
        raise RuntimeError(
            "Qwen TTS did not return "
            "WAV audio."
        )

    return content


# Chunk bound set so a full response-capped reply (600 tokens ~ 450
# words) synthesizes in ONE request at the reference fitment (chat
# model at 2% GPU offload): measured 2026-11-08, 450- and 500-word
# requests return 200 (132-137 s) beside the resident TTS model. One
# generation means zero chunk seams — the audible loudness/pacing
# jumps between independently generated chunks (punch #20). Chunking
# stays as the guard for pathological replies and for cards with less
# headroom; at full chat offload even 200-word requests OOM, so this
# bound assumes the documented low-offload chat config.
_MAX_CHUNK_WORDS = 450

# Silence inserted between synthesized chunks. Each chunk is an
# independent generation, so stitching them back-to-back makes the
# seam audible as a loudness/pacing jump (the operator's live review
# 2026-11-08). A short breath at each boundary reads as a natural
# sentence pause instead.
_CHUNK_GAP_SECONDS = 0.3

_SENTENCE_SPLIT = re.compile(
    r"(?<=[.!?])\s+(?=[\"'\(\[]?[A-Z0-9])"
)

_CLAUSE_SPLIT = re.compile(r"(?<=[,;:])\s+|\s+—\s+")


def _pack_units(units, max_words):
    chunks = []
    current = ""
    for unit in units:
        words = unit.split()
        if len(words) > max_words:
            # Last resort: a clause with no internal boundary at all
            # is split on spaces so the bound always holds.
            if current:
                chunks.append(current)
                current = ""
            for start in range(0, len(words), max_words):
                piece = " ".join(words[start:start + max_words])
                if start + max_words >= len(words):
                    current = piece
                else:
                    chunks.append(piece)
            continue
        candidate = f"{current} {unit}" if current else unit
        if current and len(candidate.split()) > max_words:
            chunks.append(current)
            current = unit
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def _split_speech_chunks(text, max_words=None):
    """
    Split reply text into synthesis clusters of at most max_words words.

    max_words defaults to _MAX_CHUNK_WORDS at call time so tests (and
    any future per-provider override) can adjust the bound without
    rebinding the function default.

    Very long single-request synthesis does not fit the 8 GB reference
    card beside the chat model (measured 2026-11-07: a ~200-word
    request CUDA-OOMed from a clean allocator baseline at full chat
    offload and poisoned the service). With the chat model at 2% GPU
    offload, 200-300-word requests synthesize cleanly (measured
    2026-11-08), so the bound is a prosody/latency trade-off rather
    than a hard memory wall: 60 words keeps whole paragraphs together
    — fewer chunk boundaries means fewer audible loudness/pacing
    seams — while staying far under the measured ceiling. Clusters
    prefer whole sentences so prosody never breaks mid-sentence; a
    single sentence longer than the bound falls back to clause
    boundaries (commas/semicolons/dashes). A clause with no boundary
    at all stays one chunk.
    """

    sentences = [
        part.strip()
        for part in _SENTENCE_SPLIT.split(text.strip())
        if part.strip()
    ]

    if max_words is None:
        max_words = _MAX_CHUNK_WORDS

    if not sentences:
        return [text]

    units = []
    for sentence in sentences:
        if len(sentence.split()) <= max_words:
            units.append(sentence)
            continue
        clauses = [
            part.strip()
            for part in _CLAUSE_SPLIT.split(sentence)
            if part.strip()
        ]
        units.extend(clauses if clauses else [sentence])

    return _pack_units(units, max_words)


def _concat_wav_chunks(chunks, gap_seconds=_CHUNK_GAP_SECONDS):
    """
    Stitch same-parameter PCM WAV payloads into one WAV.

    All chunks come from one service and model, so identical frame
    rate/width/channels is an invariant; a mismatch means the service
    changed mid-reply and the audio is deliberately not stitched.

    gap_seconds of silence is written between chunks (not before the
    first or after the last) so each independent-generation boundary
    sounds like a breath rather than a loudness jump.
    """

    buffers = [
        wave.open(io.BytesIO(chunk), "rb") for chunk in chunks
    ]
    params = buffers[0].getparams()
    for buffer in buffers[1:]:
        other = buffer.getparams()
        if other[:3] + other[4:] != params[:3] + params[4:]:
            raise RuntimeError(
                "Qwen TTS chunk audio parameters changed mid-reply."
            )

    gap_frames = int(round(params.framerate * gap_seconds))
    silence = b"\x00" * (
        gap_frames * params.nchannels * params.sampwidth
    )

    merged = io.BytesIO()
    writer = wave.open(merged, "wb")
    try:
        writer.setnchannels(params.nchannels)
        writer.setsampwidth(params.sampwidth)
        writer.setframerate(params.framerate)
        for index, buffer in enumerate(buffers):
            if index and gap_frames:
                writer.writeframesraw(silence)
            buffer.rewind()
            writer.writeframes(
                buffer.readframes(buffer.getnframes())
            )
    finally:
        writer.close()
    return merged.getvalue()


class QwenSpeechProvider:
    """
    Runtime HTTP adapter for an external Qwen speech service.

    Companion AI intentionally does not import qwen_tts or model-runtime PyTorch here.
    The Qwen service owns the hardware-specific model process.

    The companion supplies canonical voice identity through
    SpeechSynthesisRequest. Application settings supply the service endpoint
    and provider-owned configuration.

    Only config.runtime crosses the ordinary synthesis boundary.
    VoiceDesign, provisioning, hidden delivery calibration, and persona canon
    remain separate concerns.
    """

    provider_id = "qwen"

    def __init__(
        self,
        endpoint_url,
        *,
        config=None,
        post=None,
        output_dir=None,
    ):
        self.endpoint_url = _required_text(
            endpoint_url,
            field_name="endpoint_url",
        )

        self.runtime_config = (
            _runtime_config(
                config
            )
        )

        if (
            post is not None
            and not callable(post)
        ):
            raise TypeError(
                "post must be callable"
            )

        self._post = (
            requests.post
            if post is None
            else post
        )

        if output_dir is None:
            output_dir = (
                runtime_data_dir()
                / "speech"
                / "qwen"
            )

        self.output_dir = Path(
            output_dir
        ).expanduser()

    def synthesize(
        self,
        request: SpeechSynthesisRequest,
    ) -> str | None:
        if not isinstance(
            request,
            SpeechSynthesisRequest,
        ):
            raise TypeError(
                "request must be a "
                "SpeechSynthesisRequest"
            )

        chunks = _split_speech_chunks(request.text)

        audio_parts = []
        for chunk_text in chunks:
            payload = {
                "text": chunk_text,
                "companion_id": (
                    request.companion_id
                ),
                "voice_id": (
                    request.voice_id
                ),
                "runtime": deepcopy(
                    self.runtime_config
                ),
            }

            if request.emotion is not None:
                payload["emotion"] = request.emotion

            response = self._post(
                self.endpoint_url,
                json=payload,
                timeout=(
                    _DEFAULT_TIMEOUT_SECONDS
                ),
            )

            _raise_for_qwen_error(
                response
            )

            audio_parts.append(
                _wav_bytes(response)
            )

        if len(audio_parts) == 1:
            audio = audio_parts[0]
        else:
            audio = _concat_wav_chunks(audio_parts)

        try:
            self.output_dir.mkdir(
                parents=True,
                exist_ok=True,
            )

            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=(
                    _qwen_output_prefix(
                        request.companion_id
                    )
                ),
                suffix=".wav",
                dir=self.output_dir,
                delete=False,
            ) as output:
                output.write(
                    audio
                )

                path = output.name

        except OSError as exc:
            raise RuntimeError(
                "Qwen TTS audio could not "
                "be saved locally."
            ) from exc

        return path
