from datetime import (
    datetime,
    timedelta,
    timezone,
)

import pytest

import app.context_assembly as assembly_module

from app.context_builder import (
    ContextBudgetError,
)
from app.context_assembly import (
    build_conversation_context,
)
from app.runtime_conversation import (
    RuntimeConversationStore,
)


BASE = datetime(
    2026,
    10,
    1,
    12,
    0,
    tzinfo=timezone.utc,
)


def count_characters(
    message,
):
    return len(
        message.content
    )


def make_store(
    tmp_path,
):
    return RuntimeConversationStore(
        tmp_path / "runtime.db"
    )


def stub_prompt(
    monkeypatch,
    *,
    text="SYSTEM",
):
    calls = []

    def fake_build_system_prompt(
        one_sentence_mode=False,
    ):
        calls.append(
            one_sentence_mode
        )

        return text

    monkeypatch.setattr(
        assembly_module,
        "build_system_prompt",
        fake_build_system_prompt,
    )

    return calls


def test_assembly_combines_prompt_durable_history_and_current_turn(
    tmp_path,
    monkeypatch,
):
    calls = stub_prompt(
        monkeypatch
    )

    store = make_store(
        tmp_path
    )

    first = store.save_completed_exchange(
        "First user",
        "First reply",
    )

    second = store.save_completed_exchange(
        "Second user",
        "Second reply",
    )

    result = build_conversation_context(
        store=store,
        current_user_text="Current user",
        context_window_tokens=1000,
        reserved_response_tokens=100,
        safety_tokens=50,
        count_message_tokens=count_characters,
    )

    assert calls == [
        False,
    ]

    assert [
        (
            message.role,
            message.content,
            message.source,
            message.exchange_id,
            message.message_id,
        )
        for message in result.messages
    ] == [
        (
            "system",
            "SYSTEM",
            "system_prompt",
            None,
            None,
        ),
        (
            "user",
            "First user",
            "recent_conversation",
            first.exchange_id,
            first.messages[0].message_id,
        ),
        (
            "assistant",
            "First reply",
            "recent_conversation",
            first.exchange_id,
            first.messages[1].message_id,
        ),
        (
            "user",
            "Second user",
            "recent_conversation",
            second.exchange_id,
            second.messages[0].message_id,
        ),
        (
            "assistant",
            "Second reply",
            "recent_conversation",
            second.exchange_id,
            second.messages[1].message_id,
        ),
        (
            "user",
            "Current user",
            "current_user",
            None,
            None,
        ),
    ]


def test_one_sentence_mode_is_forwarded_to_prompt_builder(
    tmp_path,
    monkeypatch,
):
    calls = stub_prompt(
        monkeypatch
    )

    store = make_store(
        tmp_path
    )

    build_conversation_context(
        store=store,
        current_user_text="Hello",
        one_sentence_mode=True,
        context_window_tokens=100,
        reserved_response_tokens=10,
        safety_tokens=10,
        count_message_tokens=count_characters,
    )

    assert calls == [
        True,
    ]


def test_turn_guidance_is_part_of_required_system_prompt(
    tmp_path,
    monkeypatch,
):
    stub_prompt(
        monkeypatch,
        text="BASE SYSTEM",
    )

    store = make_store(
        tmp_path
    )

    result = build_conversation_context(
        store=store,
        current_user_text="User",
        turn_guidance=(
            "Ask exactly one clarification question."
        ),
        context_window_tokens=200,
        reserved_response_tokens=20,
        safety_tokens=10,
        count_message_tokens=count_characters,
    )

    assert result.messages[0].role == (
        "system"
    )

    assert result.messages[0].source == (
        "system_prompt"
    )

    assert result.messages[0].content == (
        "BASE SYSTEM\n\n"
        "TURN-SPECIFIC GUIDANCE:\n"
        "Ask exactly one clarification question."
    )


def test_required_turn_guidance_cannot_be_budget_dropped(
    tmp_path,
    monkeypatch,
):
    stub_prompt(
        monkeypatch,
        text="SYS",
    )

    store = make_store(
        tmp_path
    )

    # Without the guidance, required context would cost 6 characters.
    # Including it makes the required system message exceed the budget.
    with pytest.raises(
        ContextBudgetError,
        match="Mandatory system prompt",
    ):
        build_conversation_context(
            store=store,
            current_user_text="NOW",
            turn_guidance="REQUIRED",
            context_window_tokens=12,
            reserved_response_tokens=0,
            safety_tokens=0,
            count_message_tokens=(
                count_characters
            ),
        )


def test_blank_turn_guidance_is_rejected(
    tmp_path,
    monkeypatch,
):
    stub_prompt(
        monkeypatch
    )

    store = make_store(
        tmp_path
    )

    with pytest.raises(
        ValueError,
        match="turn_guidance must not be blank",
    ):
        build_conversation_context(
            store=store,
            current_user_text="Hello",
            turn_guidance="   ",
            context_window_tokens=100,
            reserved_response_tokens=0,
            safety_tokens=0,
            count_message_tokens=(
                count_characters
            ),
        )


def test_non_string_turn_guidance_is_rejected(
    tmp_path,
    monkeypatch,
):
    stub_prompt(
        monkeypatch
    )

    store = make_store(
        tmp_path
    )

    with pytest.raises(
        TypeError,
        match=(
            "turn_guidance must be a string or None"
        ),
    ):
        build_conversation_context(
            store=store,
            current_user_text="Hello",
            turn_guidance=123,
            context_window_tokens=100,
            reserved_response_tokens=0,
            safety_tokens=0,
            count_message_tokens=(
                count_characters
            ),
        )


def test_temporal_context_is_added_when_caller_marks_turn_eligible(
    tmp_path,
    monkeypatch,
):
    stub_prompt(
        monkeypatch
    )

    store = make_store(
        tmp_path
    )

    store.save_completed_exchange(
        "Earlier",
        "Reply",
        completed_at=BASE,
    )

    result = build_conversation_context(
        store=store,
        current_user_text="I'm back.",
        include_temporal_context=True,
        current_at=(
            BASE
            + timedelta(
                hours=4,
            )
        ),
        context_window_tokens=1000,
        reserved_response_tokens=100,
        safety_tokens=50,
        count_message_tokens=count_characters,
    )

    elapsed = [
        message
        for message in result.messages
        if message.source
        == "elapsed_time"
    ]

    assert len(elapsed) == 1

    assert (
        "about 4 hours ago"
        in elapsed[0].content
    )

    assert (
        result.included_system_sources
        == (
            "elapsed_time",
        )
    )


def test_temporal_context_respects_suppression_policy(
    tmp_path,
    monkeypatch,
):
    stub_prompt(
        monkeypatch
    )

    store = make_store(
        tmp_path
    )

    store.save_completed_exchange(
        "Earlier",
        "Reply",
        completed_at=BASE,
    )

    result = build_conversation_context(
        store=store,
        current_user_text="Quick follow-up.",
        include_temporal_context=True,
        current_at=(
            BASE
            + timedelta(
                minutes=5,
            )
        ),
        context_window_tokens=1000,
        reserved_response_tokens=100,
        safety_tokens=50,
        count_message_tokens=count_characters,
    )

    assert all(
        message.source
        != "elapsed_time"
        for message in result.messages
    )

    assert (
        result.included_system_sources
        == ()
    )


def test_temporal_context_requires_explicit_current_time(
    tmp_path,
    monkeypatch,
):
    stub_prompt(
        monkeypatch
    )

    store = make_store(
        tmp_path
    )

    with pytest.raises(
        ValueError,
        match="current_at is required",
    ):
        build_conversation_context(
            store=store,
            current_user_text="Hello",
            include_temporal_context=True,
            context_window_tokens=100,
            reserved_response_tokens=0,
            safety_tokens=0,
            count_message_tokens=(
                count_characters
            ),
        )


def test_temporal_lookup_is_not_used_when_turn_is_not_eligible(
    tmp_path,
    monkeypatch,
):
    stub_prompt(
        monkeypatch
    )

    store = make_store(
        tmp_path
    )

    def unexpected(
        _self,
    ):
        pytest.fail(
            "temporal contact must not be read "
            "when the caller did not enable it"
        )

    monkeypatch.setattr(
        RuntimeConversationStore,
        "latest_completed_conversation_at",
        unexpected,
    )

    result = build_conversation_context(
        store=store,
        current_user_text="Hello",
        include_temporal_context=False,
        context_window_tokens=100,
        reserved_response_tokens=0,
        safety_tokens=0,
        count_message_tokens=count_characters,
    )

    assert [
        message.source
        for message in result.messages
    ] == [
        "system_prompt",
        "current_user",
    ]


def test_history_budgeting_remains_owned_by_context_builder(
    tmp_path,
    monkeypatch,
):
    stub_prompt(
        monkeypatch,
        text="S",
    )

    store = make_store(
        tmp_path
    )

    first = store.save_completed_exchange(
        "11",
        "aa",
    )

    second = store.save_completed_exchange(
        "22",
        "bb",
    )

    third = store.save_completed_exchange(
        "33",
        "cc",
    )

    # Required system/current cost 2. Each history exchange costs 4.
    # Ten input tokens fit the newest two exchanges exactly.
    result = build_conversation_context(
        store=store,
        current_user_text="N",
        context_window_tokens=10,
        reserved_response_tokens=0,
        safety_tokens=0,
        count_message_tokens=count_characters,
    )

    assert (
        result.included_history_exchange_ids
        == (
            second.exchange_id,
            third.exchange_id,
        )
    )

    assert (
        result.omitted_history_exchange_ids
        == (
            first.exchange_id,
        )
    )


def test_assembly_is_deterministic_for_identical_explicit_inputs(
    tmp_path,
    monkeypatch,
):
    stub_prompt(
        monkeypatch
    )

    store = make_store(
        tmp_path
    )

    store.save_completed_exchange(
        "Earlier",
        "Reply",
        completed_at=BASE,
    )

    kwargs = {
        "store": store,
        "current_user_text": "Current",
        "include_temporal_context": True,
        "current_at": (
            BASE
            + timedelta(
                hours=2,
            )
        ),
        "context_window_tokens": 1000,
        "reserved_response_tokens": 100,
        "safety_tokens": 50,
        "count_message_tokens": (
            count_characters
        ),
    }

    first = build_conversation_context(
        **kwargs
    )

    second = build_conversation_context(
        **kwargs
    )

    assert second == first
