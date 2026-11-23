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


def test_message_dates_lists_days_with_messages(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    # Two exchanges on separate days, with an empty day between
    # them: the facet must list only the days that hold messages,
    # oldest first, one entry per day.
    store.save_completed_exchange(
        "First question",
        "First reply",
        source="text",
        kind="conversation",
        completed_at=datetime(
            2026,
            10,
            26,
            12,
            0,
            tzinfo=timezone.utc,
        ),
    )

    store.save_completed_exchange(
        "Second question",
        "Second reply",
        source="text",
        kind="conversation",
        completed_at=datetime(
            2026,
            10,
            24,
            9,
            30,
            tzinfo=timezone.utc,
        ),
    )

    dates = store.message_dates()

    local_days = {
        created.astimezone().date().isoformat()
        for created in (
            datetime(2026, 10, 26, 12, 0, tzinfo=timezone.utc),
            datetime(2026, 10, 24, 9, 30, tzinfo=timezone.utc),
        )
    }

    assert set(dates) == local_days
    assert list(dates) == sorted(dates)


def test_message_dates_empty_store_returns_empty(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    assert store.message_dates() == ()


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
        "legacy conversation command",
        "Legacy conversation command response.",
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
        "legacy conversation command two",
        "Second legacy conversation command response.",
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


def test_default_retention_is_unlimited(
    tmp_path,
):
    assert DEFAULT_VISIBLE_MESSAGE_LIMIT is None

    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    assert store.visible_message_limit is None


def test_stored_text_history_is_not_pruned_by_default(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    first = store.save_completed_exchange(
        "First question",
        "First reply",
    )

    for index in range(30):
        store.save_completed_exchange(
            f"Question {index}",
            f"Reply {index}",
        )

    exchanges = store.load_exchanges()

    # 31 exchanges, none pruned.
    assert len(exchanges) == 31
    assert exchanges[0].exchange_id == first.exchange_id
    assert len(store.load_visible_messages()) == 62


def test_load_recent_exchanges_returns_bounded_chronological_tail(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    exchanges = [
        store.save_completed_exchange(
            f"Question {index}",
            f"Reply {index}",
        )
        for index in range(5)
    ]

    recent = store.load_recent_exchanges(2)

    assert [
        exchange.exchange_id
        for exchange in recent
    ] == [
        exchanges[3].exchange_id,
        exchanges[4].exchange_id,
    ]

    # Messages inside each returned exchange keep ordinal order.
    assert [
        message.text
        for message in recent[0].messages
    ] == ["Question 3", "Reply 3"]


def test_load_recent_exchanges_returns_all_when_short(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    store.save_completed_exchange("One", "A")

    assert len(store.load_recent_exchanges(10)) == 1


@pytest.mark.parametrize(
    ("limit", "error"),
    [
        (0, ValueError),
        (-1, ValueError),
        (True, ValueError),
        ("2", ValueError),
    ],
)
def test_load_recent_exchanges_validates_limit(
    tmp_path,
    limit,
    error,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    with pytest.raises(error):
        store.load_recent_exchanges(limit)


def test_load_messages_before_returns_older_window_oldest_first(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    first = store.save_completed_exchange("One", "A")
    second = store.save_completed_exchange("Two", "B")
    third = store.save_completed_exchange("Three", "C")

    anchor = second.messages[0].message_id

    older = store.load_messages_before(anchor, 10)

    # Only messages strictly older than the anchor, oldest first.
    assert [
        message.text
        for message in older
    ] == ["One", "A"]

    assert all(
        message.exchange_id == first.exchange_id
        for message in older
    )

    assert all(
        message.exchange_source == "text"
        and message.exchange_kind == "conversation"
        for message in older
    )

    assert (
        store.count_messages_before(anchor)
        == 2
    )

    assert (
        store.count_messages_before(
            third.messages[1].message_id
        )
        == 5
    )

    assert (
        store.count_messages_before(
            first.messages[0].message_id
        )
        == 0
    )


def test_load_messages_before_respects_limit(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    for index in range(5):
        store.save_completed_exchange(
            f"Question {index}",
            f"Reply {index}",
        )

    anchor = store.load_exchanges()[-1].messages[0].message_id

    older = store.load_messages_before(anchor, 3)

    # The window is strictly older than the anchor ("Question 4"),
    # newest three messages, returned oldest first.
    assert [
        message.text
        for message in older
    ] == ["Reply 2", "Question 3", "Reply 3"]


def test_load_messages_before_unknown_anchor_fails_closed(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    store.save_completed_exchange("One", "A")

    with pytest.raises(
        conversation_module.RuntimeConversationError,
        match="does",
    ):
        store.load_messages_before(
            "missing-message",
            10,
        )


def test_count_messages_before_unknown_anchor_is_zero(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    store.save_completed_exchange("One", "A")

    assert (
        store.count_messages_before(
            "missing-message"
        )
        == 0
    )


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


def test_begin_exchange_persists_user_before_response(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    created_at = datetime(
        2026,
        10,
        1,
        12,
        0,
        tzinfo=timezone.utc,
    )

    begun = store.begin_exchange(
        "Hello?",
        created_at=created_at,
    )

    assert begun.state == "in_progress"
    assert begun.completed_at is None
    assert len(begun.messages) == 1
    assert begun.messages[0].role == "user"
    assert begun.messages[0].text == "Hello?"

    restored = store.load_exchange(
        begun.exchange_id
    )

    assert restored == begun


def test_only_one_exchange_may_be_in_progress(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    first = store.begin_exchange(
        "First"
    )

    with pytest.raises(
        conversation_module.RuntimeConversationError,
        match="already in progress",
    ):
        store.begin_exchange(
            "Second"
        )

    assert [
        exchange.exchange_id
        for exchange in store.load_exchanges()
    ] == [
        first.exchange_id,
    ]


def test_complete_exchange_appends_companion_message(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    created_at = datetime(
        2026,
        10,
        1,
        12,
        0,
        tzinfo=timezone.utc,
    )

    completed_at = (
        created_at
        + timedelta(
            seconds=4,
        )
    )

    begun = store.begin_exchange(
        "Hello",
        created_at=created_at,
    )

    completed = store.complete_exchange(
        begun.exchange_id,
        "Hi.",
        completed_at=completed_at,
    )

    assert completed.state == "complete"
    assert completed.created_at == created_at
    assert completed.completed_at == completed_at
    assert completed.updated_at == completed_at

    assert [
        (
            message.role,
            message.text,
            message.ordinal,
        )
        for message in completed.messages
    ] == [
        (
            "user",
            "Hello",
            0,
        ),
        (
            "companion",
            "Hi.",
            1,
        ),
    ]

    assert (
        completed.messages[0].created_at
        == created_at
    )

    assert (
        completed.messages[1].created_at
        == completed_at
    )


@pytest.mark.parametrize(
    (
        "method_name",
        "expected_state",
    ),
    [
        (
            "fail_exchange",
            "failed",
        ),
        (
            "interrupt_exchange",
            "interrupted",
        ),
    ],
)
def test_terminal_user_only_exchange_is_retained(
    tmp_path,
    method_name,
    expected_state,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    begun = store.begin_exchange(
        "Keep this visible."
    )

    method = getattr(
        store,
        method_name,
    )

    finalized = method(
        begun.exchange_id
    )

    assert finalized.state == expected_state
    assert finalized.completed_at is None

    assert [
        (
            message.role,
            message.text,
        )
        for message in finalized.messages
    ] == [
        (
            "user",
            "Keep this visible.",
        ),
    ]


def test_terminal_user_only_exchange_is_not_temporal_contact(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    successful_at = datetime(
        2026,
        9,
        30,
        12,
        0,
        tzinfo=timezone.utc,
    )

    store.save_completed_exchange(
        "Earlier",
        "Successful reply",
        completed_at=successful_at,
    )

    later = store.begin_exchange(
        "This one fails",
        created_at=(
            successful_at
            + timedelta(
                hours=4,
            )
        ),
    )

    store.fail_exchange(
        later.exchange_id,
        failed_at=(
            successful_at
            + timedelta(
                hours=4,
                seconds=5,
            )
        ),
    )

    assert (
        store.latest_completed_conversation_at()
        == successful_at
    )


def test_terminal_exchanges_are_pruned_as_whole_units(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db",
        visible_message_limit=3,
    )

    first = store.begin_exchange(
        "Failed first"
    )

    store.fail_exchange(
        first.exchange_id
    )

    second = store.save_completed_exchange(
        "Second",
        "B",
    )

    assert len(
        store.load_visible_messages()
    ) == 3

    third = store.begin_exchange(
        "Third"
    )

    exchanges = store.load_exchanges()

    assert first.exchange_id not in {
        exchange.exchange_id
        for exchange in exchanges
    }

    assert [
        message.text
        for message in (
            store.load_visible_messages()
        )
    ] == [
        "Second",
        "B",
        "Third",
    ]

    assert (
        store.load_exchange(
            third.exchange_id
        ).state
        == "in_progress"
    )


def test_in_progress_exchange_is_never_pruned(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db",
        visible_message_limit=2,
    )

    completed = store.save_completed_exchange(
        "Old",
        "Reply",
    )

    active = store.begin_exchange(
        "Current"
    )

    exchanges = store.load_exchanges()

    assert completed.exchange_id not in {
        exchange.exchange_id
        for exchange in exchanges
    }

    assert [
        exchange.exchange_id
        for exchange in exchanges
    ] == [
        active.exchange_id,
    ]

    assert active.state == "in_progress"


def test_complete_exchange_cannot_run_twice(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    begun = store.begin_exchange(
        "Hello"
    )

    store.complete_exchange(
        begun.exchange_id,
        "Hi",
    )

    with pytest.raises(
        conversation_module.RuntimeConversationError,
        match="not in progress",
    ):
        store.complete_exchange(
            begun.exchange_id,
            "Second reply",
        )

    loaded = store.load_exchange(
        begun.exchange_id
    )

    assert [
        message.text
        for message in loaded.messages
    ] == [
        "Hello",
        "Hi",
    ]


def test_terminal_transition_cannot_follow_completion(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    begun = store.begin_exchange(
        "Hello"
    )

    store.complete_exchange(
        begun.exchange_id,
        "Hi",
    )

    with pytest.raises(
        conversation_module.RuntimeConversationError,
        match="not in progress",
    ):
        store.interrupt_exchange(
            begun.exchange_id
        )


def test_completion_before_creation_is_rejected_without_mutation(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    created_at = datetime(
        2026,
        10,
        1,
        12,
        0,
        tzinfo=timezone.utc,
    )

    begun = store.begin_exchange(
        "Hello",
        created_at=created_at,
    )

    with pytest.raises(
        ValueError,
        match="cannot precede",
    ):
        store.complete_exchange(
            begun.exchange_id,
            "Hi",
            completed_at=(
                created_at
                - timedelta(
                    seconds=1,
                )
            ),
        )

    restored = store.load_exchange(
        begun.exchange_id
    )

    assert restored.state == "in_progress"
    assert restored.completed_at is None
    assert len(restored.messages) == 1


def test_terminal_time_before_creation_is_rejected_without_mutation(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    created_at = datetime(
        2026,
        10,
        1,
        12,
        0,
        tzinfo=timezone.utc,
    )

    begun = store.begin_exchange(
        "Hello",
        created_at=created_at,
    )

    with pytest.raises(
        ValueError,
        match="cannot precede",
    ):
        store.fail_exchange(
            begun.exchange_id,
            failed_at=(
                created_at
                - timedelta(
                    seconds=1,
                )
            ),
        )

    assert (
        store.load_exchange(
            begun.exchange_id
        ).state
        == "in_progress"
    )


def test_unknown_exchange_transition_fails_closed(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    with pytest.raises(
        conversation_module.RuntimeConversationError,
        match="does not exist",
    ):
        store.complete_exchange(
            "missing-exchange",
            "Hi",
        )


def test_direct_completed_save_rejects_active_exchange(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db",
        visible_message_limit=2,
    )

    active = store.begin_exchange(
        "Current user message"
    )

    with pytest.raises(
        conversation_module.RuntimeConversationError,
        match="while an exchange is in progress",
    ):
        store.save_completed_exchange(
            "Another user message",
            "Another reply",
        )

    exchanges = store.load_exchanges()

    assert [
        exchange.exchange_id
        for exchange in exchanges
    ] == [
        active.exchange_id,
    ]

    restored = exchanges[0]

    assert restored.state == "in_progress"

    assert [
        (
            message.role,
            message.text,
        )
        for message in restored.messages
    ] == [
        (
            "user",
            "Current user message",
        ),
    ]


def test_startup_reconciliation_interrupts_persisted_active_turn(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    first_process = RuntimeConversationStore(
        db
    )

    created_at = datetime(
        2026,
        10,
        1,
        12,
        0,
        tzinfo=timezone.utc,
    )

    begun = first_process.begin_exchange(
        "This survives the crash.",
        created_at=created_at,
    )

    restarted_process = RuntimeConversationStore(
        db
    )

    reconciled_at = (
        created_at
        + timedelta(
            minutes=3,
        )
    )

    recovered = (
        restarted_process.reconcile_startup(
            reconciled_at=reconciled_at,
        )
    )

    assert recovered.exchange_id == (
        begun.exchange_id
    )

    assert recovered.state == "interrupted"
    assert recovered.completed_at is None
    assert recovered.updated_at == reconciled_at

    assert [
        (
            message.role,
            message.text,
            message.ordinal,
        )
        for message in recovered.messages
    ] == [
        (
            "user",
            "This survives the crash.",
            0,
        ),
    ]

    assert (
        restarted_process.load_exchange(
            begun.exchange_id
        )
        == recovered
    )


def test_startup_reconciliation_is_noop_without_active_turn(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    completed = store.save_completed_exchange(
        "Hello",
        "Hi",
    )

    assert store.reconcile_startup() is None

    assert store.load_exchanges() == (
        completed,
    )


def test_startup_reconciliation_fails_closed_on_malformed_active_turn(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    begun = store.begin_exchange(
        "Do not lose this."
    )

    conn = sqlite3.connect(
        db
    )

    try:
        conn.execute(
            """
            DELETE FROM conversation_messages
            WHERE exchange_id = ?
            """,
            (
                begun.exchange_id,
            ),
        )

        conn.commit()

    finally:
        conn.close()

    with pytest.raises(
        conversation_module.RuntimeConversationError,
        match="exactly one ordinal-0 user message",
    ):
        store.reconcile_startup()

    restored = store.load_exchange(
        begun.exchange_id
    )

    assert restored.state == "in_progress"
    assert restored.messages == ()


def test_startup_reconciliation_fails_closed_on_multiple_active_turns(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    first = store.begin_exchange(
        "First active turn"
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
            INSERT INTO conversation_exchanges
            (
                exchange_id,
                source,
                kind,
                state,
                created_at,
                completed_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, NULL, ?)
            """,
            (
                "second-active-exchange",
                "text",
                "conversation",
                "in_progress",
                "2026-10-01T12:01:00Z",
                "2026-10-01T12:01:00Z",
            ),
        )

        conn.execute(
            """
            INSERT INTO conversation_messages
            (
                message_id,
                exchange_id,
                role,
                text,
                ordinal,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "second-active-message",
                "second-active-exchange",
                "user",
                "Second active turn",
                0,
                "2026-10-01T12:01:00Z",
            ),
        )

        conn.commit()

    finally:
        conn.close()

    with pytest.raises(
        conversation_module.RuntimeConversationError,
        match="Multiple exchanges are in progress",
    ):
        store.reconcile_startup()

    states = {
        exchange.exchange_id: exchange.state
        for exchange in store.load_exchanges()
    }

    assert states == {
        first.exchange_id: "in_progress",
        "second-active-exchange": "in_progress",
    }


def test_startup_reconciliation_clamps_clock_rollback(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    created_at = datetime(
        2026,
        10,
        1,
        12,
        0,
        tzinfo=timezone.utc,
    )

    begun = store.begin_exchange(
        "Clock changed.",
        created_at=created_at,
    )

    recovered = store.reconcile_startup(
        reconciled_at=(
            created_at
            - timedelta(
                hours=1,
            )
        ),
    )

    assert recovered.exchange_id == (
        begun.exchange_id
    )

    assert recovered.state == "interrupted"

    assert recovered.updated_at == created_at


def test_reconciled_interruption_is_not_temporal_contact(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    successful_at = datetime(
        2026,
        9,
        30,
        18,
        0,
        tzinfo=timezone.utc,
    )

    store.save_completed_exchange(
        "Earlier success",
        "Reply",
        completed_at=successful_at,
    )

    active = store.begin_exchange(
        "Interrupted later turn",
        created_at=(
            successful_at
            + timedelta(
                hours=5,
            )
        ),
    )

    recovered = store.reconcile_startup(
        reconciled_at=(
            successful_at
            + timedelta(
                hours=6,
            )
        ),
    )

    assert recovered.exchange_id == (
        active.exchange_id
    )

    assert recovered.state == "interrupted"

    assert (
        store.latest_completed_conversation_at()
        == successful_at
    )


def test_startup_reconciliation_is_idempotent(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    begun = store.begin_exchange(
        "Recover me once."
    )

    first = store.reconcile_startup()

    assert first.exchange_id == begun.exchange_id
    assert first.state == "interrupted"

    assert store.reconcile_startup() is None

    restored = store.load_exchange(
        begun.exchange_id
    )

    assert restored == first


def test_complete_exchange_can_finalize_user_only_no_response(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    begun = store.begin_exchange(
        "Are you there?",
        kind="turn",
    )

    completed = store.complete_exchange(
        begun.exchange_id,
        None,
        kind="no_response",
    )

    assert completed.state == "complete"
    assert completed.kind == "no_response"
    assert completed.completed_at is not None
    assert completed.updated_at == (
        completed.completed_at
    )

    assert [
        (
            message.role,
            message.text,
            message.ordinal,
        )
        for message in completed.messages
    ] == [
        (
            "user",
            "Are you there?",
            0,
        ),
    ]

    assert (
        store.latest_completed_conversation_at()
        is None
    )


def test_complete_exchange_can_finalize_command_kind(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    begun = store.begin_exchange(
        "legacy conversation command",
        kind="turn",
    )

    completed = store.complete_exchange(
        begun.exchange_id,
        "Legacy conversation command response.",
        kind="conversation_command",
    )

    assert completed.state == "complete"
    assert completed.kind == (
        "conversation_command"
    )

    assert [
        message.role
        for message in completed.messages
    ] == [
        "user",
        "companion",
    ]


def test_complete_exchange_final_conversation_still_requires_reply(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    begun = store.begin_exchange(
        "Hello?",
        kind="turn",
    )

    with pytest.raises(
        ValueError,
        match=(
            "completed conversation requires "
            "companion_text"
        ),
    ):
        store.complete_exchange(
            begun.exchange_id,
            None,
            kind="conversation",
        )

    restored = store.load_exchange(
        begun.exchange_id
    )

    assert restored.state == "in_progress"
    assert restored.kind == "turn"
    assert restored.completed_at is None


def test_seed_greeting_message_creates_single_companion_exchange(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    record = store.seed_greeting_message(
        "Hello there. I am glad you are here."
    )

    assert record.kind == "greeting"
    assert record.source == "greeting"
    assert record.state == "complete"
    assert len(record.messages) == 1

    message = record.messages[0]
    assert message.role == "companion"
    assert message.ordinal == 0
    assert message.text == (
        "Hello there. I am glad you are here."
    )

    loaded = store.load_exchanges()

    assert len(loaded) == 1
    assert loaded[0].exchange_id == record.exchange_id
    assert loaded[0].kind == "greeting"
    assert loaded[0].messages[0].message_id == (
        message.message_id
    )


def test_seed_greeting_message_stays_out_of_context_history(
    tmp_path,
):
    from app.context_history import (
        context_history_from_exchanges,
    )

    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    store.seed_greeting_message(
        "Hello there."
    )

    store.save_completed_exchange(
        "hello",
        "hi back",
    )

    history = context_history_from_exchanges(
        store.load_exchanges()
    )

    assert len(history) == 1


def test_seed_greeting_message_rejects_blank_text(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    with pytest.raises(ValueError):
        store.seed_greeting_message("   ")


def test_seed_greeting_message_is_pruned_as_oldest(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db",
        visible_message_limit=4,
    )

    store.seed_greeting_message(
        "Hello there."
    )

    store.save_completed_exchange(
        "one",
        "uno",
    )

    store.save_completed_exchange(
        "two",
        "dos",
    )

    exchanges = store.load_exchanges()

    kinds = [exchange.kind for exchange in exchanges]

    assert "greeting" not in kinds
    assert kinds == ["conversation", "conversation"]


def test_load_messages_after_round_trips_newer_window(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    first = store.save_completed_exchange(
        "one",
        "uno",
    )
    store.save_completed_exchange(
        "two",
        "dos",
    )

    anchor = first.messages[0].message_id

    views = store.load_messages_after(
        anchor,
        10,
    )

    assert [
        view.text
        for view in views
    ] == ["uno", "two", "dos"]

    assert store.count_messages_after(
        views[-1].message_id
    ) == 0

    assert store.count_messages_after(
        anchor
    ) == 3


def test_load_messages_after_unknown_anchor_fails_closed(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    store.save_completed_exchange(
        "one",
        "uno",
    )

    with pytest.raises(
        conversation_module.RuntimeConversationError
    ):
        store.load_messages_after(
            "missing-message",
            10,
        )

    assert store.count_messages_after(
        "missing-message"
    ) == 0


def test_first_message_at_or_after_and_last_message(
    tmp_path,
):
    store = RuntimeConversationStore(
        tmp_path / "runtime.db"
    )

    base = datetime(
        2026,
        10,
        1,
        12,
        0,
        tzinfo=timezone.utc,
    )

    first = store.save_completed_exchange(
        "one",
        "uno",
        completed_at=base,
    )
    second = store.save_completed_exchange(
        "two",
        "dos",
        completed_at=base
        + timedelta(
            days=1,
        ),
    )

    found = store.first_message_at_or_after(
        base + timedelta(
            hours=6,
        )
    )

    assert found is not None
    assert found.text == "two"
    assert found.message_id == (
        second.messages[0].message_id
    )

    assert store.first_message_at_or_after(
        base - timedelta(
            days=1,
        )
    ).message_id == first.messages[0].message_id

    assert store.first_message_at_or_after(
        base + timedelta(
            days=30,
        )
    ) is None

    last = store.last_message()

    assert last.text == "dos"

    empty = RuntimeConversationStore(
        tmp_path / "empty.db"
    )

    assert empty.last_message() is None
