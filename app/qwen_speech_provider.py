import base64
from copy import deepcopy
import io
import json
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

# Token-level streaming (faster-qwen3-tts sidecar engine): the whole
# reply is one generation and audio fragments arrive during decode.
# Fragments are accumulated and flushed as playable WAVs on a cadence
# rather than per fragment: the browser queues whole files, so ~1s
# files keep SSE traffic modest while still starting playback about a
# second after synthesis begins.
_TOKEN_STREAM_FIRST_FLUSH_SECONDS = 0.5
_TOKEN_STREAM_FLUSH_SECONDS = 1.5

# Sidecar answers these when the resident engine has no streaming
# endpoint (plain qwen-tts engine, or an older sidecar build); the
# provider then falls back to the word-chunk contract unchanged.
_TOKEN_STREAM_FALLBACK_STATUSES = frozenset({404, 405, 501})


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

# Sentence-cluster bound for fast-speech mode. 60 words keeps whole
# paragraphs together while making a typical multi-sentence reply
# several chunks, so the browser can start playing chunk 1 while the
# sidecar synthesizes chunk 2 (item 12: time-to-first-audio drops from
# full-reply synthesis to first-cluster synthesis). Chosen to stay far
# under the measured CUDA-OOM ceiling for one request (~200 words at
# full chat offload, docs/spike-tts-streaming-2026-11-07.md).
_FAST_SPEECH_CHUNK_WORDS = 60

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
        fast_speech=False,
    ):
        self.endpoint_url = _required_text(
            endpoint_url,
            field_name="endpoint_url",
        )

        if not isinstance(fast_speech, bool):
            raise TypeError(
                "fast_speech must be a boolean"
            )

        self.fast_speech = fast_speech

        # Opt-in token-level streaming against a faster-qwen3-tts
        # sidecar engine (config.token_streaming). When the sidecar
        # has no stream endpoint the provider falls back to the
        # word-chunk contract automatically.
        self.token_streaming = bool(
            isinstance(config, dict)
            and config.get("token_streaming", False)
        )

        self.stream_endpoint_url = (
            self.endpoint_url.rstrip("/") + "/stream"
        )

        # Set when a token stream delivered accepted fragments; the
        # fragments are one continuous generation, so retention must
        # not insert the inter-chunk breath.
        self.last_stream_continuous = False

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

    def _write_output(
        self,
        audio: bytes,
        companion_id,
    ) -> str:
        """Persist one WAV payload to the runtime speech directory."""
        try:
            self.output_dir.mkdir(
                parents=True,
                exist_ok=True,
            )

            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=(
                    _qwen_output_prefix(
                        companion_id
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

    def _chunk_word_bound(self):
        """Chunk size for the current fast-speech mode."""
        if self.fast_speech:
            return _FAST_SPEECH_CHUNK_WORDS
        return _MAX_CHUNK_WORDS

    def _token_stream_payload(
        self,
        request: SpeechSynthesisRequest,
    ) -> dict:
        """One synthesis payload for the whole reply (no word chunking)."""
        payload = {
            "text": request.text,
            "companion_id": request.companion_id,
            "voice_id": request.voice_id,
            "runtime": deepcopy(self.runtime_config),
        }

        if request.emotion is not None:
            payload["emotion"] = request.emotion

        if request.speech_seed is not None:
            payload["runtime"].setdefault(
                "generation",
                {},
            )["seed"] = request.speech_seed

        return payload

    def _flush_token_fragment(
        self,
        pcm: bytes,
        sample_rate: int,
        on_chunk,
        state: dict,
    ) -> None:
        """
        Wrap accumulated PCM as a WAV and offer it to on_chunk.

        Mirrors the word-chunk ownership contract: a callback that
        declines the first fragment never sees another call, and the
        declined WAVs are collected for a stitched fallback.
        """
        buffer = io.BytesIO()
        writer = wave.open(buffer, "wb")
        try:
            writer.setnchannels(1)
            writer.setsampwidth(2)
            writer.setframerate(int(sample_rate))
            writer.writeframesraw(pcm)
        finally:
            writer.close()

        wav = buffer.getvalue()
        state["parts"].append(wav)

        if state["declined"]:
            return

        path = self._write_output(
            wav,
            state["companion_id"],
        )

        if on_chunk(path):
            state["accepted_any"] = True
        else:
            # First fragment declined: collect everything for the
            # stitched fallback, stop calling the callback.
            state["declined"] = True

    def _synthesize_token_stream(
        self,
        request: SpeechSynthesisRequest,
        on_chunk,
    ):
        """
        Token-level streaming via the sidecar stream endpoint.

        Returns (handled, result). handled=False means the stream
        endpoint was unavailable or produced nothing before any
        delivery, so the caller must fall back to the word-chunk
        contract. handled=True with result=None means the callback
        owned playback (or partial delivery ended the turn); a
        declined first fragment returns a stitched full-reply path.

        Fragments come from ONE generation with a sliding-window codec
        decode, so stitching them is gapless - unlike independently
        generated word chunks, no breath is inserted between files.
        """
        try:
            response = self._post(
                self.stream_endpoint_url,
                json=self._token_stream_payload(request),
                timeout=_DEFAULT_TIMEOUT_SECONDS,
                stream=True,
            )
        except requests.RequestException:
            return (False, None)

        if response.status_code in _TOKEN_STREAM_FALLBACK_STATUSES:
            return (False, None)

        try:
            _raise_for_qwen_error(response)
        except RuntimeError:
            return (False, None)

        sample_rate = None
        pcm = bytearray()
        stream_error = None
        state = {
            "parts": [],
            "accepted_any": False,
            "declined": False,
            "companion_id": request.companion_id,
        }

        def flush(force: bool) -> None:
            if not pcm:
                return
            threshold_seconds = (
                _TOKEN_STREAM_FLUSH_SECONDS
                if state["parts"]
                else _TOKEN_STREAM_FIRST_FLUSH_SECONDS
            )
            if (
                not force
                and len(pcm)
                < int(sample_rate) * 2 * threshold_seconds
            ):
                return
            self._flush_token_fragment(
                bytes(pcm),
                sample_rate,
                on_chunk,
                state,
            )
            pcm.clear()

        for raw in response.iter_lines():
            if not raw:
                continue

            if isinstance(raw, bytes):
                raw = raw.decode("utf-8", "replace")

            try:
                event = json.loads(raw)
            except ValueError:
                continue

            event_type = event.get("type")

            if event_type == "meta":
                rate = event.get("sample_rate")
                if (
                    isinstance(rate, int)
                    and not isinstance(rate, bool)
                    and rate > 0
                ):
                    sample_rate = rate
                continue

            if event_type == "audio":
                if sample_rate is None:
                    # No rate means we cannot build a playable WAV;
                    # treat as a pre-delivery failure and fall back.
                    return (False, None)
                pcm.extend(
                    base64.b64decode(
                        event.get("data_b64", "")
                    )
                )
                flush(force=False)
                continue

            if event_type == "done":
                break

            if event_type == "error":
                stream_error = str(
                    event.get("detail")
                    or "token stream failed"
                )
                break

        flush(force=True)

        if not state["parts"]:
            # Nothing playable arrived; let the caller fall back.
            return (False, None)

        if stream_error is not None and not state["accepted_any"]:
            raise RuntimeError(
                f"Qwen token stream failed: {stream_error}"
            )

        if state["accepted_any"]:
            # Partial delivery on error behaves like the word-chunk
            # contract: what played, played.
            self.last_stream_continuous = True
            return (True, None)

        if len(state["parts"]) == 1:
            audio = state["parts"][0]
        else:
            # Gapless stitch: one continuous generation, so the
            # inter-chunk breath used for independent generations
            # would cut the utterance apart.
            audio = _concat_wav_chunks(
                state["parts"],
                gap_seconds=0.0,
            )

        return (
            True,
            self._write_output(
                audio,
                request.companion_id,
            ),
        )

    def _synthesize_parts(
        self,
        request: SpeechSynthesisRequest,
    ) -> list[bytes]:
        """
        Run one synthesis request per text chunk and return WAV bytes.

        Shared by the blocking and streaming paths so both keep the
        exact same request contract (only config.runtime crosses the
        boundary, one POST per chunk, fail-closed on HTTP errors).
        """
        chunks = _split_speech_chunks(
            request.text,
            max_words=self._chunk_word_bound(),
        )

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

            if request.speech_seed is not None:
                payload["runtime"].setdefault(
                    "generation",
                    {},
                )["seed"] = request.speech_seed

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

        return audio_parts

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

        audio_parts = self._synthesize_parts(
            request
        )

        if len(audio_parts) == 1:
            audio = audio_parts[0]
        else:
            audio = _concat_wav_chunks(audio_parts)

        return self._write_output(
            audio,
            request.companion_id,
        )

    def synthesize_streaming(
        self,
        request: SpeechSynthesisRequest,
        on_chunk,
    ) -> str | None:
        """
        Synthesize chunk-by-chunk, handing each WAV to on_chunk early.

        Each chunk is written to its own WAV file and passed to
        on_chunk(path) as soon as it is synthesized, so playback of
        chunk 1 can begin while chunk 2 is still being generated.
        on_chunk returns True when the callback takes playback
        ownership of the file.

        Returns None when every chunk was accepted by on_chunk (the
        caller owns nothing further to play). If on_chunk never takes
        ownership (returns falsy for the first chunk), this falls
        back to the blocking contract: the full reply is stitched and
        written as one file and its path is returned. A callback that
        accepts the first chunk but fails mid-reply is treated as
        partial delivery: remaining chunks are still synthesized and
        offered, and None is returned (what played, played).

        A synthesis error after playback already started is swallowed
        (the loop breaks): once at least one chunk was accepted, later
        chunk failures do not revoke the partial audio already played.
        """
        if not isinstance(
            request,
            SpeechSynthesisRequest,
        ):
            raise TypeError(
                "request must be a "
                "SpeechSynthesisRequest"
            )

        if not callable(on_chunk):
            raise TypeError(
                "on_chunk must be callable"
            )

        self.last_stream_continuous = False

        if self.token_streaming:
            handled, result = self._synthesize_token_stream(
                request,
                on_chunk,
            )
            if handled:
                return result

        chunks = _split_speech_chunks(
            request.text,
            max_words=self._chunk_word_bound(),
        )

        accepted_any = False
        callback_owns = None
        pending_parts: list[bytes] = []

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

            if request.speech_seed is not None:
                payload["runtime"].setdefault(
                    "generation",
                    {},
                )["seed"] = request.speech_seed

            try:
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

                wav = _wav_bytes(response)
            except RuntimeError:
                if accepted_any:
                    # Partial delivery: earlier chunks already played
                    # or are queued. Do not fail the whole turn.
                    break
                raise

            if callback_owns is False:
                # Callback declined chunk 1; collect for concat.
                pending_parts.append(wav)
                continue

            path = self._write_output(
                wav,
                request.companion_id,
            )

            accepted = bool(on_chunk(path))

            if accepted:
                accepted_any = True
                callback_owns = True
            else:
                if not accepted_any:
                    callback_owns = False
                    pending_parts.append(wav)
                # Callback stopped accepting mid-reply: remaining
                # chunks keep being offered but are not re-offered
                # for concat (partial audio already played).
                else:
                    break

        if callback_owns is True or (
            accepted_any and not pending_parts
        ):
            return None

        if not pending_parts:
            return None

        if len(pending_parts) == 1:
            audio = pending_parts[0]
        else:
            audio = _concat_wav_chunks(pending_parts)

        return self._write_output(
            audio,
            request.companion_id,
        )
