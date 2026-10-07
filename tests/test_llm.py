from types import SimpleNamespace

import pytest
import requests

import app.llm as llm
from app.model_catalog import (
    ModelCatalogUnavailable,
)


class FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": "Hello.",
                    },
                },
            ],
            "usage": {},
        }


def model(
    *,
    model_key="chat-model",
    loaded_instance_count=1,
):
    return SimpleNamespace(
        provider_id="lmstudio",
        model_key=model_key,
        loaded=(
            loaded_instance_count > 0
        ),
        loaded_instance_count=(
            loaded_instance_count
        ),
    )


def catalog_factory(models):
    class Catalog:
        def list_models(self):
            return tuple(models)

    return lambda _endpoint: Catalog()


def test_generate_response_requires_already_loaded_chat_model(
    monkeypatch,
):
    monkeypatch.setattr(
        llm,
        "LM_STUDIO_URL",
        "http://models.test:1234/v1/chat/completions",
    )
    monkeypatch.setattr(
        llm,
        "LM_MODEL",
        "chat-model",
    )
    monkeypatch.setattr(
        llm,
        "LMStudioModelCatalog",
        catalog_factory(
            [
                model(
                    loaded_instance_count=1,
                ),
            ]
        ),
    )

    captured = []

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured.append(
            {
                "url": url,
                "json": json,
                "timeout": timeout,
            }
        )
        return FakeResponse()

    monkeypatch.setattr(
        llm.requests,
        "post",
        fake_post,
    )

    answer, reasoning = (
        llm.generate_response(
            [
                {
                    "role": "user",
                    "content": "Hi",
                },
            ]
        )
    )

    assert answer == "Hello."
    assert reasoning is None
    assert len(captured) == 1
    assert captured[0]["json"]["model"] == "chat-model"


def test_generate_response_refuses_unloaded_chat_model(
    monkeypatch,
):
    monkeypatch.setattr(
        llm,
        "LM_MODEL",
        "chat-model",
    )
    monkeypatch.setattr(
        llm,
        "LMStudioModelCatalog",
        catalog_factory(
            [
                model(
                    loaded_instance_count=0,
                ),
            ]
        ),
    )

    post_calls = []

    monkeypatch.setattr(
        llm.requests,
        "post",
        lambda *args, **kwargs: (
            post_calls.append(
                (args, kwargs)
            )
        ),
    )

    with pytest.raises(
        requests.ConnectionError,
        match=(
            "Selected Chat Model is not loaded. "
            "Automatic loading is disabled."
        ),
    ):
        llm.generate_response([])

    assert post_calls == []


def test_generate_response_refuses_multiple_loaded_instances(
    monkeypatch,
):
    monkeypatch.setattr(
        llm,
        "LM_MODEL",
        "chat-model",
    )
    monkeypatch.setattr(
        llm,
        "LMStudioModelCatalog",
        catalog_factory(
            [
                model(
                    loaded_instance_count=2,
                ),
            ]
        ),
    )

    post_calls = []

    monkeypatch.setattr(
        llm.requests,
        "post",
        lambda *args, **kwargs: (
            post_calls.append(
                (args, kwargs)
            )
        ),
    )

    with pytest.raises(
        requests.ConnectionError,
        match="multiple loaded instances",
    ):
        llm.generate_response([])

    assert post_calls == []


def test_generate_response_reports_catalog_failure_without_posting(
    monkeypatch,
):
    class UnavailableCatalog:
        def __init__(self, _endpoint):
            pass

        def list_models(self):
            raise ModelCatalogUnavailable(
                "provider unavailable"
            )

    monkeypatch.setattr(
        llm,
        "LMStudioModelCatalog",
        UnavailableCatalog,
    )

    post_calls = []

    monkeypatch.setattr(
        llm.requests,
        "post",
        lambda *args, **kwargs: (
            post_calls.append(
                (args, kwargs)
            )
        ),
    )

    with pytest.raises(
        requests.ConnectionError,
        match=(
            "Chat Model availability "
            "could not be checked."
        ),
    ):
        llm.generate_response([])

    assert post_calls == []
