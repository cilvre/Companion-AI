"""Guard: the TTS service facade keeps its public surface.

Increment 2 of the large-file decomposition split moved the bodies
out of services/qwen_tts_service.py into sibling tts_* modules.
The service is launched by literal path (supervisor + run-tts.sh)
AND imported as services.qwen_tts_service, so the facade must keep
re-exporting every public name. This test pins the imported names
every consumer relies on.
"""

import importlib.util
from pathlib import Path

from services import qwen_tts_service as facade

IMPORTED_NAMES = {
    "DEFAULT_ATTENTION",
    "DEFAULT_STREAM_CHUNK_SIZE",
    "FasterQwenRuntimeService",
    "apply_roc_miopen_defaults",
    "load_faster_runtime_model",
    "DEFAULT_DEVICE",
    "DEFAULT_DTYPE",
    "QwenRuntimeModelMismatch",
    "QwenRuntimeService",
    "QwenServiceRequestError",
    "QwenVoiceAssetError",
    "QwenVoiceAssetNotFound",
    "QwenVoiceAssetStore",
    "QwenVoiceProvisioningConflict",
    "QwenVoiceProvisioningError",
    "SUPPORTED_DTYPES",
    "create_app",
    "default_voice_root",
    "encode_wav_bytes",
    "parse_provisioning_request",
    "parse_runtime_request",
    "resolve_cuda_device_for_resource_id",
    "resolve_gcn_arch_name",
    "resolve_model_device",
    "resolve_model_dtype",
    "resolve_model_resource_id",
}


def test_facade_reexports_every_imported_name():
    for name in sorted(IMPORTED_NAMES):
        assert hasattr(facade, name), name


def test_script_mode_load_via_path_works():
    # The supervisor launches the service by literal file path; a
    # spec_from_file_location load must expose the same surface.
    path = (
        Path(__file__).resolve().parent.parent
        / "services"
        / "qwen_tts_service.py"
    )
    spec = importlib.util.spec_from_file_location(
        "qwen_tts_service_script_mode", path
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name in sorted(IMPORTED_NAMES):
        assert hasattr(module, name), name
