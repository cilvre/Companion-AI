"""Command-line entrypoint for the Qwen TTS sidecar."""

from argparse import ArgumentParser
from pathlib import Path

from tts_constants import (
    DEFAULT_ATTENTION,
    DEFAULT_DEVICE,
    DEFAULT_DTYPE,
    DEFAULT_MODEL_ID,
    SUPPORTED_DTYPES,
)
from tts_voice_assets import (
    QwenVoiceAssetStore,
    default_voice_root,
)
from tts_model_resolution import (
    resolve_model_device,
    resolve_model_dtype,
    resolve_model_resource_id,
)
from tts_runtime import (
    QwenRuntimeService,
    load_qwen_runtime_model,
)
from tts_http_app import (
    create_app,
)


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

    hip_available = (
        getattr(
            torch.version,
            "hip",
            None,
        )
        is not None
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
