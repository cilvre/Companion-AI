from datetime import (
    datetime,
    timedelta,
    timezone,
)

import app.context_assembly as context_assembly
import app.conversation as conversation
import app.interaction as interaction

from app.runtime_conversation import (
    RuntimeConversationStore,
)


def test_persistent_conversation_uses_only_eligible_durable_history(
    monkeypatch,
    tmp_path,
):
    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    eligible = store.save_completed_exchange(
        "Earlier durable question",
        "Earlier durable reply",
        kind="conversation",
    )

    store.save_completed_exchange(
        "Unanswered durable question",
        None,
        kind="no_response",
    )

    store.save_completed_exchange(
        "Legacy command",
        "Legacy command response.",
        kind="conversation_command",
    )

    active = store.begin_exchange(
        "Current question",
        kind="turn",
    )

    legacy_history = [
        {
            "role": "user",
            "content": "Legacy question",
        },
        {
            "role": "assistant",
            "content": "Legacy reply",
        },
    ]

    monkeypatch.setattr(
        conversation,
        "conversation_history",
        legacy_history,
    )

    monkeypatch.setattr(
        context_assembly,
        "build_system_prompt",
        lambda current_user_text=None: "SYSTEM",
    )

    observed = {}

    def fake_api_host(
        url,
    ):
        observed[
            "api_url"
        ] = url

        return "127.0.0.1:1234"

    monkeypatch.setattr(
        conversation,
        "lmstudio_api_host_from_url",
        fake_api_host,
    )

    class FakeAdapter:
        def __init__(
            self,
            *,
            api_host,
            model_key,
        ):
            observed[
                "adapter_api_host"
            ] = api_host

            observed[
                "adapter_model_key"
            ] = model_key

        def __enter__(
            self,
        ):
            return self

        def __exit__(
            self,
            _exc_type,
            _exc_value,
            _traceback,
        ):
            return None

        def get_context_length(
            self,
        ):
            return 2000

        def count_context_tokens(
            self,
            messages,
        ):
            return sum(
                len(
                    message.content
                )
                for message in messages
            )

    monkeypatch.setattr(
        conversation,
        "LMStudioContextAdapter",
        FakeAdapter,
    )

    captured = []

    def fake_generate_response(
        messages,
    ):
        captured.append(
            tuple(
                dict(message)
                for message in messages
            )
        )

        return (
            "Fresh durable reply",
            None,
        )

    monkeypatch.setattr(
        conversation,
        "generate_response",
        fake_generate_response,
    )

    answer = conversation.ask_companion(
        "Current question",
        runtime_store=store,
    )

    assert answer == "Fresh durable reply"

    assert captured == [
        (
            {
                "role": "system",
                "content": "SYSTEM",
            },
            {
                "role": "user",
                "content": (
                    "Earlier durable question"
                ),
            },
            {
                "role": "assistant",
                "content": (
                    "Earlier durable reply"
                ),
            },
            {
                "role": "user",
                "content": "Current question",
            },
        )
    ]

    assert (
        conversation.conversation_history
        == legacy_history
    )

    assert observed[
        "api_url"
    ] == conversation.LM_STUDIO_URL

    assert observed[
        "adapter_api_host"
    ] == "127.0.0.1:1234"

    assert observed[
        "adapter_model_key"
    ] == conversation.LM_MODEL

    current_occurrences = sum(
        message[
            "content"
        ] == "Current question"
        for message in captured[0]
    )

    assert current_occurrences == 1

    assert store.load_exchange(
        active.exchange_id
    ).state == "in_progress"

    assert store.load_exchange(
        eligible.exchange_id
    ).state == "complete"


def test_interaction_forwards_runtime_store_only_when_supplied(
    monkeypatch,
):
    runtime_store = object()

    monkeypatch.setattr(
        interaction,
        "process_memory_command",
        lambda _text: False,
    )

    monkeypatch.setattr(
        interaction,
        "analyze_user_memories",
        lambda _text: (),
    )

    monkeypatch.setattr(
        interaction,
        "extract_memories",
        lambda _text, _answer: None,
    )

    observed = {}

    def fake_ask(
        text,
        *,
        runtime_store=None,
    ):
        observed[
            "text"
        ] = text

        observed[
            "runtime_store"
        ] = runtime_store

        return "Reply"

    monkeypatch.setattr(
        interaction,
        "ask_companion",
        fake_ask,
    )

    turn = interaction.process_companion_turn(
        "Hello",
        runtime_store=runtime_store,
    )

    assert turn.kind == "conversation"
    assert turn.response_text == "Reply"

    assert observed == {
        "text": "Hello",
        "runtime_store": runtime_store,
    }


def test_persistent_clarification_forwards_guidance_and_store(
    monkeypatch,
):
    from app.user_memory_analysis import (
        UserMemoryCandidate,
    )

    runtime_store = object()

    candidate = UserMemoryCandidate(
        action="clarify",
        category="preference",
        key="favorite_color",
        value="green",
        evidence="I like green",
        clarification_goal=(
            "determine whether green is "
            "the user's favorite color"
        ),
    )

    monkeypatch.setattr(
        interaction,
        "process_memory_command",
        lambda _text: False,
    )

    monkeypatch.setattr(
        interaction,
        "analyze_user_memories",
        lambda _text: (candidate,),
    )

    monkeypatch.setattr(
        interaction,
        "validate_user_memory_candidate",
        lambda _candidate, _text: True,
    )

    monkeypatch.setattr(
        interaction,
        "extract_memories",
        lambda _text, _answer: None,
    )

    observed = {}

    def fake_ask(
        text,
        *,
        turn_guidance=None,
        runtime_store=None,
    ):
        observed[
            "text"
        ] = text

        observed[
            "turn_guidance"
        ] = turn_guidance

        observed[
            "runtime_store"
        ] = runtime_store

        return (
            "Is green your favorite color?"
        )

    monkeypatch.setattr(
        interaction,
        "ask_companion",
        fake_ask,
    )

    turn = interaction.process_companion_turn(
        "I like green.",
        runtime_store=runtime_store,
    )

    assert turn.kind == "conversation"

    assert observed[
        "runtime_store"
    ] is runtime_store

    assert (
        "favorite color"
        in observed[
            "turn_guidance"
        ]
    )



def test_live_durable_context_serializes_restored_temporal_cue(
    monkeypatch,
    tmp_path,
):
    base = datetime(
        2026,
        10,
        1,
        12,
        0,
        tzinfo=timezone.utc,
    )

    current = (
        base
        + timedelta(
            hours=4,
        )
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    store.save_completed_exchange(
        "Earlier question",
        "Earlier reply",
        completed_at=base,
    )

    monkeypatch.setattr(
        context_assembly,
        "build_system_prompt",
        lambda current_user_text=None: "SYSTEM",
    )

    monkeypatch.setattr(
        conversation,
        "lmstudio_api_host_from_url",
        lambda _url: "127.0.0.1:1234",
    )

    class FakeAdapter:
        def __init__(
            self,
            *,
            api_host,
            model_key,
        ):
            assert api_host == "127.0.0.1:1234"
            assert model_key == conversation.LM_MODEL

        def __enter__(
            self,
        ):
            return self

        def __exit__(
            self,
            _exc_type,
            _exc_value,
            _traceback,
        ):
            return None

        def get_context_length(
            self,
        ):
            return 4000

        def count_context_tokens(
            self,
            messages,
        ):
            return sum(
                len(
                    message.content
                )
                for message in messages
            )

    monkeypatch.setattr(
        conversation,
        "LMStudioContextAdapter",
        FakeAdapter,
    )

    captured = []

    monkeypatch.setattr(
        conversation,
        "generate_response",
        lambda messages: (
            captured.append(
                tuple(
                    dict(message)
                    for message in messages
                )
            )
            or (
                "Welcome back.",
                None,
            )
        ),
    )

    answer = conversation.ask_companion(
        "I'm back.",
        runtime_store=store,
        include_temporal_context=True,
        current_at=current,
    )

    assert answer == "Welcome back."

    assert len(
        captured
    ) == 1

    provider_messages = captured[0]

    assert (
        provider_messages[0][
            "role"
        ]
        == "system"
    )

    system_content = (
        provider_messages[0][
            "content"
        ]
    )

    assert system_content.startswith(
        "SYSTEM\n\nTemporal context:"
    )

    assert (
        "about 4 hours ago"
        in system_content
    )

    assert (
        "do not mention the gap unless it is "
        "naturally relevant"
        in system_content
    )

    assert [
        message[
            "role"
        ]
        for message in provider_messages
    ] == [
        "system",
        "user",
        "assistant",
        "user",
    ]
