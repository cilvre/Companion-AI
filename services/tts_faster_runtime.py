"""Faster Qwen3-TTS runtime engine for the TTS sidecar.

This is a second, optional engine for the same sidecar contract. It is
built on the MIT-licensed faster-qwen3-tts package, which captures the
decode step as CUDA graphs (CUDA on NVIDIA, HIP on AMD ROCm) and
supports true token-level audio streaming: audio fragments are yielded
during generation with a sliding-window codec decode that avoids the
chunk-boundary seams of word-level chunking.

The engine is deliberately isolated: faster-qwen3-tts depends on
qwen-tts-hf, a compatibility fork that must never coexist with the
qwen-tts==0.1.1 lock in the same venv. Operators run this engine from a
separate venv and select it with --runtime faster-qwen3-tts.
"""

import logging
import os
from threading import Lock

logger = logging.getLogger(__name__)

from tts_constants import (
    DEFAULT_DELIVERY_EMOTION,
    EMOTION_INSTRUCT_MAP,
)
from tts_errors import (
    QwenRuntimeModelMismatch,
    QwenRuntimeSynthesisError,
    QwenVoiceAssetError,
    QwenVoiceAssetNotFound,
)
from tts_model_resolution import (
    apply_roc_miopen_defaults,
)
from tts_request import (
    parse_runtime_request,
)
from tts_runtime import (
    _release_cuda_cache,
    encode_wav_bytes,
)


DEFAULT_STREAM_CHUNK_SIZE = 8


def load_faster_runtime_model(
    model_path,
    *,
    device="cuda",
    dtype="float16",
    attention="sdpa",
    max_seq_len=2048,
    backend="torch",
    quant="BF16",
    model_id=None,
):
    """
    Load a faster-qwen3-tts runtime model.

    Two native backends:

    - "torch": CUDA-graph (ROCm-graph on AMD) capture. Imports
      deliberately occur here so importing this module for unit tests
      does not require faster_qwen3_tts or a GPU-enabled PyTorch
      installation. The torch backend keeps device="cuda" on AMD as
      well: ROCm PyTorch reuses the torch.cuda API, including the
      graph APIs used for capture.
    - "ggml": qwentts.cpp native runtime (Metal on Apple Silicon,
      CUDA, HIP). The GGML engine owns its own device selection, so
      the torch-only arguments (device/dtype/attn/max_seq_len) are
      not forwarded; quant selects the GGUF quantization resolved
      from Serveurperso/Qwen3-TTS-GGUF.
    """

    from faster_qwen3_tts import (
        FasterQwen3TTS,
    )

    if backend == "ggml":
        # GGML resolves quantized GGUFs from the public GGUF repo
        # by model id; the local torch snapshot path is not used.
        model = (
            FasterQwen3TTS.from_pretrained(
                str(model_id or model_path),
                backend="ggml",
                quant=quant,
            )
        )

        return model

    import torch

    apply_roc_miopen_defaults(
        os.environ,
        hip_available=bool(
            getattr(
                getattr(torch, "version", None),
                "hip",
                None,
            )
        ),
    )

    model = (
        FasterQwen3TTS.from_pretrained(
            str(model_path),
            device=device,
            dtype=dtype,
            attn_implementation=attention,
            max_seq_len=max_seq_len,
        )
    )

    model.warmup()

    return model


def _pcm16_bytes(
    audio,
):
    """
    Convert one float32 waveform fragment to little-endian PCM-16.
    """

    import numpy as np

    scaled = (
        np.clip(
            np.asarray(
                audio,
                dtype="float32",
            ),
            -1.0,
            1.0,
        )
        * 32767.0
    )

    return (
        scaled
        .astype(
            "<i2"
        )
        .tobytes()
    )


class FasterQwenRuntimeService:
    """
    Long-lived faster-qwen3-tts synthesis service.

    Mirrors the QwenRuntimeService contract (synthesize,
    provision_voice, health_payload) and adds synthesize_stream,
    which yields NDJSON events for token-level audio streaming.
    Voice assets are the same canonical store: cloning uses the
    stored x-vector speaker embedding as a precomputed prompt, so
    provisioning is engine-independent.
    """

    def __init__(
        self,
        *,
        model,
        model_id,
        attention,
        voice_store,
        wav_encoder=encode_wav_bytes,
        device=None,
        dtype=None,
        resource_id=None,
        stream_chunk_size=DEFAULT_STREAM_CHUNK_SIZE,
        backend="torch",
    ):
        if model is None:
            raise TypeError(
                "model is required"
            )

        self.model = model

        self.model_id = str(model_id)

        self.attention = str(attention)

        self.voice_store = voice_store

        self._wav_encoder = wav_encoder

        self.device = device

        self.dtype = dtype

        self.backend = str(backend)

        self.resource_id = resource_id

        if (
            isinstance(
                stream_chunk_size,
                bool,
            )
            or not isinstance(
                stream_chunk_size,
                int,
            )
            or stream_chunk_size < 1
        ):
            raise ValueError(
                "stream_chunk_size must be a"
                " positive integer"
            )

        self.stream_chunk_size = stream_chunk_size

        # Plain Lock, not RLock: the stream generator holds this
        # across its yields (whole-stream exclusivity is required -
        # two interleaved generations would corrupt the shared CUDA
        # graph buffers), and a suspended generator can be closed on
        # a foreign thread at shutdown. RLock.release() raises
        # 'cannot release un-acquired lock' there; Lock.release() is
        # thread-agnostic by design. Nothing in this class re-enters
        # the lock, so the RLock guarantee was never needed.
        self._lock = Lock()

    @property
    def engine(self):
        return "faster-qwen3-tts"

    def _validated_request(
        self,
        payload,
    ):
        """
        Parse and validate a synthesis request eagerly.

        Runs before any generator is returned so transport layers can
        still map failures to HTTP status codes.
        """

        request = (
            parse_runtime_request(
                payload
            )
        )

        runtime = request["runtime"]

        if runtime["model"] != self.model_id:
            raise QwenRuntimeModelMismatch(
                "Requested runtime model "
                f"{runtime['model']!r} does not "
                "match resident model "
                f"{self.model_id!r}"
            )

        requested_attention = (
            runtime["attention"]
        )

        if (
            requested_attention is not None
            and requested_attention
            != self.attention
        ):
            raise QwenRuntimeModelMismatch(
                "Requested attention implementation "
                f"{requested_attention!r} does not "
                "match resident implementation "
                f"{self.attention!r}"
            )

        asset = self.voice_store.load(
            request["voice_id"]
        )

        if asset.speaker_embedding_path is None:
            raise QwenVoiceAssetError(
                "faster-qwen3-tts runtime requires"
                " a stored speaker embedding"
                " (xvec.npy) for"
                f" {request['voice_id']!r};"
                " provision the voice through"
                " the Creator flow"
            )

        request["asset"] = asset

        return request

    def _voice_clone_prompt(
        self,
        asset,
    ):
        """
        Build the precomputed x-vector prompt dict for one asset.

        The wrapper accepts the lower-level dict form directly, which
        skips reference-audio encoding on every request.
        """

        import numpy as np
        import torch

        embedding = np.load(
            str(asset.speaker_embedding_path)
        )

        spk = torch.from_numpy(
            np.asarray(
                embedding,
                dtype="float32",
            )
        ).to(self.model.device)

        return {
            "ref_spk_embedding": [spk],
        }

    def _clone_kwargs(self, request):
        """
        Voice-clone kwargs for the active native backend.

        Torch backend: the precomputed x-vector prompt dict (skips
        reference-audio encoding per request). GGML backend: the
        raw embedding as ref_spk_emb with xvec_only=True - the GGML
        adapter cannot consume torch prompt objects, and qwentts.cpp
        takes the speaker embedding as a flat float32 numpy array.
        """

        asset = request["asset"]

        if self.backend == "ggml":
            import numpy as np

            embedding = np.load(
                str(asset.speaker_embedding_path)
            )

            return {
                "ref_spk_emb": np.asarray(
                    embedding,
                    dtype="float32",
                ),
                "xvec_only": True,
            }

        return {
            "voice_clone_prompt": (
                self._voice_clone_prompt(asset)
            ),
        }

    def _generation_kwargs(
        self,
        request,
    ):
        """
        Generation kwargs for the wrapper, with the seed applied.

        The upstream qwen-tts engine accepts a seed kwarg on its
        generate path; the faster-qwen3-tts wrapper does not, so the
        seed is applied to torch directly (CPU and every CUDA device,
        which covers ROCm) and removed from the forwarded kwargs.
        Sampling stays reproducible in spirit: the decode is the only
        consumer of randomness after prompt preparation.
        """

        generation = dict(
            request["runtime"]["generation"]
        )

        seed = generation.pop("seed", None)

        if seed is not None:
            import torch

            value = int(seed)
            torch.manual_seed(value)

            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(value)

        return generation

    def _instruct_for_request(
        self,
        request,
    ):
        if self.backend == "ggml":
            # qwentts.cpp rejects instruct on the base model, and
            # the clone path always runs the base model with an
            # x-vector prompt. Emotion styling is therefore not
            # available on GGML; omit instruct entirely rather
            # than fail the request.
            return None

        return (
            EMOTION_INSTRUCT_MAP.get(
                request["emotion"] or ""
            )
            or EMOTION_INSTRUCT_MAP[
                DEFAULT_DELIVERY_EMOTION
            ]
        )

    def synthesize(
        self,
        payload,
    ):
        """
        Blocking synthesis returning one complete WAV payload.
        """

        request = self._validated_request(
            payload
        )

        with self._lock:
            try:
                wavs, sample_rate = (
                    self.model
                    .generate_voice_clone(
                        text=request["text"],
                        language=(
                            request[
                                "asset"
                            ].language
                        ),
                        instruct=(
                            self._instruct_for_request(
                                request
                            )
                        ),
                        **self._clone_kwargs(
                            request
                        ),
                        **self._generation_kwargs(
                            request
                        ),
                    )
                )
            except (
                QwenVoiceAssetNotFound,
                QwenVoiceAssetError,
            ):
                raise
            except Exception as exc:
                raise (
                    QwenRuntimeSynthesisError(
                        "faster-qwen3-tts"
                        " synthesis failed"
                    )
                ) from exc
            finally:
                _release_cuda_cache()

        if (
            not isinstance(
                wavs,
                list,
            )
            or len(wavs) != 1
        ):
            raise QwenRuntimeSynthesisError(
                "faster-qwen3-tts returned an"
                " unexpected waveform result"
            )

        return self._wav_encoder(
            wavs[0],
            sample_rate,
        )

    def synthesize_stream(
        self,
        payload,
    ):
        """
        Validate a request and return an NDJSON event generator.

        Events: a single meta event (sample rate and PCM format),
        audio events carrying base64 PCM-16 fragments in order, then
        a done event. Validation happens eagerly so the transport can
        map failures to status codes; generation errors after the
        stream starts surface as error events.
        """

        request = self._validated_request(
            payload
        )

        return self._stream_events(request)

    def _stream_events(
        self,
        request,
    ):
        import base64

        with self._lock:
            try:
                stream = (
                    self.model
                    .generate_voice_clone_streaming(
                        text=request["text"],
                        language=(
                            request[
                                "asset"
                            ].language
                        ),
                        instruct=(
                            self._instruct_for_request(
                                request
                            )
                        ),
                        chunk_size=(
                            self.stream_chunk_size
                        ),
                        **self._clone_kwargs(
                            request
                        ),
                        **self._generation_kwargs(
                            request
                        ),
                    )
                )

                first = True

                for (
                    audio_chunk,
                    sample_rate,
                    _timing,
                ) in stream:
                    if first:
                        yield {
                            "type": "meta",
                            "sample_rate": int(
                                sample_rate
                            ),
                            "format": "pcm_s16le",
                        }
                        first = False

                    yield {
                        "type": "audio",
                        "data_b64": (
                            base64.b64encode(
                                _pcm16_bytes(
                                    audio_chunk
                                )
                            )
                            .decode("ascii")
                        ),
                    }

                if first:
                    yield {
                        "type": "meta",
                        "sample_rate": int(
                            self.model.sample_rate
                        ),
                        "format": "pcm_s16le",
                    }

                yield {"type": "done"}

            except (
                QwenVoiceAssetNotFound,
                QwenVoiceAssetError,
            ) as exc:
                yield {
                    "type": "error",
                    "detail": str(exc),
                }
            except Exception as exc:
                logger.exception(
                    "faster-qwen3-tts streaming failed"
                )
                yield {
                    "type": "error",
                    "detail": (
                        "faster-qwen3-tts"
                        " streaming failed: "
                        f"{type(exc).__name__}: {exc}"
                    ),
                }
            finally:
                _release_cuda_cache()

    def provision_voice(
        self,
        payload,
    ):
        """
        Provision voice files without invoking the model.

        Identical contract to QwenRuntimeService.provision_voice:
        voices are engine-independent canonical assets.
        """

        from tts_provisioning import (
            parse_provisioning_request,
        )

        request = (
            parse_provisioning_request(
                payload
            )
        )

        asset = (
            self.voice_store
            .provision(**request)
        )

        return {
            "provider_id": "qwen",
            "voice_id": asset.voice_id,
            "speaker_embedding": (
                asset.speaker_embedding_path
                is not None
            ),
        }

    def health_payload(
        self,
    ):
        return {
            "ready": True,
            "provider_id": "qwen",
            "engine": self.engine,
            "streaming": True,
            "model": self.model_id,
            "attention": self.attention,
            "device": self.device,
            "dtype": self.dtype,
            "backend": self.backend,
            "resource_id": self.resource_id,
            "stream_chunk_size": (
                self.stream_chunk_size
            ),
        }
