import base64
import json
from pathlib import Path

import pytest

from services.qwen_tts_service import (
    QwenRuntimeModelMismatch,
    QwenRuntimeService,
    QwenServiceRequestError,
    QwenVoiceAssetError,
    QwenVoiceAssetNotFound,
    QwenVoiceAssetStore,
    QwenVoiceProvisioningConflict,
    QwenVoiceProvisioningError,
    create_app,
    parse_provisioning_request,
    parse_runtime_request,
    resolve_cuda_device_for_resource_id,
    resolve_model_device,
    resolve_gcn_arch_name,
    resolve_model_dtype,
)


MODEL_ID = (
    "Qwen/Qwen3-TTS-12Hz-0.6B-Base"
)


def write_voice(
    root,
    *,
    voice_id="rowan-canonical",
    transcript=(
        "This is the exact reference transcript."
    ),
    language="English",
):
    voice_dir = (
        Path(root)
        / voice_id
    )

    voice_dir.mkdir(
        parents=True
    )

    (
        voice_dir
        / "reference.wav"
    ).write_bytes(
        b"RIFF"
        b"\x00\x00\x00\x00"
        b"WAVE"
        b"fake"
    )

    (
        voice_dir
        / "reference.txt"
    ).write_text(
        transcript,
        encoding="utf-8",
    )

    (
        voice_dir
        / "metadata.json"
    ).write_text(
        json.dumps(
            {
                "schema_version": 1,
                "provider_id": "qwen",
                "voice_id": voice_id,
                "language": language,
            }
        ),
        encoding="utf-8",
    )

    return voice_dir


def provisioning_payload(
    *,
    operation_id="operation-001",
    transcript=(
        "This is the exact reference transcript."
    ),
    language="English",
):
    audio = (
        b"RIFF"
        b"\x00\x00\x00\x00"
        b"WAVE"
        b"reference"
    )

    return {
        "operation_id": operation_id,
        "audio_base64": (
            base64.b64encode(
                audio
            ).decode(
                "ascii"
            )
        ),
        "reference_text": transcript,
        "language": language,
        "media_type": "audio/wav",
    }


def request_payload(
    *,
    voice_id="rowan-canonical",
    model=MODEL_ID,
    attention="sdpa",
    generation=None,
):
    if generation is None:
        generation = {}

    return {
        "text": "Hello from Rowan.",
        "companion_id": "rowan",
        "voice_id": voice_id,
        "runtime": {
            "model": model,
            "attention": attention,
            "generation": generation,
        },
    }


class FakeQwenModel:
    def __init__(
        self,
    ):
        self.prompt_calls = []
        self.generate_calls = []

    def create_voice_clone_prompt(
        self,
        *,
        ref_audio,
        ref_text,
        x_vector_only_mode,
    ):
        self.prompt_calls.append(
            {
                "ref_audio": ref_audio,
                "ref_text": ref_text,
                "x_vector_only_mode": (
                    x_vector_only_mode
                ),
            }
        )

        return [
            object(),
        ]

    def generate_voice_clone(
        self,
        **kwargs,
    ):
        self.generate_calls.append(
            kwargs
        )

        return (
            [
                [
                    0.0,
                    0.25,
                    -0.25,
                ],
            ],
            24000,
        )


def service(
    tmp_path,
    *,
    model=None,
):
    if model is None:
        model = FakeQwenModel()

    encoded = []

    def encode(
        wav,
        sample_rate,
    ):
        encoded.append(
            (
                wav,
                sample_rate,
            )
        )

        return (
            b"RIFF"
            b"\x00\x00\x00\x00"
            b"WAVE"
            b"encoded"
        )

    value = QwenRuntimeService(
        model=model,
        model_id=MODEL_ID,
        attention="sdpa",
        voice_store=(
            QwenVoiceAssetStore(
                tmp_path
                / "voices"
            )
        ),
        wav_encoder=encode,
    )

    return (
        value,
        model,
        encoded,
    )


def test_provisioning_request_keeps_only_provider_asset_contract():
    payload = provisioning_payload()

    parsed = parse_provisioning_request(
        payload
    )

    assert parsed[
        "operation_id"
    ] == "operation-001"

    assert parsed[
        "reference_text"
    ] == (
        "This is the exact reference transcript."
    )

    assert parsed[
        "language"
    ] == "English"

    assert parsed[
        "media_type"
    ] == "audio/wav"

    assert parsed[
        "audio"
    ].startswith(
        b"RIFF"
    )

    assert (
        "voice_id"
        not in parsed
    )

    assert (
        "canonical_voice_id"
        not in parsed
    )

    assert (
        "model"
        not in parsed
    )


def test_voice_store_provisions_provider_owned_runtime_identity(
    tmp_path,
):
    store = QwenVoiceAssetStore(
        tmp_path
        / "voices"
    )

    asset = store.provision(
        **parse_provisioning_request(
            provisioning_payload()
        )
    )

    assert asset.voice_id.startswith(
        "op-"
    )

    assert (
        asset.voice_id
        != "Rowan Vale"
    )

    voice_dir = (
        store.voice_directory(
            asset.voice_id
        )
    )

    assert {
        path.name
        for path
        in voice_dir.iterdir()
    } == {
        "metadata.json",
        "provisioning.json",
        "reference.txt",
        "reference.wav",
    }

    receipt = json.loads(
        (
            voice_dir
            / "provisioning.json"
        ).read_text(
            encoding="utf-8"
        )
    )

    assert receipt[
        "provider_id"
    ] == "qwen"

    assert receipt[
        "operation_id"
    ] == "operation-001"

    assert receipt[
        "voice_id"
    ] == asset.voice_id

    assert receipt[
        "source_digest"
    ]

    loaded = store.load(
        asset.voice_id
    )

    assert (
        loaded.voice_id
        == asset.voice_id
    )

    assert (
        loaded.reference_text
        == (
            "This is the exact "
            "reference transcript."
        )
    )

    assert loaded.language == "English"


def test_voice_store_replays_same_operation_idempotently(
    tmp_path,
):
    store = QwenVoiceAssetStore(
        tmp_path
        / "voices"
    )

    request = (
        parse_provisioning_request(
            provisioning_payload()
        )
    )

    first = store.provision(
        **request
    )

    second = store.provision(
        **request
    )

    assert (
        second.voice_id
        == first.voice_id
    )

    assert (
        second.reference_text
        == first.reference_text
    )


def test_voice_store_missing_receipt_is_provider_failure(
    tmp_path,
):
    store = QwenVoiceAssetStore(
        tmp_path
        / "voices"
    )

    asset = store.provision(
        **parse_provisioning_request(
            provisioning_payload()
        )
    )

    (
        store
        .voice_directory(
            asset.voice_id
        )
        .joinpath(
            "provisioning.json"
        )
        .unlink()
    )

    with pytest.raises(
        QwenVoiceProvisioningError,
        match="provisioning receipt",
    ):
        store.provision(
            **parse_provisioning_request(
                provisioning_payload()
            )
        )


def test_voice_store_incomplete_replay_asset_is_provider_failure(
    tmp_path,
):
    store = QwenVoiceAssetStore(
        tmp_path
        / "voices"
    )

    asset = store.provision(
        **parse_provisioning_request(
            provisioning_payload()
        )
    )

    (
        store
        .voice_directory(
            asset.voice_id
        )
        .joinpath(
            "reference.wav"
        )
        .unlink()
    )

    with pytest.raises(
        QwenVoiceProvisioningError,
        match="asset is incomplete",
    ):
        store.provision(
            **parse_provisioning_request(
                provisioning_payload()
            )
        )


def test_voice_store_rejects_conflicting_operation_replay(
    tmp_path,
):
    store = QwenVoiceAssetStore(
        tmp_path
        / "voices"
    )

    store.provision(
        **parse_provisioning_request(
            provisioning_payload()
        )
    )

    with pytest.raises(
        QwenVoiceProvisioningConflict,
        match="different source material",
    ):
        store.provision(
            **parse_provisioning_request(
                provisioning_payload(
                    transcript=(
                        "A different transcript."
                    )
                )
            )
        )


def test_runtime_service_provisions_without_model_inference(
    tmp_path,
):
    value, model, _encoded = (
        service(
            tmp_path
        )
    )

    result = value.provision_voice(
        provisioning_payload()
    )

    assert result[
        "provider_id"
    ] == "qwen"

    assert result[
        "voice_id"
    ].startswith(
        "op-"
    )

    assert model.prompt_calls == []
    assert model.generate_calls == []

    audio = value.synthesize(
        request_payload(
            voice_id=(
                result[
                    "voice_id"
                ]
            )
        )
    )

    assert audio.startswith(
        b"RIFF"
    )

    assert len(
        model.prompt_calls
    ) == 1


def test_runtime_request_keeps_only_runtime_contract():
    parsed = parse_runtime_request(
        request_payload(
            generation={
                "temperature": 0.8,
            }
        )
    )

    assert parsed == {
        "text": "Hello from Rowan.",
        "companion_id": "rowan",
        "voice_id": "rowan-canonical",
        "emotion": None,
        "runtime": {
            "model": MODEL_ID,
            "attention": "sdpa",
            "generation": {
                "temperature": 0.8,
            },
        },
    }


@pytest.mark.parametrize(
    "field",
    [
        "text",
        "companion_id",
        "voice_id",
        "runtime",
    ],
)
def test_runtime_request_requires_all_top_level_fields(
    field,
):
    payload = request_payload()

    del payload[
        field
    ]

    with pytest.raises(
        QwenServiceRequestError,
        match="missing",
    ):
        parse_runtime_request(
            payload
        )


def test_runtime_request_rejects_unknown_top_level_field():
    payload = request_payload()

    payload[
        "voice_design"
    ] = {
        "prompt": "not runtime"
    }

    with pytest.raises(
        QwenServiceRequestError,
        match="Unsupported synthesis request field",
    ):
        parse_runtime_request(
            payload
        )


def test_runtime_request_rejects_unknown_runtime_field():
    payload = request_payload()

    payload[
        "runtime"
    ][
        "provisioning"
    ] = {
        "model": "wrong-boundary"
    }

    with pytest.raises(
        QwenServiceRequestError,
        match="Unsupported runtime field",
    ):
        parse_runtime_request(
            payload
        )


@pytest.mark.parametrize(
    "field",
    [
        "voice_clone_prompt",
        "ref_audio",
        "ref_text",
        "language",
        "text",
        "non_streaming_mode",
    ],
)
def test_generation_cannot_override_service_owned_inputs(
    field,
):
    payload = request_payload(
        generation={
            field: "not-allowed",
        }
    )

    with pytest.raises(
        QwenServiceRequestError,
        match="service-owned",
    ):
        parse_runtime_request(
            payload
        )


@pytest.mark.parametrize(
    "voice_id",
    [
        "../rowan",
        "voices/rowan",
        r"voices\rowan",
        ".",
        "..",
        " rowan voice ",
    ],
)
def test_voice_id_rejects_path_or_unsafe_values(
    voice_id,
):
    payload = request_payload(
        voice_id=voice_id
    )

    with pytest.raises(
        QwenServiceRequestError,
        match="voice_id",
    ):
        parse_runtime_request(
            payload
        )


def test_voice_store_loads_durable_reference_asset(
    tmp_path,
):
    root = (
        tmp_path
        / "voices"
    )

    write_voice(
        root,
        voice_id="rowan-canonical",
        transcript=(
            "Exact Rowan reference."
        ),
        language="English",
    )

    store = QwenVoiceAssetStore(
        root
    )

    asset = store.load(
        "rowan-canonical"
    )

    assert asset.voice_id == (
        "rowan-canonical"
    )

    assert asset.reference_audio == (
        root
        / "rowan-canonical"
        / "reference.wav"
    )

    assert asset.reference_text == (
        "Exact Rowan reference."
    )

    assert asset.language == "English"


def test_voice_store_requires_complete_asset(
    tmp_path,
):
    root = (
        tmp_path
        / "voices"
    )

    voice_dir = (
        root
        / "rowan-canonical"
    )

    voice_dir.mkdir(
        parents=True
    )

    (
        voice_dir
        / "metadata.json"
    ).write_text(
        json.dumps(
            {
                "schema_version": 1,
                "provider_id": "qwen",
                "voice_id": (
                    "rowan-canonical"
                ),
                "language": "English",
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        QwenVoiceAssetNotFound,
        match="reference.wav",
    ):
        QwenVoiceAssetStore(
            root
        ).load(
            "rowan-canonical"
        )


def test_voice_store_rejects_wrong_provider(
    tmp_path,
):
    root = (
        tmp_path
        / "voices"
    )

    voice_dir = write_voice(
        root
    )

    (
        voice_dir
        / "metadata.json"
    ).write_text(
        json.dumps(
            {
                "schema_version": 1,
                "provider_id": "other-provider",
                "voice_id": (
                    "rowan-canonical"
                ),
                "language": "English",
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        QwenVoiceAssetError,
        match="provider_id",
    ):
        QwenVoiceAssetStore(
            root
        ).load(
            "rowan-canonical"
        )


def test_voice_store_rejects_metadata_identity_mismatch(
    tmp_path,
):
    root = (
        tmp_path
        / "voices"
    )

    voice_dir = write_voice(
        root
    )

    (
        voice_dir
        / "metadata.json"
    ).write_text(
        json.dumps(
            {
                "schema_version": 1,
                "provider_id": "qwen",
                "voice_id": "someone-else",
                "language": "English",
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        QwenVoiceAssetError,
        match="does not match",
    ):
        QwenVoiceAssetStore(
            root
        ).load(
            "rowan-canonical"
        )


def test_runtime_builds_full_icl_prompt_once_and_caches_it(
    tmp_path,
):
    value, model, encoded = (
        service(
            tmp_path
        )
    )

    write_voice(
        value.voice_store.root
    )

    first = value.synthesize(
        request_payload()
    )

    second = value.synthesize(
        request_payload()
    )

    assert first.startswith(
        b"RIFF"
    )

    assert second.startswith(
        b"RIFF"
    )

    assert len(
        model.prompt_calls
    ) == 1

    prompt_call = (
        model.prompt_calls[0]
    )

    # os.sep-agnostic: Path renders backslashes on Windows.
    assert prompt_call[
        "ref_audio"
    ].replace("\\", "/").endswith(
        "rowan-canonical/reference.wav"
    )

    assert prompt_call[
        "ref_text"
    ] == (
        "This is the exact reference transcript."
    )

    assert (
        prompt_call[
            "x_vector_only_mode"
        ]
        is False
    )

    assert len(
        model.generate_calls
    ) == 2

    for call in (
        model.generate_calls
    ):
        assert call[
            "text"
        ] == "Hello from Rowan."

        assert call[
            "language"
        ] == "English"

        assert (
            call[
                "non_streaming_mode"
            ]
            is True
        )

        assert len(
            call[
                "voice_clone_prompt"
            ]
        ) == 1

    assert encoded == [
        (
            [
                0.0,
                0.25,
                -0.25,
            ],
            24000,
        ),
        (
            [
                0.0,
                0.25,
                -0.25,
            ],
            24000,
        ),
    ]

    assert (
        value.cached_voice_count
        == 1
    )


def test_runtime_passes_generation_settings_to_qwen(
    tmp_path,
):
    value, model, _encoded = (
        service(
            tmp_path
        )
    )

    write_voice(
        value.voice_store.root
    )

    value.synthesize(
        request_payload(
            generation={
                "temperature": 0.75,
                "top_p": 0.9,
            }
        )
    )

    call = model.generate_calls[0]

    assert call[
        "temperature"
    ] == 0.75

    assert call[
        "top_p"
    ] == 0.9


def test_runtime_rejects_model_mismatch(
    tmp_path,
):
    value, _model, _encoded = (
        service(
            tmp_path
        )
    )

    with pytest.raises(
        QwenRuntimeModelMismatch,
        match="does not match resident model",
    ):
        value.synthesize(
            request_payload(
                model="wrong-model"
            )
        )


def test_runtime_rejects_attention_mismatch(
    tmp_path,
):
    value, _model, _encoded = (
        service(
            tmp_path
        )
    )

    with pytest.raises(
        QwenRuntimeModelMismatch,
        match="attention",
    ):
        value.synthesize(
            request_payload(
                attention=(
                    "flash_attention_2"
                )
            )
        )


def test_runtime_health_exposes_resident_identity(
    tmp_path,
):
    value, _model, _encoded = (
        service(
            tmp_path
        )
    )

    assert value.health_payload() == {
        "ready": True,
        "provider_id": "qwen",
        "model": MODEL_ID,
        "attention": "sdpa",
        "device": None,
        "dtype": None,
        "resource_id": None,
        "cached_voices": 0,
        "custom_voice_runtime": False,
    }


def test_fastapi_provisioning_maps_invalid_request_to_400(
    tmp_path,
):
    fastapi = pytest.importorskip(
        "fastapi"
    )

    value, _model, _encoded = (
        service(
            tmp_path
        )
    )

    app = create_app(
        value
    )

    endpoint = next(
        route.endpoint
        for route
        in app.routes
        if route.path
        == "/api/voices/provision"
    )

    payload = provisioning_payload()

    payload[
        "audio_base64"
    ] = "not-valid-base64%%"

    with pytest.raises(
        fastapi.HTTPException,
    ) as captured:
        endpoint(
            payload
        )

    assert (
        captured.value.status_code
        == 400
    )


def test_fastapi_provisioning_maps_operation_conflict_to_409(
    tmp_path,
):
    fastapi = pytest.importorskip(
        "fastapi"
    )

    value, _model, _encoded = (
        service(
            tmp_path
        )
    )

    app = create_app(
        value
    )

    endpoint = next(
        route.endpoint
        for route
        in app.routes
        if route.path
        == "/api/voices/provision"
    )

    endpoint(
        provisioning_payload()
    )

    with pytest.raises(
        fastapi.HTTPException,
    ) as captured:
        endpoint(
            provisioning_payload(
                transcript=(
                    "A different transcript."
                )
            )
        )

    assert (
        captured.value.status_code
        == 409
    )

    assert (
        "different source material"
        in str(
            captured.value.detail
        )
    )


def test_fastapi_provisioning_maps_corrupt_provider_state_to_503(
    tmp_path,
):
    fastapi = pytest.importorskip(
        "fastapi"
    )

    value, _model, _encoded = (
        service(
            tmp_path
        )
    )

    app = create_app(
        value
    )

    endpoint = next(
        route.endpoint
        for route
        in app.routes
        if route.path
        == "/api/voices/provision"
    )

    result = endpoint(
        provisioning_payload()
    )

    receipt_path = (
        value
        .voice_store
        .voice_directory(
            result[
                "voice_id"
            ]
        )
        / "provisioning.json"
    )

    receipt_path.write_text(
        "{not-json",
        encoding="utf-8",
    )

    with pytest.raises(
        fastapi.HTTPException,
    ) as captured:
        endpoint(
            provisioning_payload()
        )

    assert (
        captured.value.status_code
        == 503
    )

    assert (
        "provisioning receipt"
        in str(
            captured.value.detail
        ).lower()
    )


def test_fastapi_app_owns_expected_routes(
    tmp_path,
):
    pytest.importorskip(
        "fastapi"
    )

    value, _model, _encoded = (
        service(
            tmp_path
        )
    )

    app = create_app(
        value
    )

    routes = {
        route.path
        for route
        in app.routes
    }

    assert "/health" in routes

    assert (
        "/api/synthesize"
        in routes
    )

    assert (
        "/api/voices/provision"
        in routes
    )


def test_auto_model_device_prefers_cuda_when_available():
    assert (
        resolve_model_device(
            "auto",
            cuda_available=True,
        )
        == "cuda:0"
    )


def test_auto_model_device_falls_back_to_cpu():
    assert (
        resolve_model_device(
            "auto",
            cuda_available=False,
        )
        == "cpu"
    )


def test_explicit_cpu_device_does_not_require_cuda():
    assert (
        resolve_model_device(
            "cpu",
            cuda_available=False,
        )
        == "cpu"
    )


def test_explicit_cuda_device_requires_available_cuda():
    with pytest.raises(
        RuntimeError,
        match="CUDA device was requested",
    ):
        resolve_model_device(
            "cuda:0",
            cuda_available=False,
        )


def test_auto_dtype_uses_bfloat16_for_cuda():
    assert (
        resolve_model_dtype(
            "auto",
            device="cuda:0",
        )
        == "bfloat16"
    )


def test_auto_dtype_uses_float16_on_rdna3():
    assert (
        resolve_model_dtype(
            "auto",
            device="cuda:0",
            gcn_arch_name="gfx1100",
        )
        == "float16"
    )


def test_auto_dtype_uses_float16_on_rdna4():
    # The 9070 XT (gfx1201) and 7900 XTX-class RDNA targets: bf16 is
    # shader-emulated there, fp16 is the fast half-precision path.
    assert (
        resolve_model_dtype(
            "auto",
            device="cuda:0",
            gcn_arch_name="gfx1201:00000000,a",
        )
        == "float16"
    )


def test_auto_dtype_keeps_bfloat16_on_older_amd_and_nvidia():
    # RDNA2 and older are untested territory; NVIDIA devices expose no
    # gcnArchName at all (None).
    assert (
        resolve_model_dtype(
            "auto",
            device="cuda:0",
            gcn_arch_name="gfx1030",
        )
        == "bfloat16"
    )
    assert (
        resolve_model_dtype(
            "auto",
            device="cuda:0",
            gcn_arch_name=None,
        )
        == "bfloat16"
    )


def test_explicit_dtype_ignores_gcn_arch():
    assert (
        resolve_model_dtype(
            "bf16",
            device="cuda:0",
            gcn_arch_name="gfx1201",
        )
        == "bfloat16"
    )


def test_resolve_gcn_arch_name_reads_and_swallows():
    class Props:
        gcnArchName = "gfx1201:00000000,a"

    class NoProps:
        pass

    assert (
        resolve_gcn_arch_name(
            current_device=lambda: 0,
            get_device_properties=lambda i: Props(),
        )
        == "gfx1201:00000000,a"
    )
    assert (
        resolve_gcn_arch_name(
            current_device=lambda: 0,
            get_device_properties=lambda i: NoProps(),
        )
        is None
    )

    def boom(i):
        raise RuntimeError("no device")

    assert (
        resolve_gcn_arch_name(
            current_device=lambda: 0,
            get_device_properties=boom,
        )
        is None
    )


def test_auto_dtype_uses_float32_for_cpu():
    assert (
        resolve_model_dtype(
            "auto",
            device="cpu",
        )
        == "float32"
    )


def test_dtype_aliases_are_normalized():
    assert (
        resolve_model_dtype(
            "bf16",
            device="cpu",
        )
        == "bfloat16"
    )

    assert (
        resolve_model_dtype(
            "fp16",
            device="cpu",
        )
        == "float16"
    )

    assert (
        resolve_model_dtype(
            "fp32",
            device="cpu",
        )
        == "float32"
    )


def test_cuda_resource_identity_matches_hardware_uuid_format():
    from types import SimpleNamespace

    from services.qwen_tts_service import (
        resolve_model_resource_id,
    )

    calls = []

    def get_device_properties(
        index,
    ):
        calls.append(
            index
        )

        return SimpleNamespace(
            uuid=(
                "a5e829c5-e27b-7c89-"
                "5ebc-bc209e64c989"
            ),
        )

    value = resolve_model_resource_id(
        "cuda:0",
        cuda_available=True,
        get_device_properties=(
            get_device_properties
        ),
    )

    assert value == (
        "nvidia:"
        "GPU-a5e829c5-e27b-7c89-"
        "5ebc-bc209e64c989"
    )

    assert calls == [
        0,
    ]


def test_cuda_resource_identity_preserves_gpu_uuid_prefix():
    from types import SimpleNamespace

    from services.qwen_tts_service import (
        resolve_model_resource_id,
    )

    value = resolve_model_resource_id(
        "cuda:2",
        cuda_available=True,
        get_device_properties=(
            lambda index: (
                SimpleNamespace(
                    uuid="GPU-example"
                )
                if index == 2
                else None
            )
        ),
    )

    assert value == (
        "nvidia:GPU-example"
    )


def test_unindexed_cuda_resource_identity_uses_current_device():
    from types import SimpleNamespace

    from services.qwen_tts_service import (
        resolve_model_resource_id,
    )

    value = resolve_model_resource_id(
        "cuda",
        cuda_available=True,
        current_device=(
            lambda: 3
        ),
        get_device_properties=(
            lambda index: (
                SimpleNamespace(
                    uuid="device-three"
                )
                if index == 3
                else None
            )
        ),
    )

    assert value == (
        "nvidia:GPU-device-three"
    )


def test_cpu_resource_identity_remains_unresolved():
    from services.qwen_tts_service import (
        resolve_model_resource_id,
    )

    value = resolve_model_resource_id(
        "cpu",
        cuda_available=False,
    )

    assert value is None


def test_hip_resource_identity_uses_rocm_prefix():
    from types import SimpleNamespace

    from services.qwen_tts_service import (
        resolve_model_resource_id,
    )

    value = resolve_model_resource_id(
        "cuda:0",
        cuda_available=True,
        hip_available=True,
        get_device_properties=(
            lambda index: (
                SimpleNamespace(
                    uuid="GPU-amd-example"
                )
            )
        ),
    )

    assert value == (
        "rocm:GPU-amd-example"
    )


def test_stable_rocm_resource_resolves_to_cuda_index():
    from types import SimpleNamespace

    resources = {
        0: SimpleNamespace(
            uuid="GPU-first"
        ),
        1: SimpleNamespace(
            uuid="GPU-selected"
        ),
    }

    value = (
        resolve_cuda_device_for_resource_id(
            "rocm:GPU-selected",
            cuda_available=True,
            hip_available=True,
            device_count=lambda: 2,
            get_device_properties=(
                lambda index: resources[
                    index
                ]
            ),
        )
    )

    assert value == "cuda:1"


def test_stable_rocm_resource_rejected_on_nvidia_runtime():
    from types import SimpleNamespace

    with pytest.raises(
        RuntimeError,
        match=(
            "Configured accelerator resource "
            "is not available"
        ),
    ):
        resolve_cuda_device_for_resource_id(
            "rocm:GPU-example",
            cuda_available=True,
            hip_available=False,
            device_count=lambda: 1,
            get_device_properties=(
                lambda index: (
                    SimpleNamespace(
                        uuid="GPU-example"
                    )
                )
            ),
        )


def test_stable_nvidia_resource_rejected_on_hip_runtime():
    from types import SimpleNamespace

    with pytest.raises(
        RuntimeError,
        match=(
            "Configured accelerator resource "
            "is not available"
        ),
    ):
        resolve_cuda_device_for_resource_id(
            "nvidia:GPU-example",
            cuda_available=True,
            hip_available=True,
            device_count=lambda: 1,
            get_device_properties=(
                lambda index: (
                    SimpleNamespace(
                        uuid="GPU-example"
                    )
                )
            ),
        )


def test_runtime_health_exposes_exact_compute_resource_when_known(
    tmp_path,
):
    value, _model, _encoded = (
        service(
            tmp_path
        )
    )

    value.resource_id = (
        "nvidia:GPU-example"
    )

    value.device = "cuda:0"
    value.dtype = "bfloat16"

    health = (
        value.health_payload()
    )

    assert health[
        "resource_id"
    ] == "nvidia:GPU-example"

    assert health[
        "device"
    ] == "cuda:0"

    assert health[
        "dtype"
    ] == "bfloat16"

def test_stable_nvidia_resource_resolves_current_cuda_index():
    from types import SimpleNamespace

    resources = {
        0: SimpleNamespace(
            uuid="GPU-first"
        ),
        1: SimpleNamespace(
            uuid="GPU-selected"
        ),
        2: SimpleNamespace(
            uuid="GPU-third"
        ),
    }

    value = (
        resolve_cuda_device_for_resource_id(
            "nvidia:GPU-selected",
            cuda_available=True,
            device_count=lambda: 3,
            get_device_properties=(
                lambda index: resources[
                    index
                ]
            ),
        )
    )

    assert value == "cuda:1"


def test_stable_nvidia_resource_does_not_fall_back():
    from types import SimpleNamespace

    with pytest.raises(
        RuntimeError,
        match=(
            "Configured accelerator resource "
            "is not available"
        ),
    ):
        resolve_cuda_device_for_resource_id(
            "nvidia:GPU-requested",
            cuda_available=True,
            device_count=lambda: 2,
            get_device_properties=(
                lambda index: (
                    SimpleNamespace(
                        uuid=f"GPU-other-{index}"
                    )
                )
            ),
        )


def test_stable_nvidia_resource_requires_cuda():
    with pytest.raises(
        RuntimeError,
        match=(
            "does not expose CUDA"
        ),
    ):
        resolve_cuda_device_for_resource_id(
            "nvidia:GPU-example",
            cuda_available=False,
            device_count=lambda: 0,
            get_device_properties=(
                lambda index: None
            ),
        )


@pytest.mark.parametrize(
    "resource_id",
    (
        "",
        "GPU-example",
        "nvidia:",
        "rocm:",
        "rocm:GPU-",
        "amd:GPU-example",
    ),
)
def test_stable_nvidia_resource_rejects_invalid_identity(
    resource_id,
):
    with pytest.raises(
        ValueError,
        match=(
            "stable NVIDIA or ROCm GPU "
            "resource identity"
        ),
    ):
        resolve_cuda_device_for_resource_id(
            resource_id,
            cuda_available=True,
            device_count=lambda: 1,
            get_device_properties=(
                lambda index: None
            ),
        )


# --- emotion channel: request contract -------------------------------


def test_runtime_request_accepts_optional_emotion():
    payload = request_payload()

    payload["emotion"] = "warm"

    parsed = parse_runtime_request(payload)

    assert parsed["emotion"] == "warm"


def test_runtime_request_defaults_emotion_to_none():
    parsed = parse_runtime_request(
        request_payload()
    )

    assert parsed["emotion"] is None


@pytest.mark.parametrize(
    "emotion",
    ["", "   ", 7, True],
)
def test_runtime_request_rejects_invalid_emotion(
    emotion,
):
    payload = request_payload()

    payload["emotion"] = emotion

    with pytest.raises(
        QwenServiceRequestError
    ):
        parse_runtime_request(
            payload
        )


# --- emotion channel: stored speaker embedding -----------------------


def test_voice_store_loads_optional_speaker_embedding(
    tmp_path,
):
    write_voice(tmp_path)

    embedding = (
        Path(tmp_path)
        / "rowan-canonical"
        / "xvec.npy"
    )

    embedding.write_bytes(
        b"fake-npy-bytes"
    )

    store = QwenVoiceAssetStore(
        tmp_path
    )

    asset = store.load(
        "rowan-canonical"
    )

    assert asset.speaker_embedding_path == embedding


def test_voice_store_without_embedding_stays_compatible(
    tmp_path,
):
    write_voice(tmp_path)

    store = QwenVoiceAssetStore(
        tmp_path
    )

    asset = store.load(
        "rowan-canonical"
    )

    assert (
        asset.speaker_embedding_path
        is None
    )


# --- emotion channel: CustomVoice runtime ----------------------------


class FakeCustomVoiceModel:
    def __init__(self):
        import torch

        self.anchor = torch.zeros(1)
        self.tokenize_calls = []
        self.generate_calls = []
        self.inner = self
        self.speech_tokenizer = self

    @property
    def model(self):
        return self

    def parameters(self):
        return iter([self.anchor])

    def _tokenize_texts(self, texts):
        self.tokenize_calls.append(list(texts))

        return [
            [1, 2, 3]
            for _ in texts
        ]

    def _build_assistant_text(self, text):
        return f"assistant::{text}"

    def _build_instruct_text(self, instruct):
        return f"instruct::{instruct}"

    def _prompt_items_to_voice_clone_prompt(
        self,
        items,
    ):
        return ("vcp", tuple(items))

    def generate(self, **kwargs):
        self.generate_calls.append(kwargs)

        return (["codes"], None)

    def decode(self, payloads):
        import numpy as np

        return (
            [np.zeros(4)],
            24000,
        )


def custom_voice_service(
    tmp_path,
    *,
    with_embedding=True,
):
    import numpy as np

    write_voice(tmp_path)

    if with_embedding:
        np.save(
            str(
                Path(tmp_path)
                / "rowan-canonical"
                / "xvec.npy"
            ),
            np.zeros(8, dtype="float32"),
        )

    model = FakeCustomVoiceModel()

    encoded = []

    def encode(
        wav,
        sample_rate,
    ):
        encoded.append(
            (
                wav,
                sample_rate,
            )
        )

        return b"RIFF\x00\x00\x00\x00WAVEcv"

    value = QwenRuntimeService(
        model=model,
        model_id=(
            "Qwen/"
            "Qwen3-TTS-12Hz-"
            "1.7B-CustomVoice"
        ),
        attention="sdpa",
        voice_store=(
            QwenVoiceAssetStore(
                tmp_path
            )
        ),
        wav_encoder=encode,
    )

    return (
        value,
        model,
        encoded,
    )


def install_fake_qwen_tts(monkeypatch):
    import sys
    import types

    module = types.ModuleType(
        "qwen_tts.inference.qwen3_tts_model"
    )

    class VoiceClonePromptItem:
        def __init__(
            self,
            **kwargs,
        ):
            self.kwargs = kwargs

    module.VoiceClonePromptItem = (
        VoiceClonePromptItem
    )

    monkeypatch.setitem(
        sys.modules,
        "qwen_tts",
        types.ModuleType("qwen_tts"),
    )

    monkeypatch.setitem(
        sys.modules,
        "qwen_tts.inference",
        types.ModuleType("qwen_tts.inference"),
    )

    monkeypatch.setitem(
        sys.modules,
        "qwen_tts.inference.qwen3_tts_model",
        module,
    )


def test_custom_voice_runtime_flag_and_health(
    tmp_path,
):
    value, _model, _encoded = (
        custom_voice_service(tmp_path)
    )

    assert value.custom_voice_runtime is True

    assert (
        value.health_payload()[
            "custom_voice_runtime"
        ]
        is True
    )


def test_custom_voice_synthesis_applies_emotion_instruct(
    tmp_path,
    monkeypatch,
):
    install_fake_qwen_tts(monkeypatch)

    value, model, encoded = (
        custom_voice_service(tmp_path)
    )

    payload = request_payload(
        model=(
            "Qwen/"
            "Qwen3-TTS-12Hz-"
            "1.7B-CustomVoice"
        )
    )

    payload["emotion"] = "warm"

    content = value.synthesize(payload)

    assert content == b"RIFF\x00\x00\x00\x00WAVEcv"

    assert encoded

    call = model.generate_calls[-1]

    assert call["instruct_ids"] is not None

    instruct_text = model.tokenize_calls[-1][0]

    assert instruct_text.startswith(
        "instruct::"
    )
    assert "warm" in instruct_text


def test_custom_voice_plain_for_neutral(
    tmp_path,
    monkeypatch,
):
    install_fake_qwen_tts(monkeypatch)

    value, model, _encoded = (
        custom_voice_service(tmp_path)
    )

    payload = request_payload(
        model=(
            "Qwen/"
            "Qwen3-TTS-12Hz-"
            "1.7B-CustomVoice"
        )
    )

    payload["emotion"] = "neutral"

    value.synthesize(payload)

    # Unmapped emotion labels fall back to the brisk default
    # delivery (unguided tempo measured too slow for listeners).
    assert (
        model.generate_calls[-1][
            "instruct_ids"
        ]
        is not None
    )
    instruct_text = model.tokenize_calls[-1][0]
    assert instruct_text.startswith("instruct::")
    assert "brisk" in instruct_text


def test_custom_voice_requires_stored_embedding(
    tmp_path,
    monkeypatch,
):
    install_fake_qwen_tts(monkeypatch)

    value, _model, _encoded = (
        custom_voice_service(
            tmp_path,
            with_embedding=False,
        )
    )

    payload = request_payload(
        model=(
            "Qwen/"
            "Qwen3-TTS-12Hz-"
            "1.7B-CustomVoice"
        )
    )

    with pytest.raises(
        QwenVoiceAssetError,
        match="xvec.npy",
    ):
        value.synthesize(
            payload
        )
