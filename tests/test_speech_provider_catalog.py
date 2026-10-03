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

    assert len(providers) == 1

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
