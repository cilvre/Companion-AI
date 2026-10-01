from datetime import (
    datetime,
    timedelta,
    timezone,
)
import sqlite3

import pytest

import app.runtime_conversation as conversation_module

from app.runtime_conversation import (
    DEFAULT_VISIBLE_MESSAGE_LIMIT,
    RuntimeConversationStore,
)


def test_completed_exchange_round_trips_with_stable_ids(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    completed_at = datetime(
        2026,
        9,
        30,
        20,
        15,
        tzinfo=timezone.utc,
    )

    saved = store.save_completed_exchange(
        "Hello",
        "Hi there.",
        source="text",
        kind="conversation",
        completed_at=completed_at,
    )

    loaded = store.load_exchanges()

    assert len(loaded) == 1

    exchange = loaded[0]

    assert (
        exchange.exchange_id
        == saved.exchange_id
    )

    assert exchange.source == "text"
    assert exchange.kind == "conversation"
    assert exchange.state == "complete"
    assert exchange.completed_at == completed_at

    assert [
        (
            message.message_id,
            message.role,
            message.text,
            message.ordinal,
        )
        for message in exchange.messages
    ] == [
        (
            saved.messages[0].message_id,
            "user",
            "Hello",
            0,
        ),
        (
            saved.messages[1].message_id,
            "companion",
            "Hi there.",
            1,
        ),
    ]


def test_exchange_ids_do_not_repeat(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    first = store.save_completed_exchange(
        "First",
        "Reply one",
    )

    second = store.save_completed_exchange(
        "Second",
        "Reply two",
    )

    assert (
        first.exchange_id
        != second.exchange_id
    )

    message_ids = {
        message.message_id
        for exchange in (
            first,
            second,
        )
        for message in exchange.messages
    }

    assert len(message_ids) == 4


def test_single_visible_user_message_is_valid_exchange(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    saved = store.save_completed_exchange(
        "Are you there?",
        None,
        kind="no_response",
    )

    assert len(saved.messages) == 1
    assert saved.messages[0].role == "user"

    loaded = store.load_exchanges()

    assert len(loaded) == 1
    assert len(loaded[0].messages) == 1
    assert loaded[0].kind == "no_response"


def test_visible_messages_load_in_conversation_order(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    store.save_completed_exchange(
        "One",
        "A",
    )

    store.save_completed_exchange(
        "Two",
        "B",
    )

    store.save_completed_exchange(
        "Three",
        None,
        kind="no_response",
    )

    assert [
        (
            message.role,
            message.text,
        )
        for message in (
            store.load_visible_messages()
        )
    ] == [
        ("user", "One"),
        ("companion", "A"),
        ("user", "Two"),
        ("companion", "B"),
        ("user", "Three"),
    ]


def test_pruning_removes_oldest_complete_exchange_as_unit(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db",
        visible_message_limit=4,
    )

    first = store.save_completed_exchange(
        "One",
        "A",
    )

    second = store.save_completed_exchange(
        "Two",
        "B",
    )

    third = store.save_completed_exchange(
        "Three",
        "C",
    )

    exchanges = store.load_exchanges()

    assert [
        exchange.exchange_id
        for exchange in exchanges
    ] == [
        second.exchange_id,
        third.exchange_id,
    ]

    assert [
        message.text
        for message in (
            store.load_visible_messages()
        )
    ] == [
        "Two",
        "B",
        "Three",
        "C",
    ]

    assert all(
        exchange.exchange_id
        != first.exchange_id
        for exchange in exchanges
    )


def test_single_message_exchange_prunes_logically(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db",
        visible_message_limit=3,
    )

    first = store.save_completed_exchange(
        "One",
        None,
        kind="no_response",
    )

    second = store.save_completed_exchange(
        "Two",
        "B",
    )

    assert len(
        store.load_visible_messages()
    ) == 3

    third = store.save_completed_exchange(
        "Three",
        "C",
    )

    exchanges = store.load_exchanges()

    assert [
        exchange.exchange_id
        for exchange in exchanges
    ] == [
        third.exchange_id,
    ]

    assert first.exchange_id not in {
        exchange.exchange_id
        for exchange in exchanges
    }

    assert second.exchange_id not in {
        exchange.exchange_id
        for exchange in exchanges
    }


def test_foreign_key_cascade_removes_owned_messages(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    saved = store.save_completed_exchange(
        "Hello",
        "Hi",
    )

    conn = sqlite3.connect(
        db
    )

    try:
        conn.execute(
            "PRAGMA foreign_keys = ON"
        )

        conn.execute(
            """
            DELETE FROM conversation_exchanges
            WHERE exchange_id = ?
            """,
            (
                saved.exchange_id,
            ),
        )

        conn.commit()

        count = conn.execute(
            """
            SELECT COUNT(*)
            FROM conversation_messages
            WHERE exchange_id = ?
            """,
            (
                saved.exchange_id,
            ),
        ).fetchone()[0]

        assert count == 0

    finally:
        conn.close()


def test_failed_exchange_write_rolls_back_everything(
    monkeypatch,
    tmp_path,
):
    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    generated = iter(
        (
            "exchange-fixed",
            "message-duplicate",
            "message-duplicate",
        )
    )

    monkeypatch.setattr(
        conversation_module,
        "_new_id",
        lambda: next(
            generated
        ),
    )

    with pytest.raises(
        sqlite3.IntegrityError,
    ):
        store.save_completed_exchange(
            "Hello",
            "Hi",
        )

    conn = sqlite3.connect(
        db
    )

    try:
        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM conversation_exchanges
            """
        ).fetchone()[0] == 0

        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM conversation_messages
            """
        ).fetchone()[0] == 0

    finally:
        conn.close()


def test_latest_completed_conversation_ignores_other_kinds(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    earlier = datetime(
        2026,
        9,
        28,
        12,
        0,
        tzinfo=timezone.utc,
    )

    later_command = (
        earlier
        + timedelta(
            days=1,
        )
    )

    store.save_completed_exchange(
        "Hello",
        "Hi",
        kind="conversation",
        completed_at=earlier,
    )

    store.save_completed_exchange(
        "one sentence mode",
        "One sentence mode enabled.",
        kind="conversation_command",
        completed_at=later_command,
    )

    assert (
        store.latest_completed_conversation_at()
        == earlier
    )


def test_latest_completed_conversation_uses_completion_time(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    later_completion = datetime(
        2026,
        9,
        30,
        18,
        30,
        tzinfo=timezone.utc,
    )

    backfilled_older_completion = datetime(
        2026,
        9,
        29,
        8,
        0,
        tzinfo=timezone.utc,
    )

    # Persist the chronologically newer conversation first,
    # then simulate a later restore/import of an older exchange.
    store.save_completed_exchange(
        "Newer conversation",
        "A",
        completed_at=later_completion,
    )

    store.save_completed_exchange(
        "Backfilled older conversation",
        "B",
        completed_at=(
            backfilled_older_completion
        ),
    )

    assert (
        store.latest_completed_conversation_at()
        == later_completion
    )


def test_latest_completed_conversation_is_none_when_absent(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    store.save_completed_exchange(
        "normal mode",
        "Normal mode enabled.",
        kind="conversation_command",
    )

    assert (
        store.latest_completed_conversation_at()
        is None
    )


@pytest.mark.parametrize(
    (
        "limit",
        "error",
    ),
    [
        (-1, ValueError),
        (0, ValueError),
        (1, ValueError),
        (True, ValueError),
        ("50", ValueError),
    ],
)
def test_visible_message_limit_must_allow_normal_exchange(
    tmp_path,
    limit,
    error,
):
    with pytest.raises(
        error,
        match="at least 2",
    ):
        RuntimeConversationStore(
            tmp_path / "runtime.db",
            visible_message_limit=limit,
        )


def test_default_visible_message_limit_is_fifty(
    tmp_path,
):
    assert DEFAULT_VISIBLE_MESSAGE_LIMIT == 50

    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    assert store.visible_message_limit == 50


def test_naive_completion_timestamp_is_rejected(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    with pytest.raises(
        ValueError,
        match="timezone-aware",
    ):
        store.save_completed_exchange(
            "Hello",
            "Hi",
            completed_at=datetime(
                2026,
                9,
                30,
                12,
                0,
            ),
        )


def test_visible_message_text_is_preserved_exactly(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    saved = store.save_completed_exchange(
        "  Hello there.\n",
        "\nHi there.  ",
    )

    assert saved.messages[0].text == (
        "  Hello there.\n"
    )

    assert saved.messages[1].text == (
        "\nHi there.  "
    )

    loaded = store.load_visible_messages()

    assert [
        message.text
        for message in loaded
    ] == [
        "  Hello there.\n",
        "\nHi there.  ",
    ]


def test_completed_normal_conversation_requires_companion_message(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    with pytest.raises(
        ValueError,
        match="requires companion_text",
    ):
        store.save_completed_exchange(
            "Are you there?",
            None,
        )

    assert store.load_exchanges() == ()
