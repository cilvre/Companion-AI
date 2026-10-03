import pytest

from app.model_catalog import (
    AvailableModel,
)


def test_available_model_accepts_discovery_metadata():
    model = AvailableModel(
        provider_id="lmstudio",
        endpoint_url=(
            "http://127.0.0.1:1234"
        ),
        model_key="model-a",
        display_name="Model A",
        size_bytes=1024,
        params_string="8B",
        architecture="llama",
        max_context_length=131072,
        format="gguf",
        vision=False,
        trained_for_tool_use=True,
        loaded=True,
        loaded_instance_count=1,
        loaded_instance_identifier=(
            "model-a-runtime"
        ),
        loaded_load_config={
            "contextLength": 8192,
        },
    )

    assert model.model_key == "model-a"
    assert model.loaded is True

    assert (
        model.loaded_instance_identifier
        == "model-a-runtime"
    )


def test_loaded_state_must_match_instance_count():
    with pytest.raises(
        ValueError,
        match="loaded must match",
    ):
        AvailableModel(
            provider_id="lmstudio",
            endpoint_url=(
                "http://127.0.0.1:1234"
            ),
            model_key="model-a",
            display_name="Model A",
            loaded=True,
            loaded_instance_count=0,
        )


def test_ambiguous_loaded_instances_cannot_publish_singular_config():
    with pytest.raises(
        ValueError,
        match="exactly one",
    ):
        AvailableModel(
            provider_id="lmstudio",
            endpoint_url=(
                "http://127.0.0.1:1234"
            ),
            model_key="model-a",
            display_name="Model A",
            loaded=True,
            loaded_instance_count=2,
            loaded_instance_identifier=(
                "guessed-instance"
            ),
        )
