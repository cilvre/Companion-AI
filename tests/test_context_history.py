from datetime import (
    datetime,
    timezone,
)

import pytest

from app.context_history import (
    ContextHistoryError,
    context_history_from_exchanges,
    load_context_history,
)
from app.runtime_conversation import (
    ConversationExchangeRecord,
    ConversationMessageRecord,
    RuntimeConversationStore,
)


NOW = datetime(
    2026,
    10,
    1,
    12,
    0,
    tzinfo=timezone.utc,
)


def message(
    *,
    message_id,
    exchange_id="exchange",
    role,
    text,
    ordinal,
):
    return ConversationMessageRecord(
        message_id=message_id,
        exchange_id=exchange_id,
        role=role,
        text=text,
        ordinal=ordinal,
        created_at=NOW,
    )


def completed_conversation(
    *,
    exchange_id="exchange",
    messages=None,
    completed_at=NOW,
):
    if messages is None:
        messages = (
            message(
                message_id="user-message",
                exchange_id=exchange_id,
                role="user",
                text="Hello",
                ordinal=0,
            ),
            message(
                message_id="companion-message",
                exchange_id=exchange_id,
                role="companion",
                text="Hi",
                ordinal=1,
            ),
        )

    return ConversationExchangeRecord(
        exchange_id=exchange_id,
        source="text",
        kind="conversation",
        state="complete",
        created_at=NOW,
        completed_at=completed_at,
        updated_at=NOW,
        messages=tuple(
            messages
        ),
    )


def test_load_context_history_preserves_repository_chronology_and_ids(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    first = store.save_completed_exchange(
        "First question",
        "First answer",
    )

    second = store.save_completed_exchange(
        "Second question",
        "Second answer",
    )

    history = load_context_history(
        store
    )

    assert [
        exchange.exchange_id
        for exchange in history
    ] == [
        first.exchange_id,
        second.exchange_id,
    ]

    assert [
        (
            message.role,
            message.content,
            message.message_id,
        )
        for exchange in history
        for message in exchange.messages
    ] == [
        (
            "user",
            "First question",
            first.messages[0].message_id,
        ),
        (
            "assistant",
            "First answer",
            first.messages[1].message_id,
        ),
        (
            "user",
            "Second question",
            second.messages[0].message_id,
        ),
        (
            "assistant",
            "Second answer",
            second.messages[1].message_id,
        ),
    ]


def test_context_history_filters_legitimate_nonconversation_records(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    first = store.save_completed_exchange(
        "Normal one",
        "Reply one",
    )

    store.save_completed_exchange(
        "legacy conversation command",
        "Legacy conversation command response.",
        kind="conversation_command",
    )

    store.save_completed_exchange(
        "No reply",
        None,
        kind="no_response",
    )

    failed = store.begin_exchange(
        "Failed request",
        kind="turn",
    )
    store.fail_exchange(
        failed.exchange_id
    )

    interrupted = store.begin_exchange(
        "Interrupted request",
        kind="turn",
    )
    store.interrupt_exchange(
        interrupted.exchange_id
    )

    second = store.save_completed_exchange(
        "Normal two",
        "Reply two",
    )

    history = load_context_history(
        store
    )

    assert [
        exchange.exchange_id
        for exchange in history
    ] == [
        first.exchange_id,
        second.exchange_id,
    ]


def test_context_history_preserves_visible_text_exactly(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    persisted = (
        store.save_completed_exchange(
            "  user text exactly  ",
            "  companion text exactly  ",
        )
    )

    history = load_context_history(
        store
    )

    assert len(history) == 1

    assert [
        message.content
        for message in history[0].messages
    ] == [
        "  user text exactly  ",
        "  companion text exactly  ",
    ]

    assert history[0].exchange_id == (
        persisted.exchange_id
    )


def test_context_history_rejects_missing_completed_at():
    malformed = completed_conversation(
        completed_at=None
    )

    with pytest.raises(
        ContextHistoryError,
        match="missing completed_at",
    ):
        context_history_from_exchanges(
            (
                malformed,
            )
        )


def test_context_history_rejects_incomplete_conversation_shape():
    malformed = completed_conversation(
        messages=(
            message(
                message_id="only-user",
                role="user",
                text="Only half",
                ordinal=0,
            ),
        )
    )

    with pytest.raises(
        ContextHistoryError,
        match="exactly two messages",
    ):
        context_history_from_exchanges(
            (
                malformed,
            )
        )


def test_context_history_rejects_wrong_roles_or_ordinals():
    malformed = completed_conversation(
        messages=(
            message(
                message_id="first",
                role="companion",
                text="Wrong first role",
                ordinal=0,
            ),
            message(
                message_id="second",
                role="user",
                text="Wrong second role",
                ordinal=1,
            ),
        )
    )

    with pytest.raises(
        ContextHistoryError,
        match=(
            "ordinal-0 user and ordinal-1 "
            "companion"
        ),
    ):
        context_history_from_exchanges(
            (
                malformed,
            )
        )


def test_context_history_rejects_message_exchange_identity_mismatch():
    malformed = completed_conversation(
        exchange_id="owner",
        messages=(
            message(
                message_id="user-message",
                exchange_id="other",
                role="user",
                text="Hello",
                ordinal=0,
            ),
            message(
                message_id="companion-message",
                exchange_id="owner",
                role="companion",
                text="Hi",
                ordinal=1,
            ),
        ),
    )

    with pytest.raises(
        ContextHistoryError,
        match="exchange identity",
    ):
        context_history_from_exchanges(
            (
                malformed,
            )
        )


def test_context_history_rejects_duplicate_message_ids():
    malformed = completed_conversation(
        messages=(
            message(
                message_id="same",
                role="user",
                text="Hello",
                ordinal=0,
            ),
            message(
                message_id="same",
                role="companion",
                text="Hi",
                ordinal=1,
            ),
        )
    )

    with pytest.raises(
        ContextHistoryError,
        match="message ids must be distinct",
    ):
        context_history_from_exchanges(
            (
                malformed,
            )
        )


def test_context_history_rejects_duplicate_eligible_exchange_ids():
    first = completed_conversation(
        exchange_id="duplicate"
    )

    second = completed_conversation(
        exchange_id="duplicate",
        messages=(
            message(
                message_id="user-two",
                exchange_id="duplicate",
                role="user",
                text="Second",
                ordinal=0,
            ),
            message(
                message_id="companion-two",
                exchange_id="duplicate",
                role="companion",
                text="Second reply",
                ordinal=1,
            ),
        ),
    )

    with pytest.raises(
        ContextHistoryError,
        match="exchange ids must be unique",
    ):
        context_history_from_exchanges(
            (
                first,
                second,
            )
        )


def test_context_history_requires_runtime_exchange_records():
    with pytest.raises(
        TypeError,
        match=(
            "ConversationExchangeRecord records"
        ),
    ):
        context_history_from_exchanges(
            (
                object(),
            )
        )


def test_load_context_history_requires_runtime_store():
    with pytest.raises(
        TypeError,
        match="RuntimeConversationStore",
    ):
        load_context_history(
            object()
        )


# ---- bounded history window (increment 4) ----


def _store_with_exchanges(tmp_path, count):
    store = RuntimeConversationStore(tmp_path / "runtime.db")
    for index in range(count):
        store.save_completed_exchange(
            f"Question {index}",
            f"Answer {index}",
        )
    return store


def test_load_context_history_caps_to_most_recent_exchanges(tmp_path):
    store = _store_with_exchanges(tmp_path, 5)

    history = load_context_history(store, max_exchanges=3)

    assert len(history) == 3
    texts = [exchange.messages[0].content for exchange in history]
    assert texts == ["Question 2", "Question 3", "Question 4"]


def test_load_context_history_cap_larger_than_history_is_whole(tmp_path):
    store = _store_with_exchanges(tmp_path, 2)

    history = load_context_history(store, max_exchanges=10)

    assert len(history) == 2


def test_load_context_history_zero_cap_yields_no_history(tmp_path):
    store = _store_with_exchanges(tmp_path, 2)

    assert load_context_history(store, max_exchanges=0) == ()


def test_load_context_history_none_cap_is_unbounded(tmp_path):
    store = _store_with_exchanges(tmp_path, 4)

    assert len(load_context_history(store)) == 4


def test_load_context_history_rejects_negative_cap(tmp_path):
    store = _store_with_exchanges(tmp_path, 1)

    with pytest.raises(ValueError):
        load_context_history(store, max_exchanges=-1)


def test_context_history_strips_emotes_from_model_view(tmp_path):
    """The model must not see its own emotes: history imitation
    amplifies them turn over turn. Display keeps the original text;
    only the model-facing history view is sanitized."""
    store = RuntimeConversationStore(tmp_path / "runtime.db")

    store.save_completed_exchange(
        "How are you?",
        "Hey there! *smiles* How's your day going? *warm* *curious*",
    )

    history = load_context_history(store)

    user_message, companion_message = history[0].messages
    assert user_message.content == "How are you?"
    assert companion_message.content == (
        "Hey there! How's your day going?"
    )


def test_context_history_keeps_markdown_emphasis(tmp_path):
    """Ordinary Markdown emphasis is meaning, not emote: it survives
    sanitization (asterisks removed, words kept)."""
    store = RuntimeConversationStore(tmp_path / "runtime.db")

    store.save_completed_exchange(
        "Really?",
        "I *really* mean it.",
    )

    history = load_context_history(store)

    assert history[0].messages[1].content == "I really mean it."


def test_context_history_keeps_emote_only_reply(tmp_path):
    """An emote-only reply would sanitize to empty; keeping the
    original is better than an empty history turn."""
    store = RuntimeConversationStore(tmp_path / "runtime.db")

    store.save_completed_exchange(
        "*waves*",
        "*giggles*",
    )

    history = load_context_history(store)

    assert history[0].messages[1].content == "*giggles*"
