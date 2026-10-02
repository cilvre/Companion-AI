import pytest

from app.context_builder import (
    ContextBudgetError,
    ContextHistoryExchange,
    ContextHistoryMessage,
    ContextMessage,
    ContextSystemFragment,
    build_context,
)


def count_characters(
    messages,
):
    return sum(
        len(
            message.content
        )
        for message in messages
    )


def exchange(
    exchange_id,
    user_text,
    assistant_text,
):
    return ContextHistoryExchange(
        exchange_id=exchange_id,
        messages=(
            ContextHistoryMessage(
                role="user",
                content=user_text,
                message_id=(
                    f"{exchange_id}-user"
                ),
            ),
            ContextHistoryMessage(
                role="assistant",
                content=assistant_text,
                message_id=(
                    f"{exchange_id}-assistant"
                ),
            ),
        ),
    )


def test_required_system_and_current_turn_are_always_present():
    result = build_context(
        system_prompt="SYSTEM",
        current_user_text="CURRENT",
        context_window_tokens=100,
        reserved_response_tokens=20,
        safety_tokens=10,
        count_context_tokens=count_characters,
    )

    assert [
        (
            message.role,
            message.content,
            message.source,
        )
        for message in result.messages
    ] == [
        (
            "system",
            "SYSTEM",
            "system_prompt",
        ),
        (
            "user",
            "CURRENT",
            "current_user",
        ),
    ]

    assert result.input_token_budget == 70
    assert result.used_input_tokens == 13
    assert result.remaining_input_tokens == 57


def test_required_context_fails_instead_of_being_truncated():
    with pytest.raises(
        ContextBudgetError,
        match="Mandatory system prompt",
    ):
        build_context(
            system_prompt="123456",
            current_user_text="abcdef",
            context_window_tokens=11,
            reserved_response_tokens=0,
            safety_tokens=0,
            count_context_tokens=(
                count_characters
            ),
        )


def test_history_is_selected_newest_first_and_emitted_chronologically():
    history = (
        exchange(
            "old",
            "1111",
            "aaaa",
        ),
        exchange(
            "middle",
            "2222",
            "bbbb",
        ),
        exchange(
            "new",
            "3333",
            "cccc",
        ),
    )

    # Required context costs 6. Sixteen additional units fit exactly
    # two exchanges.
    result = build_context(
        system_prompt="SYS",
        current_user_text="NOW",
        history_exchanges=history,
        context_window_tokens=22,
        reserved_response_tokens=0,
        safety_tokens=0,
        count_context_tokens=count_characters,
    )

    assert (
        result.included_history_exchange_ids
        == (
            "middle",
            "new",
        )
    )

    assert (
        result.omitted_history_exchange_ids
        == (
            "old",
        )
    )

    assert [
        (
            message.exchange_id,
            message.role,
            message.content,
        )
        for message in result.messages
        if message.source
        == "recent_conversation"
    ] == [
        (
            "middle",
            "user",
            "2222",
        ),
        (
            "middle",
            "assistant",
            "bbbb",
        ),
        (
            "new",
            "user",
            "3333",
        ),
        (
            "new",
            "assistant",
            "cccc",
        ),
    ]


def test_history_exchange_is_never_partially_included():
    history = (
        exchange(
            "older",
            "11",
            "aa",
        ),
        exchange(
            "newest",
            "2222",
            "bbbb",
        ),
    )

    # Required context costs 6. Only six units remain, so the newest
    # eight-unit exchange cannot fit. Older history must not be used
    # as a substitute around that gap.
    result = build_context(
        system_prompt="SYS",
        current_user_text="NOW",
        history_exchanges=history,
        context_window_tokens=12,
        reserved_response_tokens=0,
        safety_tokens=0,
        count_context_tokens=count_characters,
    )

    assert (
        result.included_history_exchange_ids
        == ()
    )

    assert (
        result.omitted_history_exchange_ids
        == (
            "older",
            "newest",
        )
    )

    assert all(
        message.source
        != "recent_conversation"
        for message in result.messages
    )


def test_hidden_system_fragments_have_explicit_source_identity():
    result = build_context(
        system_prompt="SYS",
        current_user_text="NOW",
        system_fragments=(
            ContextSystemFragment(
                source="elapsed_time",
                content="TIME",
            ),
            ContextSystemFragment(
                source="turn_guidance",
                content="GUIDE",
            ),
        ),
        context_window_tokens=18,
        reserved_response_tokens=0,
        safety_tokens=0,
        count_context_tokens=count_characters,
    )

    assert [
        (
            message.role,
            message.content,
            message.source,
        )
        for message in result.messages
    ] == [
        (
            "system",
            "SYS",
            "system_prompt",
        ),
        (
            "system",
            "TIME",
            "elapsed_time",
        ),
        (
            "system",
            "GUIDE",
            "turn_guidance",
        ),
        (
            "user",
            "NOW",
            "current_user",
        ),
    ]

    assert (
        result.included_system_sources
        == (
            "elapsed_time",
            "turn_guidance",
        )
    )

    assert (
        result.omitted_system_sources
        == ()
    )


def test_oversized_optional_fragment_is_omitted_without_dropping_history():
    history = (
        exchange(
            "recent",
            "11",
            "aa",
        ),
    )

    result = build_context(
        system_prompt="SYS",
        current_user_text="NOW",
        system_fragments=(
            ContextSystemFragment(
                source="oversized_optional",
                content="123456789",
            ),
        ),
        history_exchanges=history,
        context_window_tokens=10,
        reserved_response_tokens=0,
        safety_tokens=0,
        count_context_tokens=count_characters,
    )

    assert (
        result.included_system_sources
        == ()
    )

    assert (
        result.omitted_system_sources
        == (
            "oversized_optional",
        )
    )

    assert (
        result.included_history_exchange_ids
        == (
            "recent",
        )
    )


def test_provider_serialization_strips_internal_context_metadata():
    result = build_context(
        system_prompt="SYS",
        current_user_text="NOW",
        history_exchanges=(
            exchange(
                "recent",
                "U",
                "A",
            ),
        ),
        context_window_tokens=20,
        reserved_response_tokens=0,
        safety_tokens=0,
        count_context_tokens=count_characters,
    )

    assert result.to_provider_messages() == (
        {
            "role": "system",
            "content": "SYS",
        },
        {
            "role": "user",
            "content": "U",
        },
        {
            "role": "assistant",
            "content": "A",
        },
        {
            "role": "user",
            "content": "NOW",
        },
    )

    assert all(
        set(message)
        == {
            "role",
            "content",
        }
        for message in (
            result.to_provider_messages()
        )
    )


def test_history_requires_complete_user_assistant_exchange():
    with pytest.raises(
        ValueError,
        match=(
            "exactly one user message followed "
            "by one assistant message"
        ),
    ):
        ContextHistoryExchange(
            exchange_id="broken",
            messages=(
                ContextHistoryMessage(
                    role="user",
                    content="Only half",
                ),
            ),
        )


def test_budget_reservations_reduce_only_available_input_capacity():
    result = build_context(
        system_prompt="1234",
        current_user_text="5678",
        context_window_tokens=20,
        reserved_response_tokens=5,
        safety_tokens=3,
        count_context_tokens=count_characters,
    )

    assert result.input_token_budget == 12
    assert result.used_input_tokens == 8
    assert result.remaining_input_tokens == 4


def test_context_build_is_deterministic_for_identical_inputs():
    kwargs = {
        "system_prompt": "SYS",
        "current_user_text": "NOW",
        "system_fragments": (
            ContextSystemFragment(
                source="elapsed_time",
                content="TIME",
            ),
        ),
        "history_exchanges": (
            exchange(
                "one",
                "1",
                "A",
            ),
            exchange(
                "two",
                "2",
                "B",
            ),
        ),
        "context_window_tokens": 20,
        "reserved_response_tokens": 1,
        "safety_tokens": 1,
        "count_context_tokens": (
            count_characters
        ),
    }

    first = build_context(
        **kwargs
    )

    second = build_context(
        **kwargs
    )

    assert second == first


def test_counter_receives_complete_ordered_candidate_context():
    history = (
        exchange(
            "recent",
            "U",
            "A",
        ),
    )

    seen = []

    def count_complete_context(
        messages,
    ):
        seen.append(
            tuple(
                (
                    message.role,
                    message.content,
                )
                for message in messages
            )
        )

        content_tokens = sum(
            len(
                message.content
            )
            for message in messages
        )

        # Simulate chat-template overhead that only exists once the
        # conversation contains more than the mandatory two messages.
        if len(messages) > 2:
            return (
                content_tokens
                + 10
            )

        return content_tokens

    result = build_context(
        system_prompt="S",
        current_user_text="N",
        history_exchanges=history,
        context_window_tokens=10,
        reserved_response_tokens=0,
        safety_tokens=0,
        count_context_tokens=(
            count_complete_context
        ),
    )

    assert (
        result.included_history_exchange_ids
        == ()
    )

    assert result.used_input_tokens == 2

    assert seen == [
        (
            (
                "system",
                "S",
            ),
            (
                "user",
                "N",
            ),
        ),
        (
            (
                "system",
                "S",
            ),
            (
                "user",
                "U",
            ),
            (
                "assistant",
                "A",
            ),
            (
                "user",
                "N",
            ),
        ),
    ]


def test_token_counter_must_return_nonnegative_integer():
    message = ContextMessage(
        role="system",
        content="SYS",
        source="test",
    )

    assert message.to_provider_message() == {
        "role": "system",
        "content": "SYS",
    }

    with pytest.raises(
        TypeError,
        match="must return an integer",
    ):
        build_context(
            system_prompt="SYS",
            current_user_text="NOW",
            context_window_tokens=20,
            reserved_response_tokens=0,
            safety_tokens=0,
            count_context_tokens=(
                lambda _message: 1.5
            ),
        )

    with pytest.raises(
        ValueError,
        match="must not return a negative",
    ):
        build_context(
            system_prompt="SYS",
            current_user_text="NOW",
            context_window_tokens=20,
            reserved_response_tokens=0,
            safety_tokens=0,
            count_context_tokens=(
                lambda _message: -1
            ),
        )
