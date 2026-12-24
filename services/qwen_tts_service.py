"""
External Qwen runtime speech service.

This process is intentionally separate from the main Companion AI runtime.
It owns qwen_tts, its PyTorch compute backend, the resident runtime model,
canonical Qwen voice assets, full-ICL prompt reconstruction, and WAV
encoding.

Ordinary synthesis does not perform VoiceDesign or provisioning.
"""

import sys
from pathlib import Path

# This module runs both as a script (the supervisor launches it by
# literal path) and as `services.qwen_tts_service`; sibling tts_* modules
# must be importable in both modes.
_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from tts_constants import (
    VOICE_ASSET_SCHEMA_VERSION,
    PROVISIONING_RECEIPT_SCHEMA_VERSION,
    PROVISIONING_RECEIPT_FILENAME,
    PROVISIONING_REQUEST_FIELDS,
    SUPPORTED_PROVISIONING_MEDIA_TYPES,
    DEFAULT_MODEL_ID,
    DEFAULT_ATTENTION,
    DEFAULT_DEVICE,
    DEFAULT_DTYPE,
    SUPPORTED_DTYPES,
    VOICE_ID_PATTERN,
    REQUEST_FIELDS,
    OPTIONAL_REQUEST_FIELDS,
    EMOTION_INSTRUCT_MAP,
    DEFAULT_DELIVERY_EMOTION,
    RUNTIME_FIELDS,
    FORBIDDEN_GENERATION_FIELDS,
)
from tts_errors import (
    QwenServiceRequestError,
    QwenVoiceAssetNotFound,
    QwenVoiceAssetError,
    QwenVoiceProvisioningConflict,
    QwenVoiceProvisioningError,
    QwenRuntimeModelMismatch,
    QwenRuntimeSynthesisError,
)
from tts_validation import (
    _required_text,
    _voice_id,
    _json_object,
    _operation_id,
)
from tts_provisioning import (
    _provisioning_media_type,
    _provisioning_audio,
    _provisioned_voice_id,
    _provisioning_source_digest,
    parse_provisioning_request,
)
from tts_voice_assets import (
    _default_companion_data_home,
    default_voice_root,
    QwenVoiceAsset,
    QwenVoiceAssetStore,
)
from tts_request import (
    parse_runtime_request,
)
from tts_model_resolution import (
    apply_roc_miopen_defaults,
    resolve_gcn_arch_name,
    resolve_model_device,
    resolve_model_dtype,
    resolve_model_resource_id,
    resolve_cuda_device_for_resource_id,
)
from tts_faster_runtime import (
    DEFAULT_STREAM_CHUNK_SIZE,
    FasterQwenRuntimeService,
    load_faster_runtime_model,
)
from tts_runtime import (
    _release_cuda_cache,
    load_qwen_runtime_model,
    encode_wav_bytes,
    QwenRuntimeService,
)
from tts_http_app import (
    create_app,
)
from tts_entrypoint import (
    _parser,
    main,
)


if __name__ == "__main__":
    main()
