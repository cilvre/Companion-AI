from io import BytesIO
import wave

import pytest
import requests

from app.companion_chooser import (
    CompanionCreatorWebState,
)
from app.creator.creator_draft_storage import (
    CreatorDraftStore,
)
from app.creator.voice_candidate_storage import (
    CreatorVoiceCandidateStore,
)
from app.creator.voice_design import (
    CreatorVoiceDesignGenerator,
    CreatorVoiceDesignRequest,
    CreatorVoiceDesignUnavailable,
    DEFAULT_CREATOR_VOICE_DESIGN_TEXT,
)
from app.creator.voice_identity import (
    CreatorVoiceCandidateKind,
)
from app.qwen_voice_design import (
    QWEN_VOICE_DESIGN_COLD_REQUIRED_VRAM_BYTES,
    QWEN_VOICE_DESIGN_COLD_SAFETY_MARGIN_BYTES,
    QwenCreatorVoiceDesignGenerator,
    qwen_voice_design_cold_start_requirement,
)


MODEL_ID = (
    "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
)


def wav_bytes():
    output = BytesIO()

    with wave.open(
        output,
        "wb",
    ) as wav:
        wav.setnchannels(
            1
        )

        wav.setsampwidth(
            2
        )

        wav.setframerate(
            24000
        )

        wav.writeframes(
            b"\x00\x00"
            * 240
        )

    return output.getvalue()


VALID_WAV = wav_bytes()


class FakeResponse:
    def __init__(
        self,
        *,
        content=VALID_WAV,
        status_code=200,
        text="",
    ):
        self.content = content
        self.status_code = (
            status_code
        )
        self.text = text

    def raise_for_status(
        self,
    ):
        if self.status_code >= 400:
            raise requests.HTTPError(
                f"{self.status_code} "
                "Server Error"
            )


def config():
    return {
        "runtime": {
            "model": (
                "Qwen/"
                "Qwen3-TTS-12Hz-1.7B-CustomVoice"
            ),
        },
        "voice_design": {
            "endpoint_url": (
                "http://qwen-design.test/"
                "api/voice-design"
            ),
            "model": MODEL_ID,
            "attention": "sdpa",
            "generation": {
                "do_sample": True,
                "temperature": 0.75,
            },
            "timeout_seconds": 240,
            "variants_per_generation": 1,
        },
        "provisioning": {
            "model": (
                "Qwen/"
                "Qwen3-TTS-12Hz-1.7B-Base"
            ),
        },
    }


def request():
    return CreatorVoiceDesignRequest(
        description=(
            "Warm, natural adult voice "
            "with calm conversational "
            "delivery."
        ),
        preview_text=(
            DEFAULT_CREATOR_VOICE_DESIGN_TEXT
        ),
        language="English",
    )


def environment(
    tmp_path,
    *,
    post=None,
    supplied_config=None,
):
    draft_store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    creator = CompanionCreatorWebState(
        None,
        draft_store=draft_store,
    )

    creator.start()

    candidate_store = (
        CreatorVoiceCandidateStore(
            draft_store
        )
    )

    generator = (
        QwenCreatorVoiceDesignGenerator(
            config=(
                config()
                if supplied_config
                is None
                else supplied_config
            ),
            candidate_store=(
                candidate_store
            ),
            draft_id_provider=(
                creator.draft_id
            ),
            post=post,
        )
    )

    return (
        generator,
        creator,
        candidate_store,
    )


def test_qwen_design_generator_implements_provider_neutral_contract(
    tmp_path,
):
    generator, _creator, _store = (
        environment(
            tmp_path,
            post=(
                lambda *args, **kwargs: (
                    FakeResponse()
                )
            ),
        )
    )

    assert isinstance(
        generator,
        CreatorVoiceDesignGenerator,
    )


def test_qwen_design_requires_explicit_separate_endpoint(
    tmp_path,
):
    value = config()

    del value[
        "voice_design"
    ][
        "endpoint_url"
    ]

    draft_store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    with pytest.raises(
        ValueError,
        match=(
            "voice_design.endpoint_url"
        ),
    ):
        QwenCreatorVoiceDesignGenerator(
            config=value,
            candidate_store=(
                CreatorVoiceCandidateStore(
                    draft_store
                )
            ),
            draft_id_provider=(
                lambda: None
            ),
        )


def test_qwen_design_does_not_infer_endpoint_from_runtime_configuration(
    tmp_path,
):
    value = {
        "runtime": {
            "model": "runtime-model",
            "endpoint_url": (
                "http://runtime.test/"
                "api/synthesize"
            ),
        },
        "voice_design": {
            "model": MODEL_ID,
        },
    }

    draft_store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    with pytest.raises(
        ValueError,
        match=(
            "voice_design.endpoint_url"
        ),
    ):
        QwenCreatorVoiceDesignGenerator(
            config=value,
            candidate_store=(
                CreatorVoiceCandidateStore(
                    draft_store
                )
            ),
            draft_id_provider=(
                lambda: None
            ),
        )


def test_qwen_design_copies_provider_configuration(
    tmp_path,
):
    supplied = config()

    generator, _creator, _store = (
        environment(
            tmp_path,
            supplied_config=supplied,
            post=(
                lambda *args, **kwargs: (
                    FakeResponse()
                )
            ),
        )
    )

    supplied[
        "voice_design"
    ][
        "generation"
    ][
        "temperature"
    ] = 0.1

    assert (
        generator
        .voice_design_config[
            "generation"
        ][
            "temperature"
        ]
        == 0.75
    )


def test_qwen_design_accepts_explicit_local_placement(
    tmp_path,
):
    value = config()

    value[
        "voice_design"
    ][
        "deployment"
    ] = "local"

    value[
        "voice_design"
    ][
        "execution_target"
    ] = "accelerator"

    value[
        "voice_design"
    ][
        "resource_id"
    ] = "nvidia:GPU-example"

    generator, _creator, _store = (
        environment(
            tmp_path,
            supplied_config=value,
            post=(
                lambda *args, **kwargs: (
                    FakeResponse()
                )
            ),
        )
    )

    assert (
        generator
        .voice_design_config[
            "deployment"
        ]
        == "local"
    )

    assert (
        generator
        .voice_design_config[
            "execution_target"
        ]
        == "accelerator"
    )

    assert (
        generator
        .voice_design_config[
            "resource_id"
        ]
        == "nvidia:GPU-example"
    )


def test_qwen_design_accepts_explicit_cpu_placement(
    tmp_path,
):
    value = config()

    value[
        "voice_design"
    ][
        "deployment"
    ] = "local"

    value[
        "voice_design"
    ][
        "execution_target"
    ] = "cpu"

    generator, _creator, _store = (
        environment(
            tmp_path,
            supplied_config=value,
            post=(
                lambda *args, **kwargs: (
                    FakeResponse()
                )
            ),
        )
    )

    assert (
        generator
        .voice_design_config[
            "execution_target"
        ]
        == "cpu"
    )

    assert (
        generator
        .voice_design_config[
            "resource_id"
        ]
        is None
    )


@pytest.mark.parametrize(
    "execution_target",
    (
        "",
        "gpu",
        "auto",
    ),
)
def test_qwen_design_rejects_invalid_execution_target(
    tmp_path,
    execution_target,
):
    value = config()

    value[
        "voice_design"
    ][
        "deployment"
    ] = "local"

    value[
        "voice_design"
    ][
        "execution_target"
    ] = execution_target

    with pytest.raises(
        ValueError,
        match="execution_target",
    ):
        QwenCreatorVoiceDesignGenerator(
            config=value,
            candidate_store=(
                CreatorVoiceCandidateStore(
                    CreatorDraftStore(
                        tmp_path
                        / "creator-drafts"
                    )
                )
            ),
            draft_id_provider=(
                lambda: None
            ),
        )


@pytest.mark.parametrize(
    "deployment",
    (
        None,
        "remote",
    ),
)
def test_qwen_design_rejects_execution_target_without_local_deployment(
    tmp_path,
    deployment,
):
    value = config()

    value[
        "voice_design"
    ][
        "execution_target"
    ] = "cpu"

    if deployment is not None:
        value[
            "voice_design"
        ][
            "deployment"
        ] = deployment

    with pytest.raises(
        ValueError,
        match=(
            "execution_target.*requires "
            "deployment 'local'"
        ),
    ):
        QwenCreatorVoiceDesignGenerator(
            config=value,
            candidate_store=(
                CreatorVoiceCandidateStore(
                    CreatorDraftStore(
                        tmp_path
                        / "creator-drafts"
                    )
                )
            ),
            draft_id_provider=(
                lambda: None
            ),
        )


def test_qwen_design_cpu_rejects_accelerator_resource(
    tmp_path,
):
    value = config()

    value[
        "voice_design"
    ].update(
        {
            "deployment": "local",
            "execution_target": "cpu",
            "resource_id": (
                "nvidia:GPU-example"
            ),
        }
    )

    with pytest.raises(
        ValueError,
        match=(
            "resource_id.*must be null"
        ),
    ):
        QwenCreatorVoiceDesignGenerator(
            config=value,
            candidate_store=(
                CreatorVoiceCandidateStore(
                    CreatorDraftStore(
                        tmp_path
                        / "creator-drafts"
                    )
                )
            ),
            draft_id_provider=(
                lambda: None
            ),
        )


def test_qwen_design_accelerator_requires_resource(
    tmp_path,
):
    value = config()

    value[
        "voice_design"
    ].update(
        {
            "deployment": "local",
            "execution_target": (
                "accelerator"
            ),
        }
    )

    with pytest.raises(
        ValueError,
        match=(
            "resource_id.*is required"
        ),
    ):
        QwenCreatorVoiceDesignGenerator(
            config=value,
            candidate_store=(
                CreatorVoiceCandidateStore(
                    CreatorDraftStore(
                        tmp_path
                        / "creator-drafts"
                    )
                )
            ),
            draft_id_provider=(
                lambda: None
            ),
        )


def test_qwen_design_legacy_local_resource_remains_readable(
    tmp_path,
):
    value = config()

    value[
        "voice_design"
    ][
        "deployment"
    ] = "local"

    value[
        "voice_design"
    ][
        "resource_id"
    ] = "nvidia:GPU-example"

    generator, _creator, _store = (
        environment(
            tmp_path,
            supplied_config=value,
            post=(
                lambda *args, **kwargs: (
                    FakeResponse()
                )
            ),
        )
    )

    assert (
        generator
        .voice_design_config[
            "execution_target"
        ]
        is None
    )

    assert (
        generator
        .voice_design_config[
            "resource_id"
        ]
        == "nvidia:GPU-example"
    )


@pytest.mark.parametrize(
    "deployment",
    (
        None,
        "remote",
    ),
)
def test_qwen_design_rejects_resource_without_local_deployment(
    tmp_path,
    deployment,
):
    value = config()

    value[
        "voice_design"
    ][
        "resource_id"
    ] = "nvidia:GPU-example"

    if deployment is not None:
        value[
            "voice_design"
        ][
            "deployment"
        ] = deployment

    with pytest.raises(
        ValueError,
        match=(
            "resource_id.*requires "
            "deployment 'local'"
        ),
    ):
        QwenCreatorVoiceDesignGenerator(
            config=value,
            candidate_store=(
                CreatorVoiceCandidateStore(
                    CreatorDraftStore(
                        tmp_path
                        / "creator-drafts"
                    )
                )
            ),
            draft_id_provider=(
                lambda: None
            ),
        )


def test_qwen_design_characterized_cold_start_requirement():
    value = config()

    value[
        "voice_design"
    ][
        "deployment"
    ] = "local"

    value[
        "voice_design"
    ][
        "execution_target"
    ] = "accelerator"

    value[
        "voice_design"
    ][
        "resource_id"
    ] = "nvidia:GPU-example"

    requirement = (
        qwen_voice_design_cold_start_requirement(
            value
        )
    )

    assert requirement is not None

    assert (
        requirement.resource_id
        == "nvidia:GPU-example"
    )

    assert (
        requirement.required_vram_bytes
        == QWEN_VOICE_DESIGN_COLD_REQUIRED_VRAM_BYTES
        == 4352 * 1024 * 1024
    )

    assert (
        requirement.safety_margin_bytes
        == QWEN_VOICE_DESIGN_COLD_SAFETY_MARGIN_BYTES
        == 512 * 1024 * 1024
    )


def test_qwen_design_rocm_cold_start_requirement():
    value = config()

    value[
        "voice_design"
    ][
        "deployment"
    ] = "local"

    value[
        "voice_design"
    ][
        "execution_target"
    ] = "accelerator"

    value[
        "voice_design"
    ][
        "resource_id"
    ] = "rocm:GPU-example"

    requirement = (
        qwen_voice_design_cold_start_requirement(
            value
        )
    )

    assert requirement is not None

    assert (
        requirement.resource_id
        == "rocm:GPU-example"
    )


def test_qwen_design_cpu_has_no_gpu_cold_start_requirement():
    value = config()

    value[
        "voice_design"
    ].update(
        {
            "deployment": "local",
            "execution_target": "cpu",
        }
    )

    assert (
        qwen_voice_design_cold_start_requirement(
            value
        )
        is None
    )


@pytest.mark.parametrize(
    (
        "field_name",
        "value",
    ),
    (
        (
            "deployment",
            "remote",
        ),
        (
            "resource_id",
            "amd:gpu-example",
        ),
        (
            "model",
            "Qwen/uncharacterized-model",
        ),
        (
            "attention",
            "flash_attention_2",
        ),
    ),
)
def test_qwen_design_does_not_guess_uncharacterized_cold_requirement(
    field_name,
    value,
):
    config_value = config()

    config_value[
        "voice_design"
    ][
        "deployment"
    ] = "local"

    config_value[
        "voice_design"
    ][
        "resource_id"
    ] = "nvidia:GPU-example"

    if field_name == "deployment":
        config_value[
            "voice_design"
        ].pop(
            "resource_id"
        )

    config_value[
        "voice_design"
    ][
        field_name
    ] = value

    assert (
        qwen_voice_design_cold_start_requirement(
            config_value
        )
        is None
    )


def test_qwen_design_posts_only_voice_design_contract_and_stores_candidate(
    tmp_path,
):
    captured = {}

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured[
            "url"
        ] = url

        captured[
            "json"
        ] = json

        captured[
            "timeout"
        ] = timeout

        return FakeResponse()

    (
        generator,
        creator,
        candidate_store,
    ) = environment(
        tmp_path,
        post=fake_post,
    )

    result = (
        generator
        .generate_candidates(
            request()
        )
    )

    assert captured[
        "url"
    ] == (
        "http://qwen-design.test/"
        "api/voice-design"
    )

    assert captured[
        "timeout"
    ] == 240.0

    assert captured[
        "json"
    ] == {
        "text": (
            DEFAULT_CREATOR_VOICE_DESIGN_TEXT
        ),
        "instruct": (
            "Warm, natural adult voice "
            "with calm conversational "
            "delivery."
        ),
        "language": "English",
        "voice_design": {
            "model": MODEL_ID,
            "attention": "sdpa",
            "generation": {
                "do_sample": True,
                "temperature": 0.75,
            },
        },
    }

    assert (
        "runtime"
        not in captured[
            "json"
        ]
    )

    assert (
        "provisioning"
        not in captured[
            "json"
        ]
    )

    assert len(
        result.candidates
    ) == 1

    listing = (
        result.candidates[0]
    )

    candidate = (
        listing.candidate
    )

    assert (
        candidate.provider_id
        == "qwen"
    )

    assert (
        candidate.kind
        is CreatorVoiceCandidateKind.DESIGNED
    )

    assert (
        listing.label
        == "Voice preview"
    )

    draft_id = (
        creator.draft_id()
    )

    assert draft_id is not None

    restored = (
        candidate_store.load(
            draft_id,
            candidate.candidate_id,
        )
    )

    assert (
        restored.listing
        == listing
    )

    assert (
        restored.audio_path
        .read_bytes()
        == VALID_WAV
    )

    assert (
        restored.reference_text
        == (
            DEFAULT_CREATOR_VOICE_DESIGN_TEXT
        )
    )

    assert (
        restored.language
        == "English"
    )


def test_qwen_design_uses_current_draft_at_generation_time(
    tmp_path,
):
    draft_store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    first = CompanionCreatorWebState(
        None,
        draft_store=draft_store,
    )

    first.start()

    first_id = first.draft_id()

    second = CompanionCreatorWebState(
        None,
        draft_store=draft_store,
    )

    second.start()

    second_id = second.draft_id()

    active = {
        "draft_id": second_id,
    }

    store = CreatorVoiceCandidateStore(
        draft_store
    )

    generator = (
        QwenCreatorVoiceDesignGenerator(
            config=config(),
            candidate_store=store,
            draft_id_provider=(
                lambda: active[
                    "draft_id"
                ]
            ),
            post=(
                lambda *args, **kwargs: (
                    FakeResponse()
                )
            ),
        )
    )

    result = generator.generate_candidates(
        request()
    )

    candidate_id = (
        result
        .candidates[0]
        .candidate
        .candidate_id
    )

    assert first_id is not None
    assert second_id is not None

    assert store.list(
        first_id
    ) == ()

    assert (
        store.load(
            second_id,
            candidate_id,
        )
        .listing
        == result.candidates[0]
    )


def test_qwen_design_requires_active_creator_draft(
    tmp_path,
):
    draft_store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    calls = []

    generator = (
        QwenCreatorVoiceDesignGenerator(
            config=config(),
            candidate_store=(
                CreatorVoiceCandidateStore(
                    draft_store
                )
            ),
            draft_id_provider=(
                lambda: None
            ),
            post=(
                lambda *args, **kwargs: (
                    calls.append(
                        (
                            args,
                            kwargs,
                        )
                    )
                )
            ),
        )
    )

    with pytest.raises(
        CreatorVoiceDesignUnavailable,
        match="active creator draft",
    ):
        generator.generate_candidates(
            request()
        )

    assert calls == []


def test_qwen_design_wraps_transport_failure(
    tmp_path,
):
    def broken_post(
        *args,
        **kwargs,
    ):
        raise requests.ConnectionError(
            "offline"
        )

    generator, _creator, _store = (
        environment(
            tmp_path,
            post=broken_post,
        )
    )

    with pytest.raises(
        CreatorVoiceDesignUnavailable,
        match="could not be reached",
    ):
        generator.generate_candidates(
            request()
        )


def test_qwen_design_includes_service_error_body(
    tmp_path,
):
    generator, _creator, _store = (
        environment(
            tmp_path,
            post=(
                lambda *args, **kwargs: (
                    FakeResponse(
                        status_code=503,
                        text=(
                            '{"detail":'
                            '"gpu failure"}'
                        ),
                    )
                )
            ),
        )
    )

    with pytest.raises(
        CreatorVoiceDesignUnavailable,
        match="gpu failure",
    ):
        generator.generate_candidates(
            request()
        )


def test_qwen_design_rejects_non_wav_response(
    tmp_path,
):
    generator, _creator, _store = (
        environment(
            tmp_path,
            post=(
                lambda *args, **kwargs: (
                    FakeResponse(
                        content=(
                            b'{"status":"ok"}'
                        )
                    )
                )
            ),
        )
    )

    with pytest.raises(
        CreatorVoiceDesignUnavailable,
        match="WAV audio",
    ):
        generator.generate_candidates(
            request()
        )


def test_qwen_design_rejects_non_request(
    tmp_path,
):
    generator, _creator, _store = (
        environment(
            tmp_path,
            post=(
                lambda *args, **kwargs: (
                    FakeResponse()
                )
            ),
        )
    )

    with pytest.raises(
        TypeError,
        match="CreatorVoiceDesignRequest",
    ):
        generator.generate_candidates(
            "voice request"
        )


def test_qwen_design_rejects_invalid_post(
    tmp_path,
):
    draft_store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    with pytest.raises(
        TypeError,
        match="post",
    ):
        QwenCreatorVoiceDesignGenerator(
            config=config(),
            candidate_store=(
                CreatorVoiceCandidateStore(
                    draft_store
                )
            ),
            draft_id_provider=(
                lambda: None
            ),
            post="not-callable",
        )


@pytest.mark.parametrize(
    "field_name",
    (
        "model",
        "endpoint_url",
    ),
)
def test_qwen_design_requires_provider_identity_fields(
    tmp_path,
    field_name,
):
    value = config()

    del value[
        "voice_design"
    ][
        field_name
    ]

    draft_store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    with pytest.raises(
        ValueError,
        match=field_name,
    ):
        QwenCreatorVoiceDesignGenerator(
            config=value,
            candidate_store=(
                CreatorVoiceCandidateStore(
                    draft_store
                )
            ),
            draft_id_provider=(
                lambda: None
            ),
        )


def test_qwen_design_rejects_unknown_voice_design_config(
    tmp_path,
):
    value = config()

    value[
        "voice_design"
    ][
        "runtime"
    ] = {
        "model": "wrong-boundary",
    }

    draft_store = CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    with pytest.raises(
        ValueError,
        match="Unsupported",
    ):
        QwenCreatorVoiceDesignGenerator(
            config=value,
            candidate_store=(
                CreatorVoiceCandidateStore(
                    draft_store
                )
            ),
            draft_id_provider=(
                lambda: None
            ),
        )


def test_qwen_design_ignores_other_provider_config_sections(
    tmp_path,
):
    value = config()

    value[
        "runtime"
    ] = "owned elsewhere"

    value[
        "provisioning"
    ] = [
        "owned",
        "elsewhere",
    ]

    generator, _creator, _store = (
        environment(
            tmp_path,
            supplied_config=value,
            post=(
                lambda *args, **kwargs: (
                    FakeResponse()
                )
            ),
        )
    )

    assert (
        generator
        .voice_design_config[
            "model"
        ]
        == MODEL_ID
    )


# ---------- multi-variant generation ----------


def variant_config(count):
    value = config()
    value["voice_design"]["variants_per_generation"] = count
    return value


def test_qwen_design_generates_four_variants_by_default(tmp_path):
    calls = []

    def fake_post(url, *, json, timeout):
        calls.append(url)
        return FakeResponse()

    supplied = config()
    supplied["voice_design"].pop("variants_per_generation")

    generator, _creator, _store = environment(
        tmp_path,
        post=fake_post,
        supplied_config=supplied,
    )

    result = generator.generate_candidates(request())

    assert len(calls) == 4
    assert len(result.candidates) == 4
    assert result.failed_variants == 0
    assert [listing.label for listing in result.candidates] == [
        "Voice preview 1 of 4",
        "Voice preview 2 of 4",
        "Voice preview 3 of 4",
        "Voice preview 4 of 4",
    ]


def test_qwen_design_reports_variant_progress(tmp_path):
    seen = []

    generator, _creator, _store = environment(
        tmp_path,
        post=(lambda *args, **kwargs: FakeResponse()),
        supplied_config=variant_config(3),
    )

    generator.generate_candidates(
        request(),
        progress_callback=lambda index, total: seen.append(
            (index, total)
        ),
    )

    assert seen == [(1, 3), (2, 3), (3, 3)]


def test_qwen_design_survives_progress_callback_errors(tmp_path):
    def broken_callback(index, total):
        raise RuntimeError("observer exploded")

    generator, _creator, _store = environment(
        tmp_path,
        post=(lambda *args, **kwargs: FakeResponse()),
        supplied_config=variant_config(2),
    )

    result = generator.generate_candidates(
        request(),
        progress_callback=broken_callback,
    )

    assert len(result.candidates) == 2


def test_qwen_design_keeps_succeeded_variants_on_partial_failure(tmp_path):
    attempts = []

    def flaky_post(url, *, json, timeout):
        attempts.append(url)
        if len(attempts) == 3:
            raise requests.ConnectionError("service hiccup")
        return FakeResponse()

    generator, _creator, _store = environment(
        tmp_path,
        post=flaky_post,
        supplied_config=variant_config(4),
    )

    result = generator.generate_candidates(request())

    assert len(result.candidates) == 3
    assert result.failed_variants == 1
    assert len(attempts) == 4


def test_qwen_design_raises_when_every_variant_fails(tmp_path):
    def broken_post(url, *, json, timeout):
        raise requests.ConnectionError("service down")

    generator, _creator, _store = environment(
        tmp_path,
        post=broken_post,
        supplied_config=variant_config(3),
    )

    with pytest.raises(CreatorVoiceDesignUnavailable):
        generator.generate_candidates(request())


@pytest.mark.parametrize(
    "supplied_count",
    [0, -1, 9, True, "4", 1.5],
)
def test_qwen_design_variant_count_validation_param(supplied_count):
    with pytest.raises(ValueError):
        QwenCreatorVoiceDesignGenerator(
            config=variant_config(supplied_count),
            candidate_store=CreatorVoiceCandidateStore(
                CreatorDraftStore("/tmp/unused-variant-tests")
            ),
            draft_id_provider=lambda: "draft",
        )


def test_qwen_design_accepts_explicit_mps_placement(
    tmp_path,
):
    value = config()

    value[
        "voice_design"
    ][
        "deployment"
    ] = "local"

    value[
        "voice_design"
    ][
        "execution_target"
    ] = "mps"

    generator, _creator, _store = (
        environment(
            tmp_path,
            supplied_config=value,
            post=(
                lambda *args, **kwargs: (
                    FakeResponse()
                )
            ),
        )
    )

    assert (
        generator
        .voice_design_config[
            "execution_target"
        ]
        == "mps"
    )

    assert (
        generator
        .voice_design_config[
            "resource_id"
        ]
        is None
    )


def test_qwen_design_mps_rejects_accelerator_resource(
    tmp_path,
):
    value = config()

    value[
        "voice_design"
    ].update(
        {
            "deployment": "local",
            "execution_target": "mps",
            "resource_id": (
                "nvidia:GPU-example"
            ),
        }
    )

    with pytest.raises(
        ValueError,
        match=(
            "resource_id.*must be null"
        ),
    ):
        QwenCreatorVoiceDesignGenerator(
            config=value,
            candidate_store=(
                CreatorVoiceCandidateStore(
                    CreatorDraftStore(
                        tmp_path
                        / "creator-drafts"
                    )
                )
            ),
            draft_id_provider=(
                lambda: None
            ),
        )
