from app.model_catalog import (
    ModelCatalogUnavailable,
)
from app.vllm_model_catalog import (
    VllmModelCatalog,
    _base_url,
    _display_name_for_model_id,
)


# Response shape captured live from vLLM 0.35.0 on the 3090box
# (served /data/models/Qwen3-4B-Instruct-2507) on 2026-12-09.

SERVED_PATH = "/data/models/Qwen3-4B-Instruct-2507"


def models_payload(*, model_id=SERVED_PATH):
    return {
        "object": "list",
        "data": [
            {
                "id": model_id,
                "object": "model",
                "created": 1796855203,
                "owned_by": "vllm",
                "root": model_id,
                "parent": None,
                "max_model_len": 8192,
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


def make_catalog(responses, endpoint="http://127.0.0.1:10003"):
    http = FakeHttp(responses)
    return VllmModelCatalog(endpoint, http_get=http), http


def test_happy_path_single_served_model():
    catalog, http = make_catalog(
        [("/v1/models", models_payload())]
    )

    models = catalog.list_models()

    assert len(models) == 1
    model = models[0]
    assert model.provider_id == "vllm"
    assert model.model_key == SERVED_PATH
    assert model.display_name == "Qwen3-4B-Instruct-2507"
    assert model.loaded is True
    assert model.loaded_instance_count == 1
    assert http.urls == ["http://127.0.0.1:10003/v1/models"]


def test_multi_model_endpoint_reports_all():
    payload = models_payload()
    payload["data"].append(
        {
            "id": "/data/models/other",
            "object": "model",
            "created": 1,
            "owned_by": "vllm",
        }
    )
    catalog, _ = make_catalog([("/v1/models", payload)])

    models = catalog.list_models()

    assert [m.model_key for m in models] == [SERVED_PATH, "/data/models/other"]


def test_endpoint_with_v1_suffix_not_doubled():
    catalog, http = make_catalog(
        [("/v1/models", models_payload())],
        endpoint="http://127.0.0.1:10003/v1",
    )

    catalog.list_models()

    # /v1 endpoint must not double to /v1/v1/models.
    assert http.urls == ["http://127.0.0.1:10003/v1/models"]


def test_connection_error_maps_to_unavailable():
    catalog, _ = make_catalog(
        [("/v1/models", ConnectionError("down"))]
    )

    try:
        catalog.list_models()
        raise AssertionError("expected ModelCatalogUnavailable")
    except ModelCatalogUnavailable:
        pass


def test_invalid_data_shape_unavailable():
    catalog, _ = make_catalog([("/v1/models", {"nope": 1})])

    try:
        catalog.list_models()
        raise AssertionError("expected ModelCatalogUnavailable")
    except ModelCatalogUnavailable:
        pass


def test_blank_endpoint_rejected():
    try:
        VllmModelCatalog("   ")
        raise AssertionError("expected ValueError")
    except ValueError:
        pass


def test_base_url_forms():
    assert _base_url("http://h:1/v1/chat/completions") == "http://h:1"
    assert _base_url("http://h:1/v1") == "http://h:1"
    assert _base_url("http://h:1") == "http://h:1"
    assert _base_url("http://h:1/") == "http://h:1"


def test_display_name_fallback():
    assert _display_name_for_model_id("a/b/model") == "model"
    assert _display_name_for_model_id("model") == "model"
