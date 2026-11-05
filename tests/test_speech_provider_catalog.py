import pytest

from app.builtin_speech_provider_catalog import (
    BuiltinSpeechProviderCatalog,
)
from app.speech_provider_catalog import (
    AvailableSpeechProvider,
    SpeechProviderCatalog,
)
from app.speech_provider_selection import (
    SpeechProviderSelection,
)


def selection(
    *,
    provider_id="alltalk",
    endpoint_url=(
        "http://speech.test/api/tts-generate"
    ),
):
    return SpeechProviderSelection(
        provider_id=provider_id,
        endpoint_url=endpoint_url,
        config={
            "host_output_dir": "/tmp",
        },
    )


def test_available_speech_provider_normalizes_metadata():
    provider = AvailableSpeechProvider(
        provider_id="  alltalk  ",
        display_name="  AllTalk  ",
        description=(
            "  Local speech server.  "
        ),
        endpoint_required=True,
        default_selection=selection(),
    )

    assert provider.provider_id == "alltalk"
    assert provider.display_name == "AllTalk"

    assert provider.description == (
        "Local speech server."
    )


def test_available_speech_provider_copies_default_selection():
    original = selection()

    provider = AvailableSpeechProvider(
        provider_id="alltalk",
        display_name="AllTalk",
        description="Local speech server.",
        endpoint_required=True,
        default_selection=original,
    )

    original.config[
        "host_output_dir"
    ] = "/mutated"

    assert (
        provider
        .default_selection
        .config[
            "host_output_dir"
        ]
        == "/tmp"
    )


def test_available_speech_provider_requires_matching_identity():
    with pytest.raises(
        ValueError,
        match="must match",
    ):
        AvailableSpeechProvider(
            provider_id="alltalk",
            display_name="AllTalk",
            description="Local speech server.",
            endpoint_required=True,
            default_selection=selection(
                provider_id="qwen"
            ),
        )


def test_available_speech_provider_enforces_required_endpoint():
    with pytest.raises(
        ValueError,
        match="endpoint_url",
    ):
        AvailableSpeechProvider(
            provider_id="alltalk",
            display_name="AllTalk",
            description="Local speech server.",
            endpoint_required=True,
            default_selection=selection(
                endpoint_url=None
            ),
        )


def test_builtin_catalog_implements_provider_contract():
    catalog = (
        BuiltinSpeechProviderCatalog()
    )

    assert isinstance(
        catalog,
        SpeechProviderCatalog,
    )


def test_builtin_catalog_exposes_alltalk_defaults():
    catalog = (
        BuiltinSpeechProviderCatalog()
    )

    providers = (
        catalog.list_providers()
    )

    assert len(providers) == 2

    provider = providers[0]

    assert provider.provider_id == "alltalk"
    assert provider.display_name == "AllTalk"
    assert provider.endpoint_required is True

    assert (
        provider
        .default_selection
        .endpoint_url
        == (
            "http://127.0.0.1:7851/"
            "api/tts-generate"
        )
    )

    assert (
        provider
        .default_selection
        .config
        == {
            "host_output_dir": (
                "~/alltalk/outputs"
            ),
            "language": "en",
            "timeout_seconds": 180,
        }
    )


def test_builtin_catalog_exposes_qwen_runtime_and_voice_design_defaults():
    providers = (
        BuiltinSpeechProviderCatalog()
        .list_providers()
    )

    qwen = next(
        provider
        for provider in providers
        if provider.provider_id == "qwen"
    )

    assert qwen.display_name == "Qwen3-TTS"

    assert qwen.endpoint_required is True

    assert (
        qwen.default_selection.provider_id
        == "qwen"
    )

    assert (
        qwen.default_selection.endpoint_url
        == (
            "http://127.0.0.1:9000/"
            "api/synthesize"
        )
    )

    assert (
        qwen.default_selection.config
        == {
            "runtime": {
                "model": (
                    "Qwen/"
                    "Qwen3-TTS-12Hz-"
                    "1.7B-CustomVoice"
                ),
                "attention": "sdpa",
            },
            "voice_design": {
                "endpoint_url": (
                    "http://127.0.0.1:9001/"
                    "api/voice-design"
                ),
                "deployment": "local",
                "execution_target": None,
                "model": (
                    "Qwen/"
                    "Qwen3-TTS-12Hz-"
                    "1.7B-VoiceDesign"
                ),
                "attention": "sdpa",
                "generation": {},
            },
        }
    )


def test_builtin_catalog_keeps_qwen_service_externally_managed():
    qwen = next(
        provider
        for provider
        in (
            BuiltinSpeechProviderCatalog()
            .list_providers()
        )
        if provider.provider_id == "qwen"
    )

    config = (
        qwen.default_selection.config
    )

    assert set(config) == {
        "runtime",
        "voice_design",
    }

    assert set(
        config["runtime"]
    ) == {
        "model",
        "attention",
    }

    assert set(
        config["voice_design"]
    ) == {
        "endpoint_url",
        "deployment",
        "execution_target",
        "model",
        "attention",
        "generation",
    }

    assert (
        config[
            "voice_design"
        ][
            "endpoint_url"
        ]
        == (
            "http://127.0.0.1:9001/"
            "api/voice-design"
        )
    )

    assert (
        config[
            "voice_design"
        ][
            "model"
        ]
        == (
            "Qwen/"
            "Qwen3-TTS-12Hz-"
            "1.7B-VoiceDesign"
        )
    )

    assert "model_path" not in config
    assert "voice_root" not in config
    assert "python" not in config
    assert "command" not in config
    assert "process" not in config


def test_qwen_catalog_declares_voice_design_locality_separately():
    provider = next(
        provider
        for provider
        in BuiltinSpeechProviderCatalog()
        .list_providers()
        if provider.provider_id
        == "qwen"
    )

    selection = (
        provider.default_selection
    )

    assert selection is not None

    assert selection.deployment is None

    voice_design = (
        selection.config[
            "voice_design"
        ]
    )

    assert (
        voice_design[
            "deployment"
        ]
        == "local"
    )

    assert (
        voice_design[
            "execution_target"
        ]
        is None
    )

    assert (
        "resource_id"
        not in voice_design
    )


def test_qwen_catalog_publishes_characterized_runtime_fitment():
    from app.resource_fitment import (
        ACCELERATOR_MEMORY,
    )

    provider = next(
        provider
        for provider
        in BuiltinSpeechProviderCatalog()
        .list_providers()
        if provider.provider_id
        == "qwen"
    )

    profile = provider.runtime_fitment

    assert profile is not None

    assert (
        profile.workload_id
        == (
            "speech:qwen:"
            "Qwen3-TTS-12Hz-1.7B-CustomVoice"
        )
    )

    assert len(
        profile.modes
    ) == 1

    mode = profile.modes[0]

    assert mode.mode_id == "nvidia_gpu"

    assert (
        mode.resource_kind
        == ACCELERATOR_MEMORY
    )

    assert (
        mode.required_memory_bytes
        == (
            5
            * 1024
            * 1024
            * 1024
        )
    )

    assert (
        mode.safety_margin_bytes
        == (
            512
            * 1024
            * 1024
        )
    )

    assert (
        mode.supported_backends
        == (
            "nvidia",
        )
    )

    assert provider.advisory_notes

    assert any(
        "CPU"
        in note
        and "not yet"
        in note
        for note
        in provider.advisory_notes
    )


def test_alltalk_catalog_does_not_guess_runtime_fitment():
    provider = next(
        provider
        for provider
        in BuiltinSpeechProviderCatalog()
        .list_providers()
        if provider.provider_id
        == "alltalk"
    )

    assert provider.runtime_fitment is None
    assert provider.advisory_notes == ()
