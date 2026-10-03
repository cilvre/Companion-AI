import pytest

from app.model_selection import (
    ModelSelection,
)


def test_model_selection_normalizes_text():
    selection = ModelSelection(
        provider_id=" lmstudio ",
        endpoint_url=(
            " http://127.0.0.1:1234 "
        ),
        model_key=(
            " hermes-3-llama-3.1-8b "
        ),
        instance_identifier=(
            " hermes-runtime "
        ),
        load_config={
            "contextLength": 8192,
        },
    )

    assert (
        selection.provider_id
        == "lmstudio"
    )

    assert (
        selection.endpoint_url
        == "http://127.0.0.1:1234"
    )

    assert (
        selection.model_key
        == "hermes-3-llama-3.1-8b"
    )

    assert (
        selection.instance_identifier
        == "hermes-runtime"
    )


def test_downloaded_model_can_be_selected_before_instance_exists():
    selection = ModelSelection(
        provider_id="lmstudio",
        endpoint_url=(
            "http://127.0.0.1:1234"
        ),
        model_key=(
            "qwen/qwen3-8b"
        ),
    )

    assert (
        selection.instance_identifier
        is None
    )

    assert selection.load_config is None


def test_load_config_accepts_lmstudio_serialized_shape():
    selection = ModelSelection(
        provider_id="lmstudio",
        endpoint_url=(
            "http://127.0.0.1:1234"
        ),
        model_key=(
            "hermes-3-llama-3.1-8b"
        ),
        instance_identifier=(
            "hermes-3-llama-3.1-8b"
        ),
        load_config={
            "gpu": {
                "ratio": 0.625,
            },
            "contextLength": 8192,
            "flashAttention": True,
        },
    )

    assert selection.load_config == {
        "gpu": {
            "ratio": 0.625,
        },
        "contextLength": 8192,
        "flashAttention": True,
    }


def test_load_config_is_defensively_copied():
    config = {
        "gpu": {
            "ratio": 0.625,
        },
    }

    selection = ModelSelection(
        provider_id="lmstudio",
        model_key="model-a",
        load_config=config,
    )

    config["gpu"]["ratio"] = 0.1

    assert (
        selection.load_config[
            "gpu"
        ]["ratio"]
        == 0.625
    )


def test_load_config_rejects_non_json_values():
    with pytest.raises(
        ValueError,
        match="JSON-compatible",
    ):
        ModelSelection(
            provider_id="lmstudio",
            model_key="model-a",
            load_config={
                "bad": object(),
            },
        )


def test_from_value_rejects_unknown_fields():
    with pytest.raises(
        ValueError,
        match="Unsupported",
    ):
        ModelSelection.from_value(
            {
                "provider_id": "lmstudio",
                "model_key": "model-a",
                "display_name": "Not authority",
            },
            field_name="chat_model",
        )


def test_from_value_requires_provider_and_model_key():
    with pytest.raises(
        ValueError,
        match="missing",
    ):
        ModelSelection.from_value(
            {
                "provider_id": "lmstudio",
            },
            field_name="chat_model",
        )



def test_from_value_copies_existing_model_selection():
    original = ModelSelection(
        provider_id="lmstudio",
        model_key="model-a",
        load_config={
            "gpu": {
                "ratio": 0.625,
            },
            "contextLength": 8192,
        },
    )

    copied = ModelSelection.from_value(
        original,
        field_name="chat_model",
    )

    assert copied == original
    assert copied is not original

    original.load_config[
        "gpu"
    ]["ratio"] = 0.1

    original.load_config[
        "contextLength"
    ] = 4096

    assert (
        copied.load_config[
            "gpu"
        ]["ratio"]
        == 0.625
    )

    assert (
        copied.load_config[
            "contextLength"
        ]
        == 8192
    )
