"""
External Qwen runtime speech service.

This process is intentionally separate from the main Companion AI runtime.
It owns qwen_tts, its PyTorch compute backend, the resident runtime model,
canonical Qwen voice assets, full-ICL prompt reconstruction, and WAV
encoding.

Ordinary synthesis does not perform VoiceDesign or provisioning.
"""

from argparse import ArgumentParser
from copy import deepcopy
from dataclasses import dataclass
from io import BytesIO
import json
import os
from pathlib import Path
import re
from threading import RLock


VOICE_ASSET_SCHEMA_VERSION = 1

DEFAULT_MODEL_ID = (
    "Qwen/Qwen3-TTS-12Hz-0.6B-Base"
)

DEFAULT_ATTENTION = "sdpa"

DEFAULT_DEVICE = "auto"

DEFAULT_DTYPE = "auto"

SUPPORTED_DTYPES = frozenset(
    {
        "auto",
        "bfloat16",
        "bf16",
        "float16",
        "fp16",
        "float32",
        "fp32",
    }
)

VOICE_ID_PATTERN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"
)

REQUEST_FIELDS = frozenset(
    {
        "text",
        "companion_id",
        "voice_id",
        "runtime",
    }
)

RUNTIME_FIELDS = frozenset(
    {
        "model",
        "attention",
        "generation",
    }
)

FORBIDDEN_GENERATION_FIELDS = frozenset(
    {
        "text",
        "language",
        "ref_audio",
        "ref_text",
        "x_vector_only_mode",
        "voice_clone_prompt",
        "non_streaming_mode",
    }
)


class QwenServiceRequestError(
    ValueError
):
    """
    The HTTP request does not satisfy the runtime synthesis contract.
    """


class QwenVoiceAssetNotFound(
    FileNotFoundError
):
    """
    The requested canonical Qwen voice asset does not exist.
    """


class QwenVoiceAssetError(
    ValueError
):
    """
    A canonical Qwen voice asset exists but is invalid.
    """


class QwenRuntimeModelMismatch(
    ValueError
):
    """
    Request configuration does not match the resident runtime model.
    """


class QwenRuntimeSynthesisError(
    RuntimeError
):
    """
    Qwen runtime synthesis failed after request validation.
    """


def _required_text(
    value,
    *,
    field_name,
):
    if not isinstance(
        value,
        str,
    ):
        raise QwenServiceRequestError(
            f"{field_name} must be a string"
        )

    value = value.strip()

    if not value:
        raise QwenServiceRequestError(
            f"{field_name} is required"
        )

    return value


def _voice_id(
    value,
):
    value = _required_text(
        value,
        field_name="voice_id",
    )

    if not VOICE_ID_PATTERN.fullmatch(
        value
    ):
        raise QwenServiceRequestError(
            "voice_id must contain only letters, "
            "numbers, dot, underscore, or hyphen "
            "and must begin with a letter or number"
        )

    if value in {
        ".",
        "..",
    }:
        raise QwenServiceRequestError(
            "voice_id is invalid"
        )

    return value


def _json_object(
    value,
    *,
    field_name,
):
    if not isinstance(
        value,
        dict,
    ):
        raise QwenServiceRequestError(
            f"{field_name} must be an object"
        )

    return deepcopy(
        value
    )


def _default_companion_data_home():
    configured = os.environ.get(
        "COMPANION_DATA_HOME"
    )

    if configured:
        return (
            Path(configured)
            .expanduser()
            .resolve()
        )

    xdg_data_home = os.environ.get(
        "XDG_DATA_HOME"
    )

    if xdg_data_home:
        return (
            Path(xdg_data_home)
            .expanduser()
            .resolve()
            / "companion-ai"
        )

    return (
        Path.home()
        / ".local"
        / "share"
        / "companion-ai"
    )


def default_voice_root():
    return (
        _default_companion_data_home()
        / "speech"
        / "qwen"
        / "voices"
    )


@dataclass(frozen=True)
class QwenVoiceAsset:
    voice_id: str
    reference_audio: Path
    reference_text: str
    language: str

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "voice_id",
            _voice_id(
                self.voice_id
            ),
        )

        audio = Path(
            self.reference_audio
        )

        object.__setattr__(
            self,
            "reference_audio",
            audio,
        )

        reference_text = (
            self.reference_text
        )

        if not isinstance(
            reference_text,
            str,
        ):
            raise QwenVoiceAssetError(
                "reference text must be a string"
            )

        reference_text = (
            reference_text.strip()
        )

        if not reference_text:
            raise QwenVoiceAssetError(
                "reference text is required"
            )

        object.__setattr__(
            self,
            "reference_text",
            reference_text,
        )

        language = self.language

        if not isinstance(
            language,
            str,
        ):
            raise QwenVoiceAssetError(
                "voice language must be a string"
            )

        language = language.strip()

        if not language:
            raise QwenVoiceAssetError(
                "voice language is required"
            )

        object.__setattr__(
            self,
            "language",
            language,
        )


class QwenVoiceAssetStore:
    """
    Durable canonical Qwen runtime voice assets.

    The durable format intentionally contains reference audio and its exact
    transcript rather than serialized qwen_tts prompt tensors. The external
    runtime model reconstructs and caches its own full-ICL prompt.
    """

    def __init__(
        self,
        root,
    ):
        self.root = (
            Path(root)
            .expanduser()
        )

    def voice_directory(
        self,
        voice_id,
    ):
        voice_id = _voice_id(
            voice_id
        )

        return (
            self.root
            / voice_id
        )

    def load(
        self,
        voice_id,
    ):
        voice_id = _voice_id(
            voice_id
        )

        voice_dir = (
            self.voice_directory(
                voice_id
            )
        )

        metadata_path = (
            voice_dir
            / "metadata.json"
        )

        reference_audio = (
            voice_dir
            / "reference.wav"
        )

        reference_text_path = (
            voice_dir
            / "reference.txt"
        )

        missing = [
            path.name
            for path in (
                metadata_path,
                reference_audio,
                reference_text_path,
            )
            if not path.is_file()
        ]

        if missing:
            raise QwenVoiceAssetNotFound(
                "Qwen voice asset is incomplete "
                f"for {voice_id!r}: "
                + ", ".join(
                    missing
                )
            )

        try:
            metadata = json.loads(
                metadata_path.read_text(
                    encoding="utf-8"
                )
            )
        except (
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise QwenVoiceAssetError(
                "Qwen voice metadata could "
                "not be read"
            ) from exc

        if not isinstance(
            metadata,
            dict,
        ):
            raise QwenVoiceAssetError(
                "Qwen voice metadata must "
                "be an object"
            )

        expected_fields = {
            "schema_version",
            "provider_id",
            "voice_id",
            "language",
        }

        unknown = (
            set(metadata)
            - expected_fields
        )

        missing_metadata = (
            expected_fields
            - set(metadata)
        )

        if unknown:
            raise QwenVoiceAssetError(
                "Unsupported Qwen voice metadata "
                "field: "
                + ", ".join(
                    sorted(
                        unknown
                    )
                )
            )

        if missing_metadata:
            raise QwenVoiceAssetError(
                "Qwen voice metadata is missing: "
                + ", ".join(
                    sorted(
                        missing_metadata
                    )
                )
            )

        if (
            metadata["schema_version"]
            != VOICE_ASSET_SCHEMA_VERSION
        ):
            raise QwenVoiceAssetError(
                "Unsupported Qwen voice asset "
                "schema_version"
            )

        if metadata["provider_id"] != "qwen":
            raise QwenVoiceAssetError(
                "Qwen voice metadata provider_id "
                "must be 'qwen'"
            )

        if metadata["voice_id"] != voice_id:
            raise QwenVoiceAssetError(
                "Qwen voice metadata voice_id "
                "does not match requested voice"
            )

        try:
            reference_text = (
                reference_text_path
                .read_text(
                    encoding="utf-8"
                )
            )
        except (
            OSError,
            UnicodeDecodeError,
        ) as exc:
            raise QwenVoiceAssetError(
                "Qwen voice reference transcript "
                "could not be read"
            ) from exc

        return QwenVoiceAsset(
            voice_id=voice_id,
            reference_audio=(
                reference_audio
            ),
            reference_text=(
                reference_text
            ),
            language=metadata[
                "language"
            ],
        )


def parse_runtime_request(
    payload,
):
    payload = _json_object(
        payload,
        field_name="request",
    )

    unknown = (
        set(payload)
        - REQUEST_FIELDS
    )

    missing = (
        REQUEST_FIELDS
        - set(payload)
    )

    if unknown:
        raise QwenServiceRequestError(
            "Unsupported synthesis request field: "
            + ", ".join(
                sorted(
                    unknown
                )
            )
        )

    if missing:
        raise QwenServiceRequestError(
            "Synthesis request is missing: "
            + ", ".join(
                sorted(
                    missing
                )
            )
        )

    text = _required_text(
        payload["text"],
        field_name="text",
    )

    companion_id = _required_text(
        payload["companion_id"],
        field_name="companion_id",
    )

    voice_id = _voice_id(
        payload["voice_id"]
    )

    runtime = _json_object(
        payload["runtime"],
        field_name="runtime",
    )

    unknown_runtime = (
        set(runtime)
        - RUNTIME_FIELDS
    )

    if unknown_runtime:
        raise QwenServiceRequestError(
            "Unsupported runtime field: "
            + ", ".join(
                sorted(
                    unknown_runtime
                )
            )
        )

    model = _required_text(
        runtime.get(
            "model"
        ),
        field_name="runtime.model",
    )

    attention = runtime.get(
        "attention"
    )

    if attention is not None:
        attention = _required_text(
            attention,
            field_name=(
                "runtime.attention"
            ),
        )

    generation = runtime.get(
        "generation",
        {},
    )

    generation = _json_object(
        generation,
        field_name=(
            "runtime.generation"
        ),
    )

    forbidden = (
        set(generation)
        & FORBIDDEN_GENERATION_FIELDS
    )

    if forbidden:
        raise QwenServiceRequestError(
            "runtime.generation may not "
            "override service-owned field: "
            + ", ".join(
                sorted(
                    forbidden
                )
            )
        )

    return {
        "text": text,
        "companion_id": (
            companion_id
        ),
        "voice_id": voice_id,
        "runtime": {
            "model": model,
            "attention": attention,
            "generation": generation,
        },
    }


def resolve_model_device(
    device,
    *,
    cuda_available,
):
    """
    Resolve a service deployment device without making CUDA mandatory.

    "auto" prefers CUDA when the installed PyTorch runtime exposes it and
    otherwise falls back to CPU. Explicit non-CUDA device strings are passed
    through so other PyTorch backends can be qualified independently.
    """

    if not isinstance(
        cuda_available,
        bool,
    ):
        raise TypeError(
            "cuda_available must be a boolean"
        )

    if not isinstance(
        device,
        str,
    ):
        raise TypeError(
            "device must be a string"
        )

    device = device.strip()

    if not device:
        raise ValueError(
            "device is required"
        )

    if device == "auto":
        return (
            "cuda:0"
            if cuda_available
            else "cpu"
        )

    if (
        device == "cuda"
        or device.startswith(
            "cuda:"
        )
    ):
        if not cuda_available:
            raise RuntimeError(
                "CUDA device was requested but "
                "the installed PyTorch runtime "
                "does not expose CUDA"
            )

    return device


def resolve_model_dtype(
    dtype,
    *,
    device,
):
    """
    Resolve model precision for the selected deployment device.

    CUDA defaults to bfloat16. CPU defaults to float32 for broad compatibility.
    Explicit dtype choices remain available for deployments that have been
    qualified separately.
    """

    if not isinstance(
        dtype,
        str,
    ):
        raise TypeError(
            "dtype must be a string"
        )

    dtype = dtype.strip().lower()

    if dtype not in SUPPORTED_DTYPES:
        raise ValueError(
            "dtype must be one of: "
            + ", ".join(
                sorted(
                    SUPPORTED_DTYPES
                )
            )
        )

    if dtype == "auto":
        if (
            device == "cuda"
            or device.startswith(
                "cuda:"
            )
        ):
            return "bfloat16"

        return "float32"

    aliases = {
        "bf16": "bfloat16",
        "fp16": "float16",
        "fp32": "float32",
    }

    return aliases.get(
        dtype,
        dtype,
    )


def resolve_model_resource_id(
    device,
    *,
    cuda_available,
    current_device=None,
    get_device_properties=None,
):
    """
    Resolve the stable compute-resource identity for a Qwen deployment.

    CUDA identity is read from PyTorch's own CUDA runtime after deployment
    device resolution. The UUID is normalized to the same provider-neutral
    resource_id convention used by Companion AI hardware telemetry.

    Non-CUDA backends return None until they have an equally stable,
    explicitly characterized resource identity.
    """

    resolved_device = (
        resolve_model_device(
            device,
            cuda_available=(
                cuda_available
            ),
        )
    )

    if not (
        resolved_device == "cuda"
        or resolved_device.startswith(
            "cuda:"
        )
    ):
        return None

    if not callable(
        get_device_properties
    ):
        raise TypeError(
            "get_device_properties must be "
            "callable for CUDA resource identity"
        )

    if resolved_device == "cuda":
        if not callable(
            current_device
        ):
            raise TypeError(
                "current_device must be callable "
                "for an unindexed CUDA device"
            )

        try:
            index = int(
                current_device()
            )
        except (
            TypeError,
            ValueError,
            RuntimeError,
        ):
            return None

    else:
        raw_index = (
            resolved_device
            .partition(":")[2]
        )

        try:
            index = int(
                raw_index
            )
        except ValueError:
            return None

        if index < 0:
            return None

    try:
        properties = (
            get_device_properties(
                index
            )
        )
    except (
        TypeError,
        ValueError,
        RuntimeError,
    ):
        return None

    uuid = getattr(
        properties,
        "uuid",
        None,
    )

    if uuid is None:
        return None

    uuid = str(
        uuid
    ).strip()

    if not uuid:
        return None

    if not uuid.startswith(
        "GPU-"
    ):
        uuid = (
            "GPU-"
            + uuid
        )

    return (
        "nvidia:"
        + uuid
    )


def resolve_cuda_device_for_resource_id(
    resource_id,
    *,
    cuda_available,
    device_count,
    get_device_properties,
):
    """
    Resolve one stable NVIDIA resource identity to the current CUDA index.

    Companion AI persists physical accelerator identity as
    ``nvidia:GPU-...`` rather than as a positional CUDA index. CUDA indexes
    are process/runtime enumeration details and may change independently of
    the durable configuration.

    This helper therefore enumerates the CUDA devices exposed to this
    service process, derives each device's stable resource identity through
    the same normalization used by health reporting, and returns the exact
    ``cuda:N`` device matching the configured identity.

    No fallback to another CUDA device is permitted.
    """

    if not isinstance(
        cuda_available,
        bool,
    ):
        raise TypeError(
            "cuda_available must be a boolean"
        )

    if not isinstance(
        resource_id,
        str,
    ):
        raise TypeError(
            "resource_id must be a string"
        )

    resource_id = resource_id.strip()

    if (
        not resource_id.startswith(
            "nvidia:GPU-"
        )
        or resource_id
        == "nvidia:GPU-"
    ):
        raise ValueError(
            "resource_id must be a stable "
            "NVIDIA GPU resource identity"
        )

    if not cuda_available:
        raise RuntimeError(
            "Configured NVIDIA resource was "
            "requested but the installed PyTorch "
            "runtime does not expose CUDA"
        )

    if not callable(
        device_count
    ):
        raise TypeError(
            "device_count must be callable"
        )

    if not callable(
        get_device_properties
    ):
        raise TypeError(
            "get_device_properties must be callable"
        )

    try:
        count = device_count()
    except (
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
        raise RuntimeError(
            "CUDA device inventory is unavailable"
        ) from exc

    if (
        isinstance(
            count,
            bool,
        )
        or not isinstance(
            count,
            int,
        )
        or count < 0
    ):
        raise RuntimeError(
            "CUDA device inventory returned "
            "an invalid device count"
        )

    matches = []

    for index in range(
        count
    ):
        candidate = (
            resolve_model_resource_id(
                f"cuda:{index}",
                cuda_available=True,
                get_device_properties=(
                    get_device_properties
                ),
            )
        )

        if candidate == resource_id:
            matches.append(
                index
            )

    if not matches:
        raise RuntimeError(
            "Configured NVIDIA resource is "
            "not available to this service"
        )

    if len(matches) != 1:
        raise RuntimeError(
            "Configured NVIDIA resource identity "
            "is ambiguous"
        )

    return (
        f"cuda:{matches[0]}"
    )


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
        }


def create_app(
    service,
):
    """
    Build the FastAPI transport around an already loaded runtime service.
    """

    if not isinstance(
        service,
        QwenRuntimeService,
    ):
        raise TypeError(
            "service must be a "
            "QwenRuntimeService"
        )

    from fastapi import (
        FastAPI,
        HTTPException,
        Response,
    )

    app = FastAPI(
        title="Companion AI Qwen TTS Service",
        version="1",
    )

    @app.get(
        "/health"
    )
    def health():
        return (
            service.health_payload()
        )

    @app.post(
        "/api/synthesize"
    )
    def synthesize(
        payload: dict,
    ):
        try:
            content = (
                service.synthesize(
                    payload
                )
            )

        except QwenVoiceAssetNotFound as exc:
            raise HTTPException(
                status_code=404,
                detail=str(exc),
            ) from exc

        except (
            QwenServiceRequestError,
            QwenVoiceAssetError,
        ) as exc:
            raise HTTPException(
                status_code=400,
                detail=str(exc),
            ) from exc

        except QwenRuntimeModelMismatch as exc:
            raise HTTPException(
                status_code=409,
                detail=str(exc),
            ) from exc

        except QwenRuntimeSynthesisError as exc:
            raise HTTPException(
                status_code=503,
                detail=str(exc),
            ) from exc

        return Response(
            content=content,
            media_type="audio/wav",
        )

    return app


def _parser():
    parser = ArgumentParser(
        description=(
            "Run the external Qwen runtime "
            "speech service."
        )
    )

    parser.add_argument(
        "--model-id",
        default=DEFAULT_MODEL_ID,
        help=(
            "Canonical runtime model identity "
            "expected in synthesis requests."
        ),
    )

    parser.add_argument(
        "--model-path",
        required=True,
        help=(
            "Local Qwen3-TTS Base model "
            "directory."
        ),
    )

    parser.add_argument(
        "--voice-root",
        default=str(
            default_voice_root()
        ),
        help=(
            "Root containing canonical Qwen "
            "voice asset directories."
        ),
    )

    parser.add_argument(
        "--device",
        default=DEFAULT_DEVICE,
        help=(
            "PyTorch model device. 'auto' "
            "prefers CUDA when available and "
            "otherwise uses CPU."
        ),
    )

    parser.add_argument(
        "--dtype",
        default=DEFAULT_DTYPE,
        choices=sorted(
            SUPPORTED_DTYPES
        ),
        help=(
            "Model dtype. 'auto' uses "
            "bfloat16 on CUDA and float32 "
            "otherwise."
        ),
    )

    parser.add_argument(
        "--attention",
        default=DEFAULT_ATTENTION,
        help=(
            "Attention implementation used "
            "while loading Qwen."
        ),
    )

    parser.add_argument(
        "--host",
        default="127.0.0.1",
    )

    parser.add_argument(
        "--port",
        type=int,
        default=9000,
    )

    return parser


def main():
    args = (
        _parser()
        .parse_args()
    )

    if (
        args.port <= 0
        or args.port > 65535
    ):
        raise ValueError(
            "port must be between "
            "1 and 65535"
        )

    model_path = (
        Path(args.model_path)
        .expanduser()
    )

    if not model_path.is_dir():
        raise FileNotFoundError(
            "Qwen runtime model directory "
            f"not found: {model_path}"
        )

    print(
        "Loading Qwen runtime model:",
        args.model_id,
        flush=True,
    )

    print(
        "Model path:",
        model_path,
        flush=True,
    )

    import torch

    cuda_available = (
        torch.cuda.is_available()
    )

    resolved_device = (
        resolve_model_device(
            args.device,
            cuda_available=(
                cuda_available
            ),
        )
    )

    resolved_dtype = (
        resolve_model_dtype(
            args.dtype,
            device=resolved_device,
        )
    )

    resource_id = (
        resolve_model_resource_id(
            resolved_device,
            cuda_available=(
                cuda_available
            ),
            current_device=(
                torch.cuda.current_device
            ),
            get_device_properties=(
                torch.cuda
                .get_device_properties
            ),
        )
    )

    print(
        "Device:",
        resolved_device,
        flush=True,
    )

    print(
        "Dtype:",
        resolved_dtype,
        flush=True,
    )

    print(
        "Resource:",
        (
            resource_id
            if resource_id is not None
            else "unresolved"
        ),
        flush=True,
    )

    print(
        "Attention:",
        args.attention,
        flush=True,
    )

    model = load_qwen_runtime_model(
        model_path,
        attention=(
            args.attention
        ),
        device=resolved_device,
        dtype=resolved_dtype,
    )

    service = QwenRuntimeService(
        model=model,
        model_id=args.model_id,
        attention=args.attention,
        device=resolved_device,
        dtype=resolved_dtype,
        resource_id=resource_id,
        voice_store=(
            QwenVoiceAssetStore(
                args.voice_root
            )
        ),
    )

    app = create_app(
        service
    )

    import uvicorn

    print(
        "Qwen voice root:",
        service.voice_store.root,
        flush=True,
    )

    print(
        "Qwen TTS service:",
        f"http://{args.host}:{args.port}",
        flush=True,
    )

    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
    )


if __name__ == "__main__":
    main()
