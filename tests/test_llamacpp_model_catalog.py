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
