import threading
import time

import pytest

import app.session as session
from app.interaction import CompanionTurn


def make_turn(
    user_text,
    response_text,
    *,
    source="text",
    kind="conversation",
):
    return CompanionTurn(
        user_text=user_text,
        response_text=response_text,
        source=source,
        kind=kind,
    )


def test_voice_and_text_share_transcript(
    monkeypatch,
):
    companion_session = session.CompanionSession()

    responses = iter(
        [
            make_turn(
                "Spoken question",
                "Spoken reply",
                source="voice",
            ),
            make_turn(
                "Typed question",
                "Typed reply",
                source="text",
            ),
        ]
    )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        lambda user_text, source="text": next(
            responses
        ),
    )

    companion_session.submit(
        "Spoken question",
        source="voice",
    )

    companion_session.submit(
        "Typed question",
        source="text",
    )

    entries = companion_session.transcript()

    assert [
        (
            entry.role,
            entry.text,
            entry.turn_source,
        )
        for entry in entries
    ] == [
        (
            "user",
            "Spoken question",
            "voice",
        ),
        (
            "companion",
            "Spoken reply",
            "voice",
        ),
        (
            "user",
            "Typed question",
            "text",
        ),
        (
            "companion",
            "Typed reply",
            "text",
        ),
    ]


def test_transcript_ids_are_monotonic(
    monkeypatch,
):
    companion_session = session.CompanionSession()

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        lambda user_text, source="text": make_turn(
            user_text,
            "Reply",
            source=source,
        ),
    )

    companion_session.submit(
        "First",
        source="voice",
    )

    companion_session.submit(
        "Second",
        source="text",
    )

    assert [
        entry.id
        for entry in companion_session.transcript()
    ] == [
        1,
        2,
        3,
        4,
    ]


def test_entries_after_returns_incremental_updates(
    monkeypatch,
):
    companion_session = session.CompanionSession()

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        lambda user_text, source="text": make_turn(
            user_text,
            "Reply",
            source=source,
        ),
    )

    companion_session.submit(
        "First",
        source="voice",
    )

    companion_session.submit(
        "Second",
        source="text",
    )

    entries = companion_session.entries_after(2)

    assert [
        entry.id
        for entry in entries
    ] == [
        3,
        4,
    ]

    assert [
        entry.text
        for entry in entries
    ] == [
        "Second",
        "Reply",
    ]


def test_empty_turn_is_not_added_to_transcript(
    monkeypatch,
):
    companion_session = session.CompanionSession()

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        lambda user_text, source="text": make_turn(
            "",
            None,
            source=source,
            kind="empty",
        ),
    )

    turn = companion_session.submit(
        "   ",
        source="text",
    )

    assert turn.kind == "empty"
    assert companion_session.transcript() == ()


def test_no_response_keeps_user_entry(
    monkeypatch,
):
    companion_session = session.CompanionSession()

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        lambda user_text, source="text": make_turn(
            user_text,
            None,
            source=source,
            kind="no_response",
        ),
    )

    companion_session.submit(
        "Are you there?",
        source="text",
    )

    entries = companion_session.transcript()

    assert len(entries) == 1
    assert entries[0].role == "user"
    assert entries[0].text == "Are you there?"
    assert entries[0].kind == "no_response"


def test_command_acknowledgement_is_visible(
    monkeypatch,
):
    companion_session = session.CompanionSession()

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        lambda user_text, source="text": make_turn(
            user_text,
            "Legacy conversation command response.",
            source=source,
            kind="conversation_command",
        ),
    )

    companion_session.submit(
        "legacy conversation command",
        source="text",
    )

    entries = companion_session.transcript()

    assert len(entries) == 2
    assert entries[0].role == "user"
    assert entries[1].role == "companion"
    assert entries[1].kind == (
        "conversation_command"
    )


def test_submit_serializes_concurrent_inputs(
    monkeypatch,
):
    companion_session = session.CompanionSession()

    active_calls = 0
    maximum_active_calls = 0
    counter_lock = threading.Lock()

    def fake_process(
        user_text,
        source="text",
    ):
        nonlocal active_calls
        nonlocal maximum_active_calls

        with counter_lock:
            active_calls += 1
            maximum_active_calls = max(
                maximum_active_calls,
                active_calls,
            )

        time.sleep(0.05)

        with counter_lock:
            active_calls -= 1

        return make_turn(
            user_text,
            f"Reply to {user_text}",
            source=source,
        )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        fake_process,
    )

    first = threading.Thread(
        target=companion_session.submit,
        args=("Voice turn",),
        kwargs={"source": "voice"},
    )

    second = threading.Thread(
        target=companion_session.submit,
        args=("Text turn",),
        kwargs={"source": "text"},
    )

    first.start()
    second.start()

    first.join()
    second.join()

    assert maximum_active_calls == 1

    entries = companion_session.transcript()

    assert len(entries) == 4

    assert {
        entries[0].turn_source,
        entries[2].turn_source,
    } == {
        "voice",
        "text",
    }


def test_entries_after_requires_integer():
    companion_session = session.CompanionSession()

    with pytest.raises(
        TypeError,
        match="entry_id must be an integer",
    ):
        companion_session.entries_after("1")


def test_persistent_session_restores_visible_transcript(
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    first = store.save_completed_exchange(
        "Earlier question",
        "Earlier reply",
        source="voice",
        kind="conversation",
    )

    second = store.save_completed_exchange(
        "Unanswered question",
        None,
        source="text",
        kind="no_response",
    )

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    entries = companion_session.transcript()

    assert [
        entry.id
        for entry in entries
    ] == [
        1,
        2,
        3,
    ]

    assert [
        (
            entry.role,
            entry.text,
            entry.turn_source,
            entry.kind,
        )
        for entry in entries
    ] == [
        (
            "user",
            "Earlier question",
            "voice",
            "conversation",
        ),
        (
            "companion",
            "Earlier reply",
            "voice",
            "conversation",
        ),
        (
            "user",
            "Unanswered question",
            "text",
            "no_response",
        ),
    ]

    assert [
        entry.message_id
        for entry in entries
    ] == [
        first.messages[0].message_id,
        first.messages[1].message_id,
        second.messages[0].message_id,
    ]

    assert [
        entry.exchange_id
        for entry in entries
    ] == [
        first.exchange_id,
        first.exchange_id,
        second.exchange_id,
    ]


def test_persistent_session_reconciles_abandoned_turn_before_restore(
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    begun = store.begin_exchange(
        "This turn was interrupted."
    )

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    entries = companion_session.transcript()

    assert len(entries) == 1

    entry = entries[0]

    assert entry.id == 1
    assert entry.role == "user"
    assert entry.text == (
        "This turn was interrupted."
    )

    assert entry.message_id == (
        begun.messages[0].message_id
    )

    assert entry.exchange_id == (
        begun.exchange_id
    )

    recovered = store.load_exchange(
        begun.exchange_id
    )

    assert recovered.state == "interrupted"
    assert recovered.completed_at is None


def test_persistent_session_open_is_idempotent(
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    store.save_completed_exchange(
        "Hello",
        "Hi",
    )

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    first = companion_session.transcript()
    second = companion_session.transcript()

    assert second == first

    assert [
        entry.id
        for entry in second
    ] == [
        1,
        2,
    ]


def test_restored_transcript_keeps_local_cursor_separate_from_durable_ids(
    monkeypatch,
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    persisted = store.save_completed_exchange(
        "Persisted question",
        "Persisted reply",
    )

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        lambda user_text, source="text", runtime_store=None,
        include_temporal_context=False, current_at=None: make_turn(
            user_text,
            "Fresh reply",
            source=source,
        ),
    )

    companion_session.submit(
        "Fresh question"
    )

    entries = companion_session.transcript()

    assert [
        entry.id
        for entry in entries
    ] == [
        1,
        2,
        3,
        4,
    ]

    assert [
        entry.message_id
        for entry in entries[:2]
    ] == [
        persisted.messages[0].message_id,
        persisted.messages[1].message_id,
    ]

    assert [
        entry.exchange_id
        for entry in entries[:2]
    ] == [
        persisted.exchange_id,
        persisted.exchange_id,
    ]

    live = store.load_exchanges()[-1]

    assert live.state == "complete"
    assert live.kind == "conversation"

    assert [
        entry.message_id
        for entry in entries[2:]
    ] == [
        live.messages[0].message_id,
        live.messages[1].message_id,
    ]

    assert [
        entry.exchange_id
        for entry in entries[2:]
    ] == [
        live.exchange_id,
        live.exchange_id,
    ]


def test_entries_after_works_across_restored_transcript(
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    store.save_completed_exchange(
        "One",
        "A",
    )

    store.save_completed_exchange(
        "Two",
        "B",
    )

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    entries = companion_session.entries_after(
        2
    )

    assert [
        entry.id
        for entry in entries
    ] == [
        3,
        4,
    ]

    assert [
        entry.text
        for entry in entries
    ] == [
        "Two",
        "B",
    ]


def test_active_session_targets_active_companion_runtime_db():
    assert session.ACTIVE_SESSION.runtime_db == (
        session.ACTIVE_COMPANION.runtime_db_path
    )


def test_persistent_submit_persists_user_before_processing(
    monkeypatch,
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    observed = []

    def fake_process(
        user_text,
        source="text",
        runtime_store=None,
    ):
        assert runtime_store is not None

        exchanges = (
            runtime_store.load_exchanges()
        )

        assert len(exchanges) == 1

        active = exchanges[0]

        observed.append(active)

        assert active.state == "in_progress"
        assert active.kind == "turn"
        assert active.source == "voice"

        assert [
            (
                message.role,
                message.text,
            )
            for message in active.messages
        ] == [
            (
                "user",
                "Hello before processing",
            ),
        ]

        return make_turn(
            "Hello before processing",
            "Durable reply",
            source="voice",
        )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        fake_process,
    )

    turn = companion_session.submit(
        "  Hello before processing  ",
        source=" voice ",
    )

    assert turn.response_text == (
        "Durable reply"
    )

    assert len(observed) == 1

    exchanges = store.load_exchanges()

    assert len(exchanges) == 1

    completed = exchanges[0]

    assert completed.state == "complete"
    assert completed.kind == "conversation"
    assert completed.source == "voice"

    entries = companion_session.transcript()

    assert [
        entry.id
        for entry in entries
    ] == [
        1,
        2,
    ]

    assert [
        entry.message_id
        for entry in entries
    ] == [
        completed.messages[0].message_id,
        completed.messages[1].message_id,
    ]

    assert [
        entry.exchange_id
        for entry in entries
    ] == [
        completed.exchange_id,
        completed.exchange_id,
    ]


def test_persistent_no_response_is_completed_user_only_turn(
    monkeypatch,
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        lambda user_text, source="text", runtime_store=None: make_turn(
            user_text.strip(),
            None,
            source=source.strip() or "text",
            kind="no_response",
        ),
    )

    turn = companion_session.submit(
        "Are you there?"
    )

    assert turn.kind == "no_response"

    exchanges = store.load_exchanges()

    assert len(exchanges) == 1

    completed = exchanges[0]

    assert completed.state == "complete"
    assert completed.kind == "no_response"
    assert completed.completed_at is not None
    assert len(completed.messages) == 1

    entries = companion_session.transcript()

    assert len(entries) == 1
    assert entries[0].kind == "no_response"
    assert entries[0].message_id == (
        completed.messages[0].message_id
    )
    assert entries[0].exchange_id == (
        completed.exchange_id
    )


def test_persistent_command_records_final_command_kind(
    monkeypatch,
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        lambda user_text, source="text", runtime_store=None: make_turn(
            user_text,
            "Legacy conversation command response.",
            source=source,
            kind="conversation_command",
        ),
    )

    companion_session.submit(
        "legacy conversation command"
    )

    completed = store.load_exchanges()[0]

    assert completed.state == "complete"
    assert completed.kind == (
        "conversation_command"
    )

    entries = companion_session.transcript()

    assert [
        entry.kind
        for entry in entries
    ] == [
        "conversation_command",
        "conversation_command",
    ]

    assert all(
        entry.exchange_id
        == completed.exchange_id
        for entry in entries
    )


def test_persistent_processing_exception_marks_exchange_failed(
    monkeypatch,
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    def fail_processing(
        user_text,
        source="text",
        runtime_store=None,
    ):
        raise RuntimeError(
            "simulated turn failure"
        )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        fail_processing,
    )

    with pytest.raises(
        RuntimeError,
        match="simulated turn failure",
    ):
        companion_session.submit(
            "Please survive this failure."
        )

    failed = store.load_exchanges()[0]

    assert failed.state == "failed"
    assert failed.kind == "turn"
    assert failed.completed_at is None

    entries = companion_session.transcript()

    assert len(entries) == 1
    assert entries[0].role == "user"
    assert entries[0].text == (
        "Please survive this failure."
    )
    assert entries[0].message_id == (
        failed.messages[0].message_id
    )
    assert entries[0].exchange_id == (
        failed.exchange_id
    )


def test_persistent_keyboard_interrupt_marks_exchange_interrupted(
    monkeypatch,
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    def interrupt_processing(
        user_text,
        source="text",
        runtime_store=None,
    ):
        raise KeyboardInterrupt()

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        interrupt_processing,
    )

    with pytest.raises(
        KeyboardInterrupt
    ):
        companion_session.submit(
            "Interrupted request"
        )

    interrupted = store.load_exchanges()[0]

    assert interrupted.state == "interrupted"
    assert interrupted.kind == "turn"
    assert interrupted.completed_at is None

    entries = companion_session.transcript()

    assert len(entries) == 1
    assert entries[0].exchange_id == (
        interrupted.exchange_id
    )


def test_persistent_empty_input_creates_no_exchange(
    monkeypatch,
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        lambda user_text, source="text": make_turn(
            "",
            None,
            source=source,
            kind="empty",
        ),
    )

    turn = companion_session.submit(
        "   "
    )

    assert turn.kind == "empty"
    assert store.load_exchanges() == ()
    assert companion_session.transcript() == ()


def test_persistent_submit_keeps_session_aligned_with_durable_retention(
    monkeypatch,
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    for index in range(25):
        store.save_completed_exchange(
            f"Question {index}",
            f"Reply {index}",
        )

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    before = companion_session.transcript()

    assert len(before) == 50

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        lambda user_text, source="text", runtime_store=None,
        include_temporal_context=False, current_at=None: make_turn(
            user_text,
            "Newest reply",
            source=source,
        ),
    )

    companion_session.submit(
        "Newest question"
    )

    entries = companion_session.transcript()
    exchanges = store.load_exchanges()

    durable_message_ids = [
        message.message_id
        for exchange in exchanges
        for message in exchange.messages
    ]

    # Default retention is unlimited: nothing is pruned, and the
    # presentation transcript stays aligned with durable storage.
    assert len(entries) == 52
    assert len(durable_message_ids) == 52

    assert [
        entry.message_id
        for entry in entries
    ] == durable_message_ids

    assert [
        entry.id
        for entry in entries[:2]
    ] == [
        1,
        2,
    ]

    assert [
        entry.id
        for entry in entries[-2:]
    ] == [
        51,
        52,
    ]

    assert [
        entry.text
        for entry in entries[-2:]
    ] == [
        "Newest question",
        "Newest reply",
    ]



def test_bounded_restore_loads_only_recent_window(
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(db)

    oldest = store.save_completed_exchange(
        "Oldest question",
        "Oldest reply",
    )

    for index in range(5):
        store.save_completed_exchange(
            f"Question {index}",
            f"Reply {index}",
        )

    companion_session = session.CompanionSession(
        runtime_db=db,
        restore_exchange_limit=3,
    )

    entries = companion_session.transcript()

    # Only the newest 3 exchanges are restored: Q2, Q3, Q4.
    assert len(entries) == 6
    assert [
        entry.text
        for entry in entries[:2]
    ] == [
        "Question 2",
        "Reply 2",
    ]

    assert (
        oldest.exchange_id
        not in {
            entry.exchange_id
            for entry in entries
        }
    )

    # Durable storage is untouched by the bounded restore.
    assert len(store.load_exchanges()) == 6


def test_older_available_reflects_unrestored_history(
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(db)

    for index in range(4):
        store.save_completed_exchange(
            f"Question {index}",
            f"Reply {index}",
        )

    bounded = session.CompanionSession(
        runtime_db=db,
        restore_exchange_limit=2,
    )

    assert bounded.older_available is True

    full = session.CompanionSession(
        runtime_db=db,
        restore_exchange_limit=10,
    )

    assert full.older_available is False


def test_older_messages_returns_older_window_and_has_more(
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(db)

    for index in range(6):
        store.save_completed_exchange(
            f"Question {index}",
            f"Reply {index}",
        )

    companion_session = session.CompanionSession(
        runtime_db=db,
        restore_exchange_limit=2,
    )

    entries = companion_session.transcript()

    anchor = entries[0].message_id

    older, has_more = companion_session.older_messages(
        anchor,
        limit=4,
    )

    assert has_more is True

    # The anchor is "Question 4" (first restored entry); the window is
    # the four messages strictly older than it, oldest first.
    assert [
        entry["text"]
        for entry in older
    ] == [
        "Question 2",
        "Reply 2",
        "Question 3",
        "Reply 3",
    ]

    assert all(
        entry["role"] in {"user", "companion"}
        and entry["turn_source"] == "text"
        and entry["kind"] == "conversation"
        and entry["created_at"]
        for entry in older
    )

    # Scrollback does not disturb the live presentation cursor.
    assert companion_session.transcript() == entries


def test_jump_to_time_returns_window_around_target(
    tmp_path,
):
    from datetime import (
        datetime,
        timedelta,
        timezone,
    )

    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(db)

    base = datetime(
        2026,
        10,
        1,
        12,
        0,
        tzinfo=timezone.utc,
    )

    for index in range(6):
        store.save_completed_exchange(
            f"Question {index}",
            f"Reply {index}",
            completed_at=base
            + timedelta(
                days=index,
            ),
        )

    companion_session = session.CompanionSession(
        runtime_db=db,
        restore_exchange_limit=2,
    )

    entries, has_older, has_newer = (
        companion_session.jump_to_time(
            base + timedelta(
                days=2,
            ),
            limit=2,
        )
    )

    assert [
        entry["text"]
        for entry in entries
    ] == [
        "Question 2",
        "Reply 2",
    ]
    assert has_older is True
    assert has_newer is True


def test_jump_to_time_past_newest_lands_on_latest_window(
    tmp_path,
):
    from datetime import (
        datetime,
        timedelta,
        timezone,
    )

    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(db)

    base = datetime(
        2026,
        10,
        1,
        12,
        0,
        tzinfo=timezone.utc,
    )

    for index in range(4):
        store.save_completed_exchange(
            f"Question {index}",
            f"Reply {index}",
            completed_at=base
            + timedelta(
                days=index,
            ),
        )

    companion_session = session.CompanionSession(
        runtime_db=db,
        restore_exchange_limit=2,
    )

    entries, has_older, has_newer = (
        companion_session.jump_to_time(
            base + timedelta(
                days=90,
            ),
            limit=4,
        )
    )

    assert [
        entry["text"]
        for entry in entries
    ] == [
        "Question 2",
        "Reply 2",
        "Question 3",
        "Reply 3",
    ]
    assert has_older is True
    assert has_newer is False


def test_jump_to_time_on_empty_history_is_empty(
    tmp_path,
):
    from datetime import (
        datetime,
        timezone,
    )

    db = tmp_path / "runtime.db"

    companion_session = session.CompanionSession(
        runtime_db=db,
    )

    entries, has_older, has_newer = (
        companion_session.jump_to_time(
            datetime(
                2026,
                10,
                1,
                tzinfo=timezone.utc,
            )
        )
    )

    assert entries == ()
    assert has_older is False
    assert has_newer is False


def test_newer_messages_returns_newer_window_and_has_more(
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(db)

    first = store.save_completed_exchange(
        "Question 0",
        "Reply 0",
    )
    store.save_completed_exchange(
        "Question 1",
        "Reply 1",
    )

    companion_session = session.CompanionSession(
        runtime_db=db,
        restore_exchange_limit=1,
    )

    anchor = first.messages[0].message_id

    newer, has_more = (
        companion_session.newer_messages(
            anchor,
            limit=3,
        )
    )

    assert [
        entry["text"]
        for entry in newer
    ] == [
        "Reply 0",
        "Question 1",
        "Reply 1",
    ]
    assert has_more is False


def test_older_messages_reports_no_more_at_oldest_edge(
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(db)

    for index in range(4):
        store.save_completed_exchange(
            f"Question {index}",
            f"Reply {index}",
        )

    companion_session = session.CompanionSession(
        runtime_db=db,
        restore_exchange_limit=2,
    )

    anchor = companion_session.transcript()[0].message_id

    older, has_more = companion_session.older_messages(
        anchor,
        limit=100,
    )

    assert has_more is False
    assert [
        entry["text"]
        for entry in older
    ] == [
        "Question 0",
        "Reply 0",
        "Question 1",
        "Reply 1",
    ]


def test_older_messages_requires_sane_limit(
    tmp_path,
):
    db = tmp_path / "runtime.db"

    store = session.RuntimeConversationStore(db)

    store.save_completed_exchange("One", "A")

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    anchor = companion_session.transcript()[0].message_id

    with pytest.raises(ValueError):
        companion_session.older_messages(
            anchor,
            limit=0,
        )

    with pytest.raises(ValueError):
        companion_session.older_messages(
            anchor,
            limit=500,
        )


def test_restore_exchange_limit_validation():
    with pytest.raises(ValueError):
        session.CompanionSession(
            restore_exchange_limit=0,
        )

    with pytest.raises(ValueError):
        session.CompanionSession(
            restore_exchange_limit=True,
        )


def test_restored_temporal_context_is_offered_once(
    monkeypatch,
    tmp_path,
):
    from datetime import (
        datetime,
        timedelta,
        timezone,
    )

    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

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

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    monkeypatch.setattr(
        session,
        "_utc_now",
        lambda: current,
    )

    observed = []

    def fake_process(
        user_text,
        source="text",
        runtime_store=None,
        include_temporal_context=False,
        current_at=None,
    ):
        observed.append(
            (
                user_text,
                include_temporal_context,
                current_at,
            )
        )

        return make_turn(
            user_text,
            "Reply",
            source=source,
        )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        fake_process,
    )

    companion_session.submit(
        "First restored turn"
    )

    companion_session.submit(
        "Second restored turn"
    )

    assert observed == [
        (
            "First restored turn",
            True,
            current,
        ),
        (
            "Second restored turn",
            False,
            None,
        ),
    ]


def test_memory_command_does_not_consume_restored_temporal_context(
    monkeypatch,
    tmp_path,
):
    from datetime import (
        datetime,
        timedelta,
        timezone,
    )

    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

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

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    monkeypatch.setattr(
        session,
        "_utc_now",
        lambda: current,
    )

    observed = []

    responses = iter(
        (
            make_turn(
                "Forget that.",
                "Okay. I'll forget that.",
                kind="memory_command",
            ),
            make_turn(
                "Now talk to me.",
                "Normal reply",
                kind="conversation",
            ),
            make_turn(
                "And again.",
                "Another reply",
                kind="conversation",
            ),
        )
    )

    def fake_process(
        user_text,
        source="text",
        runtime_store=None,
        include_temporal_context=False,
        current_at=None,
    ):
        observed.append(
            (
                include_temporal_context,
                current_at,
            )
        )

        return next(
            responses
        )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        fake_process,
    )

    companion_session.submit(
        "Forget that."
    )

    companion_session.submit(
        "Now talk to me."
    )

    companion_session.submit(
        "And again."
    )

    assert observed == [
        (
            True,
            current,
        ),
        (
            True,
            current,
        ),
        (
            False,
            None,
        ),
    ]


def test_no_response_consumes_restored_temporal_context(
    monkeypatch,
    tmp_path,
):
    from datetime import (
        datetime,
        timedelta,
        timezone,
    )

    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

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

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    monkeypatch.setattr(
        session,
        "_utc_now",
        lambda: current,
    )

    observed = []

    responses = iter(
        (
            make_turn(
                "First attempt",
                None,
                kind="no_response",
            ),
            make_turn(
                "Second attempt",
                "Reply",
                kind="conversation",
            ),
        )
    )

    def fake_process(
        user_text,
        source="text",
        runtime_store=None,
        include_temporal_context=False,
        current_at=None,
    ):
        observed.append(
            include_temporal_context
        )

        return next(
            responses
        )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        fake_process,
    )

    companion_session.submit(
        "First attempt"
    )

    companion_session.submit(
        "Second attempt"
    )

    assert observed == [
        True,
        False,
    ]


def test_processing_exception_retains_restored_temporal_context(
    monkeypatch,
    tmp_path,
):
    from datetime import (
        datetime,
        timedelta,
        timezone,
    )

    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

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

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    monkeypatch.setattr(
        session,
        "_utc_now",
        lambda: current,
    )

    observed = []
    attempts = 0

    def fake_process(
        user_text,
        source="text",
        runtime_store=None,
        include_temporal_context=False,
        current_at=None,
    ):
        nonlocal attempts

        attempts += 1

        observed.append(
            include_temporal_context
        )

        if attempts == 1:
            raise RuntimeError(
                "simulated inference failure"
            )

        return make_turn(
            user_text,
            "Recovered reply",
            source=source,
        )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        fake_process,
    )

    with pytest.raises(
        RuntimeError,
        match="simulated inference failure",
    ):
        companion_session.submit(
            "Failed restored turn"
        )

    companion_session.submit(
        "Retry restored turn"
    )

    assert observed == [
        True,
        True,
    ]



def test_session_without_prior_conversation_does_not_offer_temporal_context(
    monkeypatch,
    tmp_path,
):
    db = tmp_path / "runtime.db"

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    observed = []

    def fake_process(
        user_text,
        source="text",
        runtime_store=None,
        include_temporal_context=False,
        current_at=None,
    ):
        observed.append(
            (
                include_temporal_context,
                current_at,
            )
        )

        return make_turn(
            user_text,
            "Reply",
            source=source,
        )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        fake_process,
    )

    companion_session.submit(
        "First conversation"
    )

    assert observed == [
        (
            False,
            None,
        )
    ]


def test_empty_input_does_not_consume_restored_temporal_context(
    monkeypatch,
    tmp_path,
):
    from datetime import (
        datetime,
        timedelta,
        timezone,
    )

    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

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

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    monkeypatch.setattr(
        session,
        "_utc_now",
        lambda: current,
    )

    observed = []

    def fake_process(
        user_text,
        source="text",
        runtime_store=None,
        include_temporal_context=False,
        current_at=None,
    ):
        observed.append(
            (
                user_text,
                include_temporal_context,
                current_at,
            )
        )

        if not user_text.strip():
            return make_turn(
                "",
                None,
                source=source,
                kind="empty",
            )

        return make_turn(
            user_text,
            "Reply",
            source=source,
        )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        fake_process,
    )

    first = companion_session.submit(
        "   "
    )

    second = companion_session.submit(
        "Now I'm back."
    )

    assert first.kind == "empty"
    assert second.kind == "conversation"

    assert observed == [
        (
            "   ",
            False,
            None,
        ),
        (
            "Now I'm back.",
            True,
            current,
        ),
    ]


def test_keyboard_interrupt_retains_restored_temporal_context(
    monkeypatch,
    tmp_path,
):
    from datetime import (
        datetime,
        timedelta,
        timezone,
    )

    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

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

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    monkeypatch.setattr(
        session,
        "_utc_now",
        lambda: current,
    )

    observed = []
    attempts = 0

    def fake_process(
        user_text,
        source="text",
        runtime_store=None,
        include_temporal_context=False,
        current_at=None,
    ):
        nonlocal attempts

        attempts += 1

        observed.append(
            (
                include_temporal_context,
                current_at,
            )
        )

        if attempts == 1:
            raise KeyboardInterrupt()

        return make_turn(
            user_text,
            "Recovered reply",
            source=source,
        )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        fake_process,
    )

    with pytest.raises(
        KeyboardInterrupt
    ):
        companion_session.submit(
            "Interrupted restored turn"
        )

    companion_session.submit(
        "Retry restored turn"
    )

    assert observed == [
        (
            True,
            current,
        ),
        (
            True,
            current,
        ),
    ]


def test_message_images_map_uses_durable_links(
    tmp_path,
):
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"

    store = RuntimeConversationStore(
        db
    )

    saved = store.save_completed_exchange(
        "Draw something",
        "Here you go.",
    )

    companion_message_id = next(
        message.message_id
        for message in saved.messages
        if message.role == "companion"
    )

    store.attach_message_image(
        companion_message_id,
        "artifact-1",
    )

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    entries = companion_session.transcript()

    images = companion_session.message_images_map(
        [
            entry.message_id
            for entry in entries
            if entry.message_id is not None
        ]
    )

    assert images == {
        companion_message_id: ("artifact-1",),
    }


def test_message_images_map_without_durable_store():
    companion_session = session.CompanionSession()

    assert companion_session.message_images_map(
        ["msg-1"]
    ) == {}


def test_photo_only_turn_creates_companion_message(
    monkeypatch,
    tmp_path,
):
    # A photo-only turn must create a durable companion message so
    # the rendered image has something to attach to; otherwise the
    # photo is orphaned in the gallery and the turn looks lost.
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"
    RuntimeConversationStore(db)

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        lambda user_text, source="text", runtime_store=None,
        include_temporal_context=False, current_at=None: CompanionTurn(
            user_text=user_text,
            response_text=None,
            source=source,
            kind="photo",
            photo_requests=("selfie photo, close-up",),
        ),
    )

    turn = companion_session.submit("send me a photo")

    assert turn.kind == "photo"

    entries = companion_session.transcript()

    companion_entries = [
        entry
        for entry in entries
        if entry.role == "companion"
    ]

    assert len(companion_entries) == 1
    assert companion_entries[0].text == (
        "[photo: selfie photo, close-up]"
    )
    assert companion_entries[0].kind == "photo"

    # The photo thread can now find a message to attach to.
    assert companion_session.attach_last_image_to_message(
        "artifact-1",
        caption="selfie photo, close-up",
    )

    images = companion_session.message_images_map(
        [
            entry.message_id
            for entry in companion_entries
        ]
    )

    assert images == {
        companion_entries[0].message_id: ("artifact-1",),
    }


def test_photo_only_turn_history_shows_marker_once(
    monkeypatch,
    tmp_path,
):
    # Model-facing history must show the marker exactly once: the
    # photo-only message already stores it verbatim, so the
    # annotation path must not append a second copy.
    from app.context_history import load_context_history
    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    db = tmp_path / "runtime.db"
    store = RuntimeConversationStore(db)

    companion_session = session.CompanionSession(
        runtime_db=db
    )

    monkeypatch.setattr(
        session,
        "process_companion_turn",
        lambda user_text, source="text", runtime_store=None,
        include_temporal_context=False, current_at=None: CompanionTurn(
            user_text=user_text,
            response_text=None,
            source=source,
            kind="photo",
            photo_requests=("selfie photo, close-up",),
        ),
    )

    companion_session.submit("send me a photo")

    # Attach the image so the caption provenance exists.
    companion_session.attach_last_image_to_message(
        "artifact-1",
        caption="selfie photo, close-up",
    )

    history = load_context_history(store)

    assert len(history) == 1

    assistant_content = history[0].messages[1].content

    assert assistant_content.count("[photo:") == 1
    assert assistant_content == (
        "[photo: selfie photo, close-up]"
    )
