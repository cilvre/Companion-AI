import pytest

from services.qwen_voice_design_service import (
    QwenVoiceDesignGenerationError,
    QwenVoiceDesignModelMismatch,
    QwenVoiceDesignRequestError,
    QwenVoiceDesignService,
    create_app,
    parse_voice_design_request,
)


MODEL_ID = (
    "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
)

VALID_WAV = (
    b"RIFF"
    b"\x04\x00\x00\x00"
    b"WAVE"
)


def request_payload(
    *,
    model=MODEL_ID,
    attention="sdpa",
    generation=None,
):
    if generation is None:
        generation = {}

    return {
        "text": (
            "Hello. This is a short voice preview."
        ),
        "instruct": (
            "Warm, natural adult voice with calm "
            "conversational delivery."
        ),
        "language": "English",
        "voice_design": {
            "model": model,
            "attention": attention,
            "generation": generation,
        },
    }


class FakeVoiceDesignModel:
    def __init__(
        self,
    ):
        self.calls = []

    def generate_voice_design(
        self,
        **kwargs,
    ):
        self.calls.append(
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
    *,
    model=None,
):
    if model is None:
        model = FakeVoiceDesignModel()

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

        return VALID_WAV

    value = QwenVoiceDesignService(
        model=model,
        model_id=MODEL_ID,
        attention="sdpa",
        wav_encoder=encode,
    )

    return (
        value,
        model,
        encoded,
    )


def test_voice_design_request_keeps_only_design_contract():
    parsed = (
        parse_voice_design_request(
            request_payload(
                generation={
                    "temperature": 0.8,
                }
            )
        )
    )

    assert parsed == {
        "text": (
            "Hello. This is a short voice preview."
        ),
        "instruct": (
            "Warm, natural adult voice with calm "
            "conversational delivery."
        ),
        "language": "English",
        "voice_design": {
            "model": MODEL_ID,
            "attention": "sdpa",
            "generation": {
                "temperature": 0.8,
            },
        },
    }


@pytest.mark.parametrize(
    "field",
    (
        "text",
        "instruct",
        "language",
        "voice_design",
    ),
)
def test_voice_design_request_requires_all_top_level_fields(
    field,
):
    payload = request_payload()

    del payload[
        field
    ]

    with pytest.raises(
        QwenVoiceDesignRequestError,
        match="missing",
    ):
        parse_voice_design_request(
            payload
        )


def test_voice_design_request_rejects_unknown_top_level_field():
    payload = request_payload()

    payload[
        "runtime"
    ] = {
        "model": "wrong-boundary",
    }

    with pytest.raises(
        QwenVoiceDesignRequestError,
        match="Unsupported VoiceDesign request field",
    ):
        parse_voice_design_request(
            payload
        )


def test_voice_design_request_rejects_unknown_config_field():
    payload = request_payload()

    payload[
        "voice_design"
    ][
        "provisioning"
    ] = {
        "model": "wrong-boundary",
    }

    with pytest.raises(
        QwenVoiceDesignRequestError,
        match="Unsupported voice_design field",
    ):
        parse_voice_design_request(
            payload
        )


@pytest.mark.parametrize(
    "field",
    (
        "text",
        "instruct",
        "language",
        "non_streaming_mode",
    ),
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
        QwenVoiceDesignRequestError,
        match="service-owned",
    ):
        parse_voice_design_request(
            payload
        )


def test_voice_design_calls_exact_installed_qwen_api():
    value, model, encoded = (
        service()
    )

    content = value.generate(
        request_payload(
            generation={
                "do_sample": True,
                "temperature": 0.75,
                "top_p": 0.9,
            }
        )
    )

    assert content == VALID_WAV

    assert model.calls == [
        {
            "text": (
                "Hello. This is a short voice preview."
            ),
            "instruct": (
                "Warm, natural adult voice with calm "
                "conversational delivery."
            ),
            "language": "English",
            "non_streaming_mode": True,
            "do_sample": True,
            "temperature": 0.75,
            "top_p": 0.9,
        },
    ]

    assert encoded == [
        (
            [
                0.0,
                0.25,
                -0.25,
            ],
            24000,
        ),
    ]


def test_voice_design_rejects_model_mismatch():
    value, _model, _encoded = (
        service()
    )

    with pytest.raises(
        QwenVoiceDesignModelMismatch,
        match="model",
    ):
        value.generate(
            request_payload(
                model=(
                    "Qwen/wrong-model"
                )
            )
        )


def test_voice_design_rejects_attention_mismatch():
    value, _model, _encoded = (
        service()
    )

    with pytest.raises(
        QwenVoiceDesignModelMismatch,
        match="attention",
    ):
        value.generate(
            request_payload(
                attention=(
                    "flash_attention_2"
                )
            )
        )


def test_voice_design_rejects_unexpected_waveform_result():
    class BadModel:
        def generate_voice_design(
            self,
            **kwargs,
        ):
            return (
                [],
                24000,
            )

    value, _model, _encoded = (
        service(
            model=BadModel()
        )
    )

    with pytest.raises(
        QwenVoiceDesignGenerationError,
        match="unexpected waveform",
    ):
        value.generate(
            request_payload()
        )


def test_voice_design_wraps_qwen_generation_failure():
    class BrokenModel:
        def generate_voice_design(
            self,
            **kwargs,
        ):
            raise RuntimeError(
                "gpu failure"
            )

    value, _model, _encoded = (
        service(
            model=BrokenModel()
        )
    )

    with pytest.raises(
        QwenVoiceDesignGenerationError,
        match="generation failed",
    ):
        value.generate(
            request_payload()
        )


def test_voice_design_health_exposes_resident_identity():
    value, _model, _encoded = (
        service()
    )

    assert value.health_payload() == {
        "ready": True,
        "provider_id": "qwen",
        "service_role": "voice_design",
        "model": MODEL_ID,
        "attention": "sdpa",
        "device": None,
        "dtype": None,
        "resource_id": None,
    }


def test_voice_design_health_exposes_compute_resource():
    value, _model, _encoded = (
        service()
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


def test_fastapi_app_owns_voice_design_routes():
    pytest.importorskip(
        "fastapi"
    )

    value, _model, _encoded = (
        service()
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
        "/api/voice-design"
        in routes
    )

    assert (
        "/api/synthesize"
        not in routes
    )

def test_voice_design_parser_accepts_stable_accelerator_resource():
    from services.qwen_voice_design_service import (
        _parser,
    )

    args = (
        _parser()
        .parse_args(
            [
                "--model-path",
                "/example/model",
                "--resource-id",
                "nvidia:GPU-example",
            ]
        )
    )

    assert (
        args.resource_id
        == "nvidia:GPU-example"
    )

    assert args.device == "auto"


def test_voice_design_parser_accepts_explicit_cpu_device():
    from services.qwen_voice_design_service import (
        _parser,
    )

    args = (
        _parser()
        .parse_args(
            [
                "--model-path",
                "/example/model",
                "--device",
                "cpu",
            ]
        )
    )

    assert args.device == "cpu"
    assert args.resource_id is None


def test_voice_design_parser_rejects_device_and_resource_together():
    from services.qwen_voice_design_service import (
        _parser,
    )

    with pytest.raises(
        SystemExit,
    ):
        (
            _parser()
            .parse_args(
                [
                    "--model-path",
                    "/example/model",
                    "--device",
                    "cpu",
                    "--resource-id",
                    "nvidia:GPU-example",
                ]
            )
        )
