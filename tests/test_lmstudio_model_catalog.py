from types import SimpleNamespace

import pytest

from app.lmstudio_model_catalog import (
    LMStudioModelCatalog,
)
from app.model_catalog import (
    ModelCatalogUnavailable,
)


class FakeLoadConfig:
    def __init__(
        self,
        value,
    ):
        self.value = value

    def to_dict(
        self,
    ):
        return dict(
            self.value
        )


class FakeLoaded:
    def __init__(
        self,
        identifier,
        model_key,
        load_config=None,
    ):
        self.identifier = identifier
        self.model_key = model_key
        self.load_config = (
            load_config
            or {
                "contextLength": 8192,
            }
        )

    def get_info(
        self,
    ):
        return SimpleNamespace(
            model_key=self.model_key
        )

    def get_load_config(
        self,
    ):
        return FakeLoadConfig(
            self.load_config
        )


class FakeDownloaded:
    def __init__(
        self,
        model_key,
        display_name,
        *,
        params_string="8B",
        architecture="llama",
    ):
        self.info = SimpleNamespace(
            model_key=model_key,
            display_name=display_name,
            size_bytes=4_000_000_000,
            params_string=params_string,
            architecture=architecture,
            max_context_length=131072,
            format="gguf",
            vision=False,
            trained_for_tool_use=False,
        )


class FakeLlm:
    def __init__(
        self,
        downloaded,
        loaded,
    ):
        self.downloaded = tuple(
            downloaded
        )

        self.loaded = tuple(
            loaded
        )

        self.list_downloaded_calls = 0
        self.list_loaded_calls = 0

    def list_downloaded(
        self,
    ):
        self.list_downloaded_calls += 1
        return self.downloaded

    def list_loaded(
        self,
    ):
        self.list_loaded_calls += 1
        return self.loaded

    def model(
        self,
        *_args,
        **_kwargs,
    ):
        pytest.fail(
            "catalog must never use get-or-load"
        )

    def load_new_instance(
        self,
        *_args,
        **_kwargs,
    ):
        pytest.fail(
            "catalog must never load models"
        )

    def unload(
        self,
        *_args,
        **_kwargs,
    ):
        pytest.fail(
            "catalog must never unload models"
        )


class FakeClient:
    def __init__(
        self,
        downloaded,
        loaded,
    ):
        self.llm = FakeLlm(
            downloaded,
            loaded,
        )

        self.closed = False

    def close(
        self,
    ):
        self.closed = True


def factory_for(
    downloaded,
    loaded=(),
):
    client = FakeClient(
        downloaded,
        loaded,
    )

    calls = []

    def factory(
        api_host,
    ):
        calls.append(
            api_host
        )

        return client

    return (
        factory,
        client,
        calls,
    )


def test_catalog_lists_downloaded_models_without_loading():
    factory, client, calls = factory_for(
        (
            FakeDownloaded(
                "model-b",
                "Zulu",
            ),
            FakeDownloaded(
                "model-a",
                "Alpha",
            ),
        )
    )

    catalog = LMStudioModelCatalog(
        "http://127.0.0.1:1234/"
        "v1/chat/completions",
        client_factory=factory,
    )

    models = catalog.list_models()

    assert calls == [
        "127.0.0.1:1234",
    ]

    assert [
        model.model_key
        for model in models
    ] == [
        "model-a",
        "model-b",
    ]

    assert (
        client.llm.list_downloaded_calls
        == 1
    )

    assert (
        client.llm.list_loaded_calls
        == 1
    )

    assert client.closed is True


def test_catalog_enriches_exactly_one_loaded_instance():
    factory, _client, _calls = factory_for(
        (
            FakeDownloaded(
                "model-a",
                "Model A",
            ),
        ),
        (
            FakeLoaded(
                "runtime-a",
                "model-a",
                {
                    "gpu": {
                        "ratio": 0.625,
                    },
                    "contextLength": 8192,
                    "flashAttention": True,
                },
            ),
        ),
    )

    model = (
        LMStudioModelCatalog(
            "http://localhost:1234",
            client_factory=factory,
        )
        .list_models()[0]
    )

    assert model.loaded is True

    assert (
        model.loaded_instance_count
        == 1
    )

    assert (
        model.loaded_instance_identifier
        == "runtime-a"
    )

    assert model.loaded_load_config == {
        "gpu": {
            "ratio": 0.625,
        },
        "contextLength": 8192,
        "flashAttention": True,
    }


def test_catalog_does_not_guess_between_multiple_loaded_instances():
    factory, _client, _calls = factory_for(
        (
            FakeDownloaded(
                "model-a",
                "Model A",
            ),
        ),
        (
            FakeLoaded(
                "runtime-one",
                "model-a",
            ),
            FakeLoaded(
                "runtime-two",
                "model-a",
            ),
        ),
    )

    model = (
        LMStudioModelCatalog(
            "http://127.0.0.1:1234",
            client_factory=factory,
        )
        .list_models()[0]
    )

    assert model.loaded is True

    assert (
        model.loaded_instance_count
        == 2
    )

    assert (
        model.loaded_instance_identifier
        is None
    )

    assert (
        model.loaded_load_config
        is None
    )


def test_catalog_strips_url_path_and_credentials_from_presentation_endpoint():
    factory, _client, _calls = factory_for(
        (
            FakeDownloaded(
                "model-a",
                "Model A",
            ),
        )
    )

    model = (
        LMStudioModelCatalog(
            (
                "http://user:secret@127.0.0.1:1234"
                "/v1/chat/completions?token=hidden"
            ),
            client_factory=factory,
        )
        .list_models()[0]
    )

    assert model.endpoint_url == (
        "http://127.0.0.1:1234"
    )

    serialized = repr(
        model
    )

    assert "secret" not in serialized
    assert "hidden" not in serialized


def test_catalog_wraps_sdk_failures():
    def failed_factory(
        _api_host,
    ):
        raise RuntimeError(
            "offline"
        )

    catalog = LMStudioModelCatalog(
        "http://127.0.0.1:1234",
        client_factory=failed_factory,
    )

    with pytest.raises(
        ModelCatalogUnavailable,
        match="discovery failed",
    ):
        catalog.list_models()
