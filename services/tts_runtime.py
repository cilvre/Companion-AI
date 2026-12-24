"""Resident Qwen runtime model, synthesis, and WAV encoding."""

import os
from io import BytesIO
from pathlib import Path
from threading import RLock

from tts_constants import (
    DEFAULT_ATTENTION,
    DEFAULT_DELIVERY_EMOTION,
    DEFAULT_DEVICE,
    DEFAULT_DTYPE,
    EMOTION_INSTRUCT_MAP,
)
from tts_errors import (
    QwenRuntimeModelMismatch,
    QwenRuntimeSynthesisError,
    QwenVoiceAssetError,
    QwenVoiceAssetNotFound,
)
from tts_validation import (
    _required_text,
)
from tts_provisioning import (
    parse_provisioning_request,
)
from tts_voice_assets import (
    QwenVoiceAssetStore,
)
from tts_request import (
    parse_runtime_request,
)
from tts_model_resolution import (
    apply_roc_miopen_defaults,
    resolve_model_device,
    resolve_model_dtype,
)


def _release_cuda_cache():
    """
    Return unused CUDA allocator blocks to the driver.

    Called after every synthesis (success or failure). The PyTorch
    caching allocator retains a high-water mark of the largest request;
    on an 8 GB card sharing the GPU with the chat model, that retained
    pool starves the next generation and every later request fails
    with CUDA OOM. Measured 2026-11-07 (spike): empty_cache after each
    synthesis costs no measurable latency and keeps the resident
    footprint constant regardless of request history.
    """

    try:
        import torch
    except ImportError:
        return

    try:
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def load_qwen_runtime_model(
    model_path,
    *,
    attention=DEFAULT_ATTENTION,
    device=DEFAULT_DEVICE,
    dtype=DEFAULT_DTYPE,
):
    """
    Load the resident Qwen Base model on the configured PyTorch device.

    Imports deliberately occur here so importing this service module for unit
    tests does not require qwen_tts or a GPU-enabled PyTorch installation in
    the main Companion AI venv.
    """

    import torch
    from qwen_tts import (
        Qwen3TTSModel,
    )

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

    resolved_device = (
        resolve_model_device(
            device,
            cuda_available=(
                torch.cuda.is_available()
            ),
        )
    )

    resolved_dtype = (
        resolve_model_dtype(
            dtype,
            device=resolved_device,
        )
    )

    torch_dtypes = {
        "bfloat16": torch.bfloat16,
        "float16": torch.float16,
        "float32": torch.float32,
    }

    kwargs = {
        "device_map": resolved_device,
        "dtype": torch_dtypes[
            resolved_dtype
        ],
    }

    if attention is not None:
        kwargs[
            "attn_implementation"
        ] = attention

    return Qwen3TTSModel.from_pretrained(
        str(
            Path(model_path)
            .expanduser()
        ),
        **kwargs,
    )


def encode_wav_bytes(
    wav,
    sample_rate,
):
    """
    Encode one generated waveform as standard PCM-16 WAV bytes.
    """

    import soundfile

    if (
        isinstance(
            sample_rate,
            bool,
        )
        or not isinstance(
            sample_rate,
            int,
        )
        or sample_rate <= 0
    ):
        raise QwenRuntimeSynthesisError(
            "Qwen returned an invalid "
            "sample rate"
        )

    output = BytesIO()

    try:
        soundfile.write(
            output,
            wav,
            sample_rate,
            format="WAV",
            subtype="PCM_16",
        )
    except Exception as exc:
        raise QwenRuntimeSynthesisError(
            "Qwen output could not be "
            "encoded as WAV"
        ) from exc

    content = output.getvalue()

    if (
        len(content) < 12
        or content[:4] != b"RIFF"
        or content[8:12] != b"WAVE"
    ):
        raise QwenRuntimeSynthesisError(
            "Encoded Qwen output is not "
            "valid WAV data"
        )

    return content


class QwenRuntimeService:
    """
    Long-lived Qwen runtime synthesis service.

    One Base model remains resident. Canonical reference assets are loaded
    from disk and converted into full-ICL prompts only when first used.
    Prompt construction and GPU generation are serialized because the
    resident model is shared by all HTTP requests.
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
    ):
        if model is None:
            raise TypeError(
                "model is required"
            )

        self.model = model

        self.model_id = _required_text(
            model_id,
            field_name="model_id",
        )

        # The CustomVoice runtime synthesizes through the stored
        # speaker-embedding path and can apply instruct strings; the
        # Base runtime keeps the historical full-ICL path where the
        # emotion label is accepted but has no delivery effect.
        self.custom_voice_runtime = "CustomVoice" in (
            self.model_id
        )

        self.attention = _required_text(
            attention,
            field_name="attention",
        )

        self.device = (
            None
            if device is None
            else _required_text(
                device,
                field_name="device",
            )
        )

        self.dtype = (
            None
            if dtype is None
            else _required_text(
                dtype,
                field_name="dtype",
            )
        )

        self.resource_id = (
            None
            if resource_id is None
            else _required_text(
                resource_id,
                field_name="resource_id",
            )
        )

        if not isinstance(
            voice_store,
            QwenVoiceAssetStore,
        ):
            raise TypeError(
                "voice_store must be a "
                "QwenVoiceAssetStore"
            )

        if not callable(
            wav_encoder
        ):
            raise TypeError(
                "wav_encoder must be callable"
            )

        self.voice_store = voice_store
        self._wav_encoder = wav_encoder

        self._lock = RLock()

        self._prompt_cache = {}

    @property
    def cached_voice_count(
        self,
    ):
        with self._lock:
            return len(
                self._prompt_cache
            )

    def _prompt_for_voice_locked(
        self,
        voice_id,
    ):
        cached = (
            self._prompt_cache.get(
                voice_id
            )
        )

        if cached is not None:
            return cached

        asset = (
            self.voice_store.load(
                voice_id
            )
        )

        try:
            prompt = (
                self.model
                .create_voice_clone_prompt(
                    ref_audio=str(
                        asset.reference_audio
                    ),
                    ref_text=(
                        asset.reference_text
                    ),
                    x_vector_only_mode=False,
                )
            )
        except Exception as exc:
            raise QwenRuntimeSynthesisError(
                "Qwen full-ICL prompt could "
                f"not be created for {voice_id!r}"
            ) from exc

        if (
            not isinstance(
                prompt,
                list,
            )
            or len(prompt) != 1
        ):
            raise QwenRuntimeSynthesisError(
                "Qwen full-ICL prompt creation "
                "returned an unexpected result"
            )

        cached = (
            asset,
            prompt,
        )

        self._prompt_cache[
            voice_id
        ] = cached

        return cached

    def synthesize(
        self,
        payload,
    ):
        request = (
            parse_runtime_request(
                payload
            )
        )

        runtime = request[
            "runtime"
        ]

        if (
            runtime["model"]
            != self.model_id
        ):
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

        if (
            self.custom_voice_runtime
        ):
            with self._lock:
                try:
                    wavs, sample_rate = (
                        self._synthesize_xvec_locked(
                            request
                        )
                    )
                except (
                    QwenVoiceAssetNotFound,
                    QwenVoiceAssetError,
                ):
                    raise
                except Exception as exc:
                    raise QwenRuntimeSynthesisError(
                        "Qwen CustomVoice runtime"
                        " synthesis failed"
                    ) from exc
                finally:
                    _release_cuda_cache()

                return self._wav_encoder(
                    wavs[0],
                    sample_rate,
                )

        with self._lock:
            asset, prompt = (
                self
                ._prompt_for_voice_locked(
                    request[
                        "voice_id"
                    ]
                )
            )

            try:
                wavs, sample_rate = (
                    self.model
                    .generate_voice_clone(
                        text=request[
                            "text"
                        ],
                        language=(
                            asset.language
                        ),
                        voice_clone_prompt=(
                            prompt
                        ),
                        non_streaming_mode=True,
                        **runtime[
                            "generation"
                        ],
                    )
                )
            except Exception as exc:
                raise QwenRuntimeSynthesisError(
                    "Qwen runtime synthesis failed"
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
                    "Qwen runtime synthesis returned "
                    "an unexpected waveform result"
                )

            return self._wav_encoder(
                wavs[0],
                sample_rate,
            )

    def _synthesize_xvec_locked(
        self,
        request,
    ):
        """
        Synthesize on the CustomVoice runtime from a stored speaker
        embedding, optionally steering delivery with an instruct
        string resolved from the request emotion label.

        Deliberately uses the raw model generate path: the packaged
        generate_voice_clone API has no instruct parameter, and
        generate_custom_voice only accepts built-in speaker ids.
        Heavy imports stay inside the method so importing this module
        for unit tests needs neither qwen_tts nor CUDA PyTorch.
        """

        import numpy as np
        import torch
        from qwen_tts.inference.qwen3_tts_model import (
            VoiceClonePromptItem,
        )

        asset = (
            self.voice_store.load(
                request["voice_id"]
            )
        )

        if asset.speaker_embedding_path is None:
            raise QwenVoiceAssetError(
                "CustomVoice runtime requires a stored"
                " speaker embedding (xvec.npy) for"
                f" {request['voice_id']!r}; provision"
                " the voice through the Creator flow"
            )

        embedding = np.load(
            str(asset.speaker_embedding_path)
        )
        spk = torch.from_numpy(
            np.asarray(
                embedding,
                dtype="float32",
            )
        ).to(
            next(
                self.model.model.parameters()
            ).device
        )

        item = VoiceClonePromptItem(
            ref_code=None,
            ref_spk_embedding=spk,
            x_vector_only_mode=True,
            icl_mode=False,
            ref_text=None,
        )
        vcp = (
            self.model
            ._prompt_items_to_voice_clone_prompt(
                [item]
            )
        )

        input_ids = (
            self.model._tokenize_texts(
                [
                    self.model
                    ._build_assistant_text(
                        request["text"]
                    )
                ]
            )
        )

        instruct = EMOTION_INSTRUCT_MAP.get(
            request["emotion"] or ""
        ) or EMOTION_INSTRUCT_MAP[DEFAULT_DELIVERY_EMOTION]

        instruct_ids = None

        if instruct is not None:
            instruct_ids = [
                self.model._tokenize_texts(
                    [
                        self.model
                        ._build_instruct_text(
                            instruct
                        )
                    ]
                )[0]
            ]

        codes, _ = self.model.model.generate(
            input_ids=input_ids,
            instruct_ids=instruct_ids,
            voice_clone_prompt=vcp,
            languages=[asset.language],
            **request["runtime"]["generation"],
        )

        wavs, sample_rate = (
            self.model.model.speech_tokenizer.decode(
                [
                    {
                        "audio_codes": c,
                    }
                    for c in codes
                ]
            )
        )

        return (
            [
                np.asarray(w).squeeze()
                for w in wavs
            ],
            sample_rate,
        )

    def provision_voice(
        self,
        payload,
    ):
        """
        Provision provider-owned voice files without invoking the Qwen model.
        """

        request = (
            parse_provisioning_request(
                payload
            )
        )

        asset = (
            self.voice_store
            .provision(
                **request
            )
        )

        return {
            "provider_id": "qwen",
            "voice_id": (
                asset.voice_id
            ),
            # Whether the provisioned asset already carries the stored
            # speaker embedding the CustomVoice runtime synthesizes from.
            # False tells the Creator flow its extraction step still has
            # to run for this voice.
            "speaker_embedding": (
                asset.speaker_embedding_path is not None
            ),
        }

    def health_payload(
        self,
    ):
        return {
            "ready": True,
            "provider_id": "qwen",
            "model": self.model_id,
            "attention": self.attention,
            "device": self.device,
            "dtype": self.dtype,
            "resource_id": (
                self.resource_id
            ),
            "cached_voices": (
                self.cached_voice_count
            ),
            "custom_voice_runtime": (
                self.custom_voice_runtime
            ),
        }
