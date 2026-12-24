"""
External Qwen VoiceDesign generation service.

This process is intentionally separate from the ordinary Qwen runtime speech
service. It owns one resident VoiceDesign model and performs temporary preview
generation only.

It does not own companion canon, canonical voice identity, runtime delivery
assets, candidate acceptance, or provisioning.
"""

from argparse import ArgumentParser
from copy import deepcopy
from pathlib import Path
from threading import RLock

from services.qwen_tts_service import (
    DEFAULT_ATTENTION,
    DEFAULT_DEVICE,
    DEFAULT_DTYPE,
    SUPPORTED_DTYPES,
    encode_wav_bytes,
    resolve_cuda_device_for_resource_id,
    resolve_gcn_arch_name,
    resolve_model_device,
    resolve_model_dtype,
    resolve_model_resource_id,
)


DEFAULT_MODEL_ID = (
    "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
)

DEFAULT_PORT = 9001

REQUEST_FIELDS = frozenset(
    {
        "text",
        "instruct",
        "language",
        "voice_design",
    }
)

VOICE_DESIGN_FIELDS = frozenset(
    {
        "model",
        "attention",
        "generation",
    }
)

FORBIDDEN_GENERATION_FIELDS = frozenset(
    {
        "text",
        "instruct",
        "language",
        "non_streaming_mode",
    }
)


class QwenVoiceDesignRequestError(
    ValueError
):
    """
    The HTTP request does not satisfy the VoiceDesign generation contract.
    """


class QwenVoiceDesignModelMismatch(
    ValueError
):
    """
    Requested VoiceDesign configuration does not match the resident model.
    """


class QwenVoiceDesignGenerationError(
    RuntimeError
):
    """
    Qwen VoiceDesign generation failed after request validation.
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
        raise QwenVoiceDesignRequestError(
            f"{field_name} must be a string"
        )

    value = value.strip()

    if not value:
        raise QwenVoiceDesignRequestError(
            f"{field_name} is required"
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
        raise QwenVoiceDesignRequestError(
            f"{field_name} must be an object"
        )

    return deepcopy(
        value
    )


def parse_voice_design_request(
    payload,
):
    """
    Validate one VoiceDesign generation request.

    The service owns text/instruction/language placement and non-streaming
    operation. Provider generation tuning remains configurable without
    allowing callers to replace those service-owned inputs.
    """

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
        raise QwenVoiceDesignRequestError(
            "Unsupported VoiceDesign request field: "
            + ", ".join(
                sorted(
                    unknown
                )
            )
        )

    if missing:
        raise QwenVoiceDesignRequestError(
            "VoiceDesign request is missing: "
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

    instruct = _required_text(
        payload["instruct"],
        field_name="instruct",
    )

    language = _required_text(
        payload["language"],
        field_name="language",
    )

    voice_design = _json_object(
        payload["voice_design"],
        field_name="voice_design",
    )

    unknown_voice_design = (
        set(voice_design)
        - VOICE_DESIGN_FIELDS
    )

    if unknown_voice_design:
        raise QwenVoiceDesignRequestError(
            "Unsupported voice_design field: "
            + ", ".join(
                sorted(
                    unknown_voice_design
                )
            )
        )

    model = _required_text(
        voice_design.get(
            "model"
        ),
        field_name="voice_design.model",
    )

    attention = voice_design.get(
        "attention"
    )

    if attention is not None:
        attention = _required_text(
            attention,
            field_name=(
                "voice_design.attention"
            ),
        )

    generation = voice_design.get(
        "generation",
        {},
    )

    generation = _json_object(
        generation,
        field_name=(
            "voice_design.generation"
        ),
    )

    forbidden = (
        set(generation)
        & FORBIDDEN_GENERATION_FIELDS
    )

    if forbidden:
        raise QwenVoiceDesignRequestError(
            "voice_design.generation may not "
            "override service-owned field: "
            + ", ".join(
                sorted(
                    forbidden
                )
            )
        )

    return {
        "text": text,
        "instruct": instruct,
        "language": language,
        "voice_design": {
            "model": model,
            "attention": attention,
            "generation": generation,
        },
    }


def load_qwen_voice_design_model(
    model_path,
    *,
    attention=DEFAULT_ATTENTION,
    device=DEFAULT_DEVICE,
    dtype=DEFAULT_DTYPE,
):
    """
    Load one resident Qwen VoiceDesign model.

    Imports occur here so the main Companion AI Python environment does not
    need qwen_tts or GPU-enabled PyTorch merely to import application code.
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
            gcn_arch_name=(
                resolve_gcn_arch_name(
                    current_device=(
                        torch.cuda.current_device
                    ),
                    get_device_properties=(
                        torch.cuda
                        .get_device_properties
                    ),
                )
                if torch.cuda.is_available()
                else None
            ),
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


class QwenVoiceDesignService:
    """
    Long-lived Qwen VoiceDesign preview generator.

    One VoiceDesign model remains resident. Each request produces exactly one
    WAV preview from one text/instruction/language tuple.

    Temporary candidate identity and storage belong to the provider adapter
    above this service rather than to this model process.
    """

    def __init__(
        self,
        *,
        model,
        model_id,
        attention,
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

        if not callable(
            wav_encoder
        ):
            raise TypeError(
                "wav_encoder must be callable"
            )

        self._wav_encoder = wav_encoder
        self._lock = RLock()

    def generate(
        self,
        payload,
    ):
        request = (
            parse_voice_design_request(
                payload
            )
        )

        voice_design = request[
            "voice_design"
        ]

        if (
            voice_design["model"]
            != self.model_id
        ):
            raise QwenVoiceDesignModelMismatch(
                "Requested VoiceDesign model "
                f"{voice_design['model']!r} does not "
                "match resident model "
                f"{self.model_id!r}"
            )

        requested_attention = (
            voice_design[
                "attention"
            ]
        )

        if (
            requested_attention is not None
            and requested_attention
            != self.attention
        ):
            raise QwenVoiceDesignModelMismatch(
                "Requested attention implementation "
                f"{requested_attention!r} does not "
                "match resident implementation "
                f"{self.attention!r}"
            )

        with self._lock:
            try:
                wavs, sample_rate = (
                    self.model
                    .generate_voice_design(
                        text=request[
                            "text"
                        ],
                        instruct=request[
                            "instruct"
                        ],
                        language=request[
                            "language"
                        ],
                        non_streaming_mode=True,
                        **voice_design[
                            "generation"
                        ],
                    )
                )
            except Exception as exc:
                raise QwenVoiceDesignGenerationError(
                    "Qwen VoiceDesign generation failed"
                ) from exc

            if (
                not isinstance(
                    wavs,
                    list,
                )
                or len(wavs) != 1
            ):
                raise QwenVoiceDesignGenerationError(
                    "Qwen VoiceDesign returned "
                    "an unexpected waveform result"
                )

            try:
                return self._wav_encoder(
                    wavs[0],
                    sample_rate,
                )
            except Exception as exc:
                raise QwenVoiceDesignGenerationError(
                    "Qwen VoiceDesign output could "
                    "not be encoded as WAV"
                ) from exc

    def health_payload(
        self,
    ):
        return {
            "ready": True,
            "provider_id": "qwen",
            "service_role": (
                "voice_design"
            ),
            "model": self.model_id,
            "attention": self.attention,
            "device": self.device,
            "dtype": self.dtype,
            "resource_id": (
                self.resource_id
            ),
        }


def create_app(
    service,
):
    """
    Build the FastAPI transport around one loaded VoiceDesign service.
    """

    if not isinstance(
        service,
        QwenVoiceDesignService,
    ):
        raise TypeError(
            "service must be a "
            "QwenVoiceDesignService"
        )

    from fastapi import (
        FastAPI,
        HTTPException,
        Response,
    )

    app = FastAPI(
        title=(
            "Companion AI Qwen VoiceDesign Service"
        ),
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
        "/api/voice-design"
    )
    def generate(
        payload: dict,
    ):
        try:
            content = (
                service.generate(
                    payload
                )
            )

        except QwenVoiceDesignRequestError as exc:
            raise HTTPException(
                status_code=400,
                detail=str(exc),
            ) from exc

        except QwenVoiceDesignModelMismatch as exc:
            raise HTTPException(
                status_code=409,
                detail=str(exc),
            ) from exc

        except QwenVoiceDesignGenerationError as exc:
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
            "Run the external Qwen VoiceDesign "
            "preview generation service."
        )
    )

    parser.add_argument(
        "--model-id",
        default=DEFAULT_MODEL_ID,
        help=(
            "Canonical VoiceDesign model identity "
            "expected in generation requests."
        ),
    )

    parser.add_argument(
        "--model-path",
        required=True,
        help=(
            "Local Qwen3-TTS VoiceDesign "
            "model directory."
        ),
    )

    compute_target = (
        parser.add_mutually_exclusive_group()
    )

    compute_target.add_argument(
        "--device",
        default=DEFAULT_DEVICE,
        help=(
            "PyTorch model device. 'auto' "
            "prefers CUDA when available and "
            "otherwise uses CPU. Use explicit "
            "'cpu' for configured CPU execution."
        ),
    )

    compute_target.add_argument(
        "--resource-id",
        default=None,
        help=(
            "Stable accelerator identity in "
            "nvidia:GPU-... form (rocm:GPU-... "
            "on HIP runtimes). The service "
            "resolves it to the current CUDA "
            "device index without falling back "
            "to another accelerator."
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
            "while loading Qwen VoiceDesign."
        ),
    )

    parser.add_argument(
        "--host",
        default="127.0.0.1",
    )

    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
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
            "Qwen VoiceDesign model directory "
            f"not found: {model_path}"
        )

    print(
        "Loading Qwen VoiceDesign model:",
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

    hip_available = (
        getattr(
            torch.version,
            "hip",
            None,
        )
        is not None
    )

    if args.resource_id is not None:
        resolved_device = (
            resolve_cuda_device_for_resource_id(
                args.resource_id,
                cuda_available=(
                    cuda_available
                ),
                hip_available=(
                    hip_available
                ),
                device_count=(
                    torch.cuda.device_count
                ),
                get_device_properties=(
                    torch.cuda
                    .get_device_properties
                ),
            )
        )
    else:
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
            gcn_arch_name=(
                resolve_gcn_arch_name(
                    current_device=(
                        torch.cuda.current_device
                    ),
                    get_device_properties=(
                        torch.cuda
                        .get_device_properties
                    ),
                )
                if cuda_available
                else None
            ),
        )
    )

    resource_id = (
        resolve_model_resource_id(
            resolved_device,
            cuda_available=(
                cuda_available
            ),
            hip_available=(
                hip_available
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

    model = (
        load_qwen_voice_design_model(
            model_path,
            attention=(
                args.attention
            ),
            device=resolved_device,
            dtype=resolved_dtype,
        )
    )

    service = QwenVoiceDesignService(
        model=model,
        model_id=args.model_id,
        attention=args.attention,
        device=resolved_device,
        dtype=resolved_dtype,
        resource_id=resource_id,
    )

    app = create_app(
        service
    )

    import uvicorn

    print(
        "Qwen VoiceDesign service:",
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
