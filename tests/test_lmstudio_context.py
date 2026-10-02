from types import SimpleNamespace

import pytest

import app.lmstudio_context as lmstudio_context

from app.context_builder import (
    ContextMessage,
)
from app.lmstudio_context import (
    LMStudioContextAdapter,
    LMStudioContextError,
    lmstudio_api_host_from_url,
    serialize_lmstudio_context,
)


def message(
    role,
    content,
    *,
    source="test",
):
    return ContextMessage(
        role=role,
        content=content,
        source=source,
    )


class FakeModel:
    def __init__(
        self,
        identifier,
        *,
        model_key=None,
        context_length=8192,
        tokens=None,
    ):
        self.identifier = identifier
        self._model_key = (
            model_key
            if model_key is not None
            else identifier
        )
        self._context_length = (
            context_length
        )
        self._tokens = (
            list(tokens)
            if tokens is not None
            else [
                1,
                2,
                3,
            ]
        )
        self.applied_chats = []
        self.tokenized_inputs = []

    def get_info(self):
        return SimpleNamespace(
            model_key=self._model_key
        )

    def get_context_length(self):
        return self._context_length

    def apply_prompt_template(
        self,
        chat,
    ):
        self.applied_chats.append(
            chat
        )

        return "FORMATTED"

    def tokenize(
        self,
        text,
    ):
        self.tokenized_inputs.append(
            text
        )

        return list(
            self._tokens
        )


class FakeLlmSession:
    def __init__(
        self,
        loaded,
    ):
        self._loaded = tuple(
            loaded
        )
        self.list_loaded_calls = 0

    def list_loaded(self):
        self.list_loaded_calls += 1

        return self._loaded

    def model(
        self,
        *_args,
        **_kwargs,
    ):
        pytest.fail(
            "adapter must never call "
            "the get-or-load model surface"
        )

    def load_new_instance(
        self,
        *_args,
        **_kwargs,
    ):
        pytest.fail(
            "adapter must never load "
            "a model instance"
        )


class FakeClient:
    def __init__(
        self,
        loaded,
    ):
        self.llm = FakeLlmSession(
            loaded
        )
        self.closed = False

    def close(self):
        self.closed = True


def client_factory_for(
    loaded,
    calls,
):
    client = FakeClient(
        loaded
    )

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
    )


def test_serialization_collapses_leading_system_messages():
    result = serialize_lmstudio_context(
        (
            message(
                "system",
                "BASE",
                source="system_prompt",
            ),
            message(
                "system",
                "TIME",
                source="elapsed_time",
            ),
            message(
                "user",
                "Hello",
                source="current_user",
            ),
        )
    )

    assert result == (
        {
            "role": "system",
            "content": "BASE\n\nTIME",
        },
        {
            "role": "user",
            "content": "Hello",
        },
    )


def test_serialization_preserves_conversation_order():
    result = serialize_lmstudio_context(
        (
            message(
                "system",
                "SYSTEM",
            ),
            message(
                "user",
                "Earlier",
            ),
            message(
                "assistant",
                "Reply",
            ),
            message(
                "user",
                "Current",
            ),
        )
    )

    assert result == (
        {
            "role": "system",
            "content": "SYSTEM",
        },
        {
            "role": "user",
            "content": "Earlier",
        },
        {
            "role": "assistant",
            "content": "Reply",
        },
        {
            "role": "user",
            "content": "Current",
        },
    )


def test_serialization_rejects_late_system_message():
    with pytest.raises(
        LMStudioContextError,
        match="system messages must precede",
    ):
        serialize_lmstudio_context(
            (
                message(
                    "user",
                    "Hello",
                ),
                message(
                    "system",
                    "Too late",
                ),
            )
        )


def test_serialization_requires_context_messages():
    with pytest.raises(
        TypeError,
        match="ContextMessage",
    ):
        serialize_lmstudio_context(
            (
                {
                    "role": "user",
                    "content": "Hello",
                },
            )
        )


def test_adapter_binds_exact_loaded_identifier_without_loading():
    model = FakeModel(
        "configured-model"
    )
    calls = []

    factory, client = (
        client_factory_for(
            (
                model,
            ),
            calls,
        )
    )

    adapter = LMStudioContextAdapter(
        api_host="127.0.0.1:1234",
        model_key="configured-model",
        client_factory=factory,
    )

    assert calls == [
        "127.0.0.1:1234",
    ]

    assert (
        client.llm.list_loaded_calls
        == 1
    )

    assert (
        adapter.loaded_identifier
        == "configured-model"
    )

    adapter.close()

    assert client.closed is True


def test_adapter_can_match_loaded_model_key():
    model = FakeModel(
        "loaded-instance-name",
        model_key="configured-model",
    )
    calls = []

    factory, _client = (
        client_factory_for(
            (
                model,
            ),
            calls,
        )
    )

    with LMStudioContextAdapter(
        api_host="127.0.0.1:1234",
        model_key="configured-model",
        client_factory=factory,
    ) as adapter:
        assert (
            adapter.loaded_identifier
            == "loaded-instance-name"
        )


def test_adapter_fails_closed_when_configured_model_is_not_loaded():
    other = FakeModel(
        "other-model"
    )
    calls = []

    factory, client = (
        client_factory_for(
            (
                other,
            ),
            calls,
        )
    )

    with pytest.raises(
        LMStudioContextError,
        match="already-loaded configured LLM",
    ):
        LMStudioContextAdapter(
            api_host="127.0.0.1:1234",
            model_key="configured-model",
            client_factory=factory,
        )

    assert client.closed is True


def test_adapter_fails_closed_for_ambiguous_loaded_model_key():
    first = FakeModel(
        "instance-one",
        model_key="configured-model",
    )
    second = FakeModel(
        "instance-two",
        model_key="configured-model",
    )
    calls = []

    factory, client = (
        client_factory_for(
            (
                first,
                second,
            ),
            calls,
        )
    )

    with pytest.raises(
        LMStudioContextError,
        match="found 2",
    ):
        LMStudioContextAdapter(
            api_host="127.0.0.1:1234",
            model_key="configured-model",
            client_factory=factory,
        )

    assert client.closed is True


def test_adapter_reports_loaded_context_length():
    model = FakeModel(
        "configured-model",
        context_length=16384,
    )
    calls = []

    factory, _client = (
        client_factory_for(
            (
                model,
            ),
            calls,
        )
    )

    with LMStudioContextAdapter(
        api_host="127.0.0.1:1234",
        model_key="configured-model",
        client_factory=factory,
    ) as adapter:
        assert (
            adapter.get_context_length()
            == 16384
        )


def test_adapter_counts_serialized_complete_context(
    monkeypatch,
):
    model = FakeModel(
        "configured-model",
        tokens=[
            10,
            11,
            12,
            13,
        ],
    )
    calls = []

    factory, _client = (
        client_factory_for(
            (
                model,
            ),
            calls,
        )
    )

    histories = []

    class FakeChat:
        @staticmethod
        def from_history(
            history,
        ):
            histories.append(
                history
            )

            return (
                "CHAT",
                history,
            )

    monkeypatch.setattr(
        lmstudio_context.lms,
        "Chat",
        FakeChat,
    )

    with LMStudioContextAdapter(
        api_host="127.0.0.1:1234",
        model_key="configured-model",
        client_factory=factory,
    ) as adapter:
        count = (
            adapter.count_context_tokens(
                (
                    message(
                        "system",
                        "BASE",
                        source="system_prompt",
                    ),
                    message(
                        "system",
                        "TIME",
                        source="elapsed_time",
                    ),
                    message(
                        "user",
                        "Hello",
                        source="current_user",
                    ),
                )
            )
        )

    assert count == 4

    assert histories == [
        {
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "BASE\n\nTIME"
                    ),
                },
                {
                    "role": "user",
                    "content": "Hello",
                },
            ],
        },
    ]

    assert len(
        model.applied_chats
    ) == 1

    assert model.tokenized_inputs == [
        "FORMATTED",
    ]


def test_adapter_close_is_idempotent():
    model = FakeModel(
        "configured-model"
    )
    calls = []

    factory, client = (
        client_factory_for(
            (
                model,
            ),
            calls,
        )
    )

    adapter = LMStudioContextAdapter(
        api_host="127.0.0.1:1234",
        model_key="configured-model",
        client_factory=factory,
    )

    adapter.close()
    adapter.close()

    assert client.closed is True


def test_api_host_is_derived_from_chat_completions_url():
    assert lmstudio_api_host_from_url(
        "http://127.0.0.1:1234/v1/chat/completions"
    ) == "127.0.0.1:1234"


def test_api_host_defaults_to_http_port():
    assert lmstudio_api_host_from_url(
        "http://lmstudio.example/v1/chat/completions"
    ) == "lmstudio.example:80"


def test_api_host_rejects_non_http_transport():
    with pytest.raises(
        ValueError,
        match="must use http",
    ):
        lmstudio_api_host_from_url(
            "https://lmstudio.example/v1/chat/completions"
        )
