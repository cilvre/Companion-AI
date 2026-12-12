import pytest

from app.llamacpp_model_catalog import (
    LlamaCppModelCatalog,
    _params_string,
)
from app.model_catalog import (
    ModelCatalogUnavailable,
)


# Response shapes captured live from llama.cpp b12110 on the Dell
# (Qwen3.5-4B Q4_K_M, -c 8192 -ngl 99 --alias qwen3.5-4b) on
# 2026-11-06.

MODEL_PATH = (
    "/home/user/.lmstudio/models/lmstudio-community/"
    "Qwen3.5-4B-GGUF/Qwen3.5-4B-Q4_K_M.gguf"
)


def health_ok():
    return {"status": "ok"}


def props_alias(*, vision=False, n_ctx=8192):
    return {
        "default_generation_settings": {
            "n_ctx": n_ctx,
        },
        "total_slots": 4,
        "model_path": MODEL_PATH,
        "modalities": {
            "vision": vision,
            "video": False,
            "audio": False,
        },
        "build_info": "b12110-cd959bae9",
        "is_sleeping": False,
    }


def models_alias():
    return {
        "object": "list",
        "data": [
            {
                "id": "qwen3.5-4b",
                "aliases": ["qwen3.5-4b"],
                "tags": [],
                "object": "model",
                "architecture": {
                    "input_modalities": ["text"],
                    "output_modalities": ["text"],
                },
                "created": 1793985055,
                "owned_by": "llamacpp",
                "meta": {
                    "vocab_type": 2,
                    "n_vocab": 248320,
                    "n_ctx": 8192,
                    "n_ctx_train": 262144,
                    "n_embd": 2560,
                    "n_params": 4205751296,
                    "size": 2696546304,
                    "ftype": "Q4_K - Medium",
                },
            }
        ],
    }


class FakeHttp:
    def __init__(self, responses):
        self.responses = responses
        self.urls = []

    def __call__(self, url, timeout):
        self.urls.append(url)

        for marker, value in self.responses:
            if url.endswith(marker):
                if isinstance(value, Exception):
                    raise value
                return value

        raise AssertionError(f"unexpected URL {url}")


def make_catalog(responses):
    http = FakeHttp(responses)

    catalog = LlamaCppModelCatalog(
        "http://127.0.0.1:9931",
        http_get=http,
    )

    return catalog, http


def test_happy_path_alias_identity():
    catalog, http = make_catalog(
        [
            ("/health", health_ok()),
            ("/props", props_alias()),
            ("/v1/models", models_alias()),
        ]
    )

    models = catalog.list_models()

    assert len(models) == 1
    model = models[0]
    assert model.provider_id == "llamacpp"
    assert model.endpoint_url == "http://127.0.0.1:9931"
    assert model.model_key == "qwen3.5-4b"
    assert model.display_name == "qwen3.5-4b"
    assert model.size_bytes == 2696546304
    assert model.params_string == "4.2B"
    assert model.max_context_length == 8192
    assert model.format == "gguf"
    assert model.vision is False
    assert model.loaded is True
    assert model.loaded_instance_count == 1
    assert model.loaded_load_config == {
        "model_path": MODEL_PATH,
        "n_ctx": 8192,
        "build_info": "b12110-cd959bae9",
    }
    assert http.urls == [
        "http://127.0.0.1:9931/health",
        "http://127.0.0.1:9931/props",
        "http://127.0.0.1:9931/v1/models",
    ]


def test_path_identity_uses_file_stem_display():
    models_payload = models_alias()
    entry = models_payload["data"][0]
    entry["id"] = MODEL_PATH
    entry["aliases"] = []

    catalog, _ = make_catalog(
        [
            ("/health", health_ok()),
            ("/props", props_alias()),
            ("/v1/models", models_payload),
        ]
    )

    model = catalog.list_models()[0]

    assert model.model_key == MODEL_PATH
    assert (
        model.display_name
        == "Qwen3.5-4B-Q4_K_M"
    )


def test_vision_true_from_modalities():
    catalog, _ = make_catalog(
        [
            ("/health", health_ok()),
            ("/props", props_alias(vision=True)),
            ("/v1/models", models_alias()),
        ]
    )

    model = catalog.list_models()[0]

    assert model.vision is True


def test_served_n_ctx_wins_over_meta():
    payload = models_alias()
    payload["data"][0]["meta"]["n_ctx"] = 4096

    catalog, _ = make_catalog(
        [
            ("/health", health_ok()),
            ("/props", props_alias(n_ctx=8192)),
            ("/v1/models", payload),
        ]
    )

    model = catalog.list_models()[0]

    assert model.max_context_length == 8192


def test_health_not_ready_fails_closed():
    catalog, _ = make_catalog(
        [
            (
                "/health",
                {
                    "error": {
                        "code": 503,
                        "message": "Loading model",
                    }
                },
            ),
            ("/props", props_alias()),
            ("/v1/models", models_alias()),
        ]
    )

    with pytest.raises(
        ModelCatalogUnavailable,
        match="not ready",
    ):
        catalog.list_models()


def test_connection_error_maps_to_unavailable():
    catalog, _ = make_catalog(
        [
            (
                "/health",
                ConnectionError("refused"),
            ),
        ]
    )

    with pytest.raises(
        ModelCatalogUnavailable,
        match="discovery failed",
    ):
        catalog.list_models()


def test_router_mode_multiple_models_fails_closed():
    payload = models_alias()
    payload["data"].append(
        dict(payload["data"][0])
    )

    catalog, _ = make_catalog(
        [
            ("/health", health_ok()),
            ("/props", props_alias()),
            ("/v1/models", payload),
        ]
    )

    with pytest.raises(
        ModelCatalogUnavailable,
        match="exactly one model",
    ):
        catalog.list_models()


def test_missing_meta_fails_closed():
    payload = models_alias()
    del payload["data"][0]["meta"]

    catalog, _ = make_catalog(
        [
            ("/health", health_ok()),
            ("/props", props_alias()),
            ("/v1/models", payload),
        ]
    )

    with pytest.raises(
        ModelCatalogUnavailable,
        match="metadata is missing",
    ):
        catalog.list_models()


def test_endpoint_url_canonicalization():
    catalog = LlamaCppModelCatalog(
        "http://dell.local",
        http_get=FakeHttp([]),
    )

    assert (
        catalog.endpoint_url
        == "http://dell.local:9931"
    )

    with pytest.raises(ValueError):
        LlamaCppModelCatalog(
            "https://dell.local:9931",
            http_get=FakeHttp([]),
        )

    with pytest.raises(ValueError):
        LlamaCppModelCatalog(
            "   ",
            http_get=FakeHttp([]),
        )


def test_timeout_validation():
    with pytest.raises(ValueError):
        LlamaCppModelCatalog(
            "http://127.0.0.1:9931",
            http_get=FakeHttp([]),
            timeout_seconds=0,
        )


@pytest.mark.parametrize(
    "value, expected",
    [
        (4205751296, "4.2B"),
        (35000000000, "35B"),
        (1500000, "1M"),
        (0, None),
        (-5, None),
        (True, None),
        ("4B", None),
        (None, None),
    ],
)
def test_params_string(value, expected):
    assert _params_string(value) == expected


# Router-mode response shapes captured live from llama.cpp b12110
# (--models-dir + --models-preset) on the 3090box on 2026-12-12.


def router_props():
    return {
        "role": "router",
        "max_instances": 4,
        "models_autoload": True,
        "model_alias": "llama-server",
        "model_path": "none",
        "default_generation_settings": {"params": None, "n_ctx": 0},
        "build_info": "b12110-cd959bae9",
    }


def router_models(entries):
    return {"object": "list", "data": list(entries)}


def router_entry(
    model_id,
    *,
    status_value="unloaded",
    input_modalities=("text",),
):
    return {
        "id": model_id,
        "object": "model",
        "owned_by": "llamacpp",
        "status": {
            "value": status_value,
            "args": [
                "llama-server",
                "--model",
                f"/data/models/{model_id}.gguf",
            ],
        },
        "architecture": {
            "input_modalities": list(input_modalities),
            "output_modalities": ["text"],
        },
        "source": "models_dir",
        "context_length": 262144,
    }


def router_model_props(
    *,
    n_ctx=8192,
    model_path="/data/models/m.gguf",
    vision=False,
):
    return {
        "default_generation_settings": {"n_ctx": n_ctx},
        "model_path": model_path,
        "modalities": {
            "vision": vision,
            "video": False,
            "audio": False,
        },
        "build_info": "b12110-cd959bae9",
    }


def router_http_get(*, per_model_props=None, props_error=None):
    """
    Fake transport for a router endpoint.

    /props?model=X responses are controlled by per_model_props (dict)
    or props_error (exception).
    """

    def http_get(url, timeout):
        if url.endswith("/health"):
            return {"status": "ok"}

        if "/props?model=" in url:
            if props_error is not None:
                raise props_error

            return (
                per_model_props
                if per_model_props is not None
                else router_model_props()
            )

        if url.endswith("/props"):
            return router_props()

        if url.endswith("/v1/models"):
            return router_models(
                [
                    router_entry(
                        "qwen",
                        status_value="loaded",
                    ),
                    router_entry("hermes"),
                ]
            )

        raise AssertionError(f"unexpected URL {url}")

    return http_get


def test_router_endpoint_lists_every_model_with_honest_residency():
    catalog = LlamaCppModelCatalog(
        "http://router.test:10005",
        http_get=router_http_get(),
    )

    models = catalog.list_models()

    assert [m.model_key for m in models] == ["qwen", "hermes"]

    loaded, unloaded = models

    assert loaded.loaded is True
    assert loaded.loaded_instance_count == 1
    assert loaded.loadable is True
    assert loaded.max_context_length == 8192
    assert loaded.loaded_load_config["model_path"] == "/data/models/m.gguf"
    assert loaded.loaded_load_config["n_ctx"] == 8192

    assert unloaded.loaded is False
    assert unloaded.loaded_instance_count == 0
    assert unloaded.loadable is True
    assert unloaded.loaded_load_config is None
    assert unloaded.max_context_length == 8192


def test_router_per_model_props_drive_vision_flag():
    catalog = LlamaCppModelCatalog(
        "http://router.test:10005",
        http_get=router_http_get(
            per_model_props=router_model_props(vision=True),
        ),
    )

    models = catalog.list_models()

    assert all(model.vision for model in models)


def test_router_per_model_props_failure_falls_back_honestly():
    catalog = LlamaCppModelCatalog(
        "http://router.test:10005",
        http_get=router_http_get(props_error=RuntimeError("boom")),
    )

    models = catalog.list_models()

    loaded, unloaded = models

    # model_path recovered from status.args; served n_ctx unknown.
    assert loaded.loaded_load_config == {
        "model_path": "/data/models/qwen.gguf",
    }
    assert loaded.max_context_length is None
    assert unloaded.loadable is True


def test_router_empty_model_list_fails_closed():
    def http_get(url, timeout):
        if url.endswith("/v1/models"):
            return {"data": []}

        if url.endswith("/props"):
            return router_props()

        return {"status": "ok"}

    catalog = LlamaCppModelCatalog(
        "http://router.test:10005",
        http_get=http_get,
    )

    with pytest.raises(
        ModelCatalogUnavailable,
        match="router reported no models",
    ):
        catalog.list_models()


def test_router_model_path_is_url_quoted():
    seen = []

    def http_get(url, timeout):
        seen.append(url)

        if url.endswith("/health"):
            return {"status": "ok"}

        if url.endswith("/props"):
            return router_props()

        if url.endswith("/v1/models"):
            return router_models(
                [router_entry("my model/v2")]
            )

        return router_model_props()

    catalog = LlamaCppModelCatalog(
        "http://router.test:10005",
        http_get=http_get,
    )

    catalog.list_models()

    assert any(
        "model=my%20model%2Fv2" in url for url in seen
    )
