import pytest

from app.speech_provider_selection import (
    SpeechProviderSelection,
)


def test_speech_provider_selection_normalizes_identity():
    selection = SpeechProviderSelection(
        provider_id="  qwen  ",
        deployment="  remote  ",
        endpoint_url=(
            "  http://127.0.0.1:9000  "
        ),
        config={
            "runtime": {
                "model": "qwen-runtime",
            }
        },
    )

    assert selection.provider_id == "qwen"

    assert selection.deployment == "remote"

    assert selection.endpoint_url == (
        "http://127.0.0.1:9000"
    )

    assert selection.config == {
        "runtime": {
            "model": "qwen-runtime",
        }
    }


def test_speech_provider_selection_copies_config():
    supplied = {
        "runtime": {
            "model": "runtime-a",
        }
    }

    selection = SpeechProviderSelection(
        provider_id="qwen",
        config=supplied,
    )

    supplied["runtime"][
        "model"
    ] = "mutated"

    assert selection.config[
        "runtime"
    ]["model"] == "runtime-a"


def test_speech_provider_selection_from_value_copies_existing():
    original = SpeechProviderSelection(
        provider_id="qwen",
        config={
            "runtime": {
                "model": "runtime-a",
            }
        },
    )

    copied = (
        SpeechProviderSelection
        .from_value(
            original
        )
    )

    assert copied == original
    assert copied is not original

    original.config[
        "runtime"
    ]["model"] = "mutated"

    assert copied.config[
        "runtime"
    ]["model"] == "runtime-a"


def test_speech_provider_selection_rejects_unknown_fields():
    with pytest.raises(
        ValueError,
        match="Unsupported",
    ):
        (
            SpeechProviderSelection
            .from_value(
                {
                    "provider_id": "qwen",
                    "model_key": (
                        "not-generic-authority"
                    ),
                }
            )
        )


def test_speech_provider_selection_requires_provider_id():
    with pytest.raises(
        ValueError,
        match="provider_id",
    ):
        (
            SpeechProviderSelection
            .from_value(
                {
                    "endpoint_url": (
                        "http://127.0.0.1:9000"
                    ),
                }
            )
        )


def test_speech_provider_selection_rejects_non_json_config():
    with pytest.raises(
        ValueError,
        match="JSON-compatible",
    ):
        SpeechProviderSelection(
            provider_id="qwen",
            config={
                "bad": object(),
            },
        )



def test_speech_provider_legacy_mapping_has_unspecified_deployment():
    selection = (
        SpeechProviderSelection
        .from_value(
            {
                "provider_id": "qwen",
                "endpoint_url": (
                    "http://127.0.0.1:9000"
                ),
            }
        )
    )

    assert selection.deployment is None


@pytest.mark.parametrize(
    "deployment",
    [
        "automatic",
        "localhost",
        "",
    ],
)
def test_speech_provider_rejects_invalid_deployment(
    deployment,
):
    with pytest.raises(
        ValueError,
        match="deployment",
    ):
        SpeechProviderSelection(
            provider_id="qwen",
            deployment=deployment,
        )
