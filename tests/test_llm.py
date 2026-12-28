from types import SimpleNamespace

import pytest
import requests

import app.llm as llm
from app.config import (
    _env_float,
    _env_int,
    _env_json_object,
)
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
    loadable=False,
):
    return SimpleNamespace(
        provider_id="lmstudio",
        model_key=model_key,
        loaded=(
            loaded_instance_count > 0
        ),
        loadable=loadable,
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


def test_generate_response_sends_explicit_sampling_defaults(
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
                    loaded_instance_count=1,
                ),
            ]
        ),
    )
    monkeypatch.setattr(llm, "LLM_TEMPERATURE", 0.7)
    monkeypatch.setattr(llm, "LLM_TOP_P", 1.0)
    monkeypatch.setattr(llm, "LLM_TOP_K", 40)
    monkeypatch.setattr(llm, "LLM_MIN_P", 0.05)
    monkeypatch.setattr(llm, "LLM_REPEAT_PENALTY", 1.0)
    monkeypatch.setattr(llm, "LLM_SEED", None)
    monkeypatch.setattr(llm, "LLM_EXTRA_SAMPLING", {})

    captured = []

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured.append(json)
        return FakeResponse()

    monkeypatch.setattr(
        llm.requests,
        "post",
        fake_post,
    )

    llm.generate_response([])

    payload = captured[0]
    assert payload["temperature"] == 0.7
    assert payload["top_p"] == 1.0
    assert payload["top_k"] == 40
    assert payload["min_p"] == 0.05
    assert payload["repeat_penalty"] == 1.0
    # Unset seed means provider default: the key must be absent.
    assert "seed" not in payload


def test_generate_response_includes_seed_and_extras(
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
                    loaded_instance_count=1,
                ),
            ]
        ),
    )
    monkeypatch.setattr(llm, "LLM_SEED", 1234)
    monkeypatch.setattr(
        llm,
        "LLM_EXTRA_SAMPLING",
        {"dry_multiplier": 0, "top_k": 20},
    )

    captured = []

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured.append(json)
        return FakeResponse()

    monkeypatch.setattr(
        llm.requests,
        "post",
        fake_post,
    )

    llm.generate_response([])

    payload = captured[0]
    assert payload["seed"] == 1234
    assert payload["dry_multiplier"] == 0
    # Extras merge last and can override explicit values.
    assert payload["top_k"] == 20


def test_env_float_accepts_values_and_rejects_garbage(
    monkeypatch,
):
    monkeypatch.setenv("TEST_FLOAT", "0.25")
    assert _env_float("TEST_FLOAT", 0.7) == 0.25

    monkeypatch.setenv("TEST_FLOAT", "")
    assert _env_float("TEST_FLOAT", 0.7) == 0.7

    monkeypatch.delenv("TEST_FLOAT", raising=False)
    assert _env_float("TEST_FLOAT", 0.7) == 0.7

    monkeypatch.setenv("TEST_FLOAT", "warm")
    with pytest.raises(ValueError):
        _env_float("TEST_FLOAT", 0.7)


def test_env_int_supports_none_default_and_rejects_garbage(
    monkeypatch,
):
    monkeypatch.delenv("TEST_INT", raising=False)
    assert _env_int("TEST_INT", None) is None

    monkeypatch.setenv("TEST_INT", "42")
    assert _env_int("TEST_INT", None) == 42

    monkeypatch.setenv("TEST_INT", "4.5")
    with pytest.raises(ValueError):
        _env_int("TEST_INT", None)


def test_env_json_object_requires_object(
    monkeypatch,
):
    monkeypatch.delenv("TEST_JSON", raising=False)
    assert _env_json_object("TEST_JSON") == {}

    monkeypatch.setenv("TEST_JSON", '{"dry_multiplier": 0}')
    assert _env_json_object("TEST_JSON") == {"dry_multiplier": 0}

    monkeypatch.setenv("TEST_JSON", "[1, 2]")
    with pytest.raises(ValueError):
        _env_json_object("TEST_JSON")

    monkeypatch.setenv("TEST_JSON", "not json")
    with pytest.raises(ValueError):
        _env_json_object("TEST_JSON")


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


def test_generate_response_allows_unloaded_but_loadable_chat_model(
    monkeypatch,
):
    """
    llama.cpp router mode: a registered-but-unloaded model passes the
    guard; the generation request itself triggers the router's lazy
    load, so no ConnectionError is raised.
    """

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
                    loaded_instance_count=0,
                    loadable=True,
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

    llm.generate_response(
        [
            {
                "role": "user",
                "content": "Hi",
            },
        ]
    )

    assert len(captured) == 1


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


def test_llamacpp_provider_uses_llamacpp_catalog_and_reasoning_effort(
    monkeypatch,
):
    monkeypatch.setattr(
        llm,
        "CHAT_PROVIDER_ID",
        "llamacpp",
    )
    monkeypatch.setattr(
        llm,
        "LM_STUDIO_URL",
        "http://chat.test:9931/v1/chat/completions",
    )
    monkeypatch.setattr(
        llm,
        "LM_MODEL",
        "qwen3.5-4b",
    )

    used = {}

    class Catalog:
        def __init__(self, endpoint_url):
            used["endpoint"] = endpoint_url

        def list_models(self):
            return (
                SimpleNamespace(
                    provider_id="llamacpp",
                    model_key="qwen3.5-4b",
                    loaded=True,
                    loaded_instance_count=1,
                ),
            )

    monkeypatch.setattr(
        llm,
        "LlamaCppModelCatalog",
        Catalog,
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
    assert used["endpoint"] == (
        "http://chat.test:9931/v1/chat/completions"
    )
    payload = captured[0]["json"]
    assert (
        payload["reasoning_effort"]
        == "none"
    )
    # llama.cpp templates gated on enable_thinking (e.g. gemma4)
    # need the kwarg spelling too; reasoning_effort alone leaks
    # reasoning-channel replies on some architectures.
    assert payload["chat_template_kwargs"] == {
        "enable_thinking": False
    }


def test_lmstudio_provider_sends_both_thinking_disable_fields(
    monkeypatch,
):
    monkeypatch.setattr(
        llm,
        "CHAT_PROVIDER_ID",
        "lmstudio",
    )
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
        captured.append(json)
        return FakeResponse()

    monkeypatch.setattr(
        llm.requests,
        "post",
        fake_post,
    )

    llm.generate_response(
        [
            {
                "role": "user",
                "content": "Hi",
            },
        ]
    )

    payload = captured[0]
    # LM Studio ignores chat_template_kwargs (verified live 2026-11-07)
    # but honors reasoning_effort; both spellings are sent so
    # vLLM-style providers remain covered.
    assert payload["chat_template_kwargs"] == {
        "enable_thinking": False
    }
    assert payload["reasoning_effort"] == "none"


def test_length_capped_reply_is_trimmed_to_last_sentence(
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
                    loaded_instance_count=1,
                ),
            ]
        ),
    )

    class LengthResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [
                    {
                        "finish_reason": "length",
                        "message": {
                            "content": (
                                "First complete sentence. "
                                "Second complete one. "
                                "And a third that gets cut off"
                            ),
                        },
                    },
                ],
                "usage": {},
            }

    monkeypatch.setattr(
        llm.requests,
        "post",
        lambda *args, **kwargs: LengthResponse(),
    )

    answer, reasoning = llm.generate_response([])

    assert answer == (
        "First complete sentence. Second complete one."
    )
    assert reasoning is None


def test_length_capped_single_fragment_is_kept(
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
                    loaded_instance_count=1,
                ),
            ]
        ),
    )

    class LengthResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [
                    {
                        "finish_reason": "length",
                        "message": {
                            "content": (
                                "one very long run of words "
                                "that never ends"
                            ),
                        },
                    },
                ],
                "usage": {},
            }

    monkeypatch.setattr(
        llm.requests,
        "post",
        lambda *args, **kwargs: LengthResponse(),
    )

    answer, _ = llm.generate_response([])

    # Trimming would return nothing; the raw text is kept instead.
    assert answer == (
        "one very long run of words that never ends"
    )


def test_stop_finish_reason_is_not_trimmed(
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
                    loaded_instance_count=1,
                ),
            ]
        ),
    )

    class TrailingFragmentResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": (
                                "Complete sentence. "
                                "Trailing fragment without end"
                            ),
                        },
                    },
                ],
                "usage": {},
            }

    monkeypatch.setattr(
        llm.requests,
        "post",
        lambda *args, **kwargs: (
            TrailingFragmentResponse()
        ),
    )

    answer, _ = llm.generate_response([])

    # Only length-capped replies get trimmed; a model that chose to
    # stop keeps its own text.
    assert answer == (
        "Complete sentence. "
        "Trailing fragment without end"
    )


def test_unknown_chat_provider_rejected(
    monkeypatch,
):
    monkeypatch.setattr(
        llm,
        "CHAT_PROVIDER_ID",
        "misty",
    )

    import pytest

    with pytest.raises(
        RuntimeError,
        match="COMPANION_CHAT_PROVIDER",
    ):
        llm.generate_response(
            [
                {
                    "role": "user",
                    "content": "Hi",
                },
            ]
        )

def test_generate_response_replaces_em_dashes_without_space_comma(
    monkeypatch,
):
    monkeypatch.setattr(llm, "LM_MODEL", "chat-model")
    monkeypatch.setattr(
        llm,
        "LMStudioModelCatalog",
        catalog_factory(
            [model(loaded_instance_count=1)]
        ),
    )

    class EmDashResponse(FakeResponse):
        def json(self):
            return {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": (
                                "I'd pick a soft couch\u2014the kind "
                                "that holds you\u2014 with no pressure."
                            ),
                        },
                    },
                ],
                "usage": {},
            }

    def fake_post(url, *, json, timeout):
        return EmDashResponse()

    monkeypatch.setattr(llm.requests, "post", fake_post)

    answer, error = llm.generate_response([])

    assert error is None
    assert "\u2014" not in answer
    # The old safeguard left "word , word"; spaces must hug the comma.
    assert " ," not in answer
    assert answer == (
        "I'd pick a soft couch, the kind that holds you, "
        "with no pressure."
    )


def test_generate_response_rescues_reply_from_reasoning_content(
    monkeypatch,
):
    monkeypatch.setattr(llm, "LM_MODEL", "chat-model")
    monkeypatch.setattr(
        llm,
        "LMStudioModelCatalog",
        catalog_factory(
            [model(loaded_instance_count=1)]
        ),
    )

    class ReasoningOnlyResponse(FakeResponse):
        def json(self):
            return {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": "",
                            "reasoning_content": (
                                "I would love that, honestly."
                            ),
                        },
                    },
                ],
                "usage": {},
            }

    def fake_post(url, *, json, timeout):
        return ReasoningOnlyResponse()

    monkeypatch.setattr(llm.requests, "post", fake_post)

    answer, error = llm.generate_response([])

    # An empty content channel must not drop the turn when the
    # template put the reply in reasoning_content.
    assert error is None
    assert answer == "I would love that, honestly."


def test_generate_response_retries_once_on_empty_turn(monkeypatch):
    monkeypatch.setattr(llm, "LM_MODEL", "chat-model")
    monkeypatch.setattr(
        llm,
        "LMStudioModelCatalog",
        catalog_factory(
            [model(loaded_instance_count=1)]
        ),
    )

    calls = []

    class EmptyThenFullResponse(FakeResponse):
        def json(self):
            calls.append(1)
            if len(calls) == 1:
                # Observed live on gpt-oss (Harmony channel): the
                # assistant turn closes with both content and
                # reasoning empty.
                return {
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": ""},
                        },
                    ],
                    "usage": {},
                }
            return {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": (
                                "[emotion:warm] There I am."
                            ),
                        },
                    },
                ],
                "usage": {},
            }

    def fake_post(url, *, json, timeout):
        return EmptyThenFullResponse()

    monkeypatch.setattr(llm.requests, "post", fake_post)

    answer, error = llm.generate_response([])

    # A fully empty generation is retried once before the turn is
    # recorded as no-response.
    assert error is None
    assert answer == "[emotion:warm] There I am."
    assert len(calls) == 2


def test_generate_response_gives_up_after_one_retry(monkeypatch):
    monkeypatch.setattr(llm, "LM_MODEL", "chat-model")
    monkeypatch.setattr(
        llm,
        "LMStudioModelCatalog",
        catalog_factory(
            [model(loaded_instance_count=1)]
        ),
    )

    calls = []

    class AlwaysEmptyResponse(FakeResponse):
        def json(self):
            calls.append(1)
            return {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": ""},
                    },
                ],
                "usage": {},
            }

    def fake_post(url, *, json, timeout):
        return AlwaysEmptyResponse()

    monkeypatch.setattr(llm.requests, "post", fake_post)

    answer, error = llm.generate_response([])

    # Exactly one retry: the caller still receives the None
    # no-response signal (with empty reasoning) when both attempts
    # come back empty.
    assert answer is None
    assert not error
    assert len(calls) == 2
