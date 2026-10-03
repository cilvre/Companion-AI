import pytest

from app.model_provider_selection import (
    ModelProviderSelection,
)


def test_model_provider_selection_normalizes_identity():
    selection = ModelProviderSelection(
        provider_id="  lmstudio  ",
        deployment="  local  ",
        endpoint_url=(
            "  http://127.0.0.1:1234  "
        ),
        config={
            "discovery": {
                "timeout_seconds": 5,
            }
        },
    )

    assert (
        selection.provider_id
        == "lmstudio"
    )

    assert selection.deployment == "local"

    assert (
        selection.endpoint_url
        == "http://127.0.0.1:1234"
    )

    assert selection.config == {
        "discovery": {
            "timeout_seconds": 5,
        }
    }


def test_model_provider_selection_copies_config():
    supplied = {
        "discovery": {
            "timeout_seconds": 5,
        }
    }

    selection = ModelProviderSelection(
        provider_id="lmstudio",
        config=supplied,
    )

    supplied[
        "discovery"
    ][
        "timeout_seconds"
    ] = 99

    assert (
        selection.config[
            "discovery"
        ][
            "timeout_seconds"
        ]
        == 5
    )


def test_model_provider_selection_from_value_copies_existing():
    original = ModelProviderSelection(
        provider_id="lmstudio",
        endpoint_url=(
            "http://127.0.0.1:1234"
        ),
        config={
            "discovery": {
                "timeout_seconds": 5,
            }
        },
    )

    copied = (
        ModelProviderSelection
        .from_value(
            original
        )
    )

    assert copied == original
    assert copied is not original

    original.config[
        "discovery"
    ][
        "timeout_seconds"
    ] = 99

    assert (
        copied.config[
            "discovery"
        ][
            "timeout_seconds"
        ]
        == 5
    )


def test_model_provider_selection_rejects_unknown_fields():
    with pytest.raises(
        ValueError,
        match="Unsupported",
    ):
        (
            ModelProviderSelection
            .from_value(
                {
                    "provider_id": "lmstudio",
                    "model_key": (
                        "not-provider-config"
                    ),
                }
            )
        )


def test_model_provider_selection_requires_provider_id():
    with pytest.raises(
        ValueError,
        match="provider_id",
    ):
        (
            ModelProviderSelection
            .from_value(
                {
                    "endpoint_url": (
                        "http://127.0.0.1:1234"
                    ),
                }
            )
        )


def test_model_provider_selection_rejects_non_json_config():
    with pytest.raises(
        ValueError,
        match="JSON-compatible",
    ):
        ModelProviderSelection(
            provider_id="lmstudio",
            config={
                "bad": object(),
            },
        )



def test_model_provider_legacy_mapping_has_unspecified_deployment():
    selection = (
        ModelProviderSelection
        .from_value(
            {
                "provider_id": "lmstudio",
                "endpoint_url": (
                    "http://127.0.0.1:1234"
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
def test_model_provider_rejects_invalid_deployment(
    deployment,
):
    with pytest.raises(
        ValueError,
        match="deployment",
    ):
        ModelProviderSelection(
            provider_id="lmstudio",
            deployment=deployment,
        )
