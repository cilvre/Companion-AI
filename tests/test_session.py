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
            "One sentence mode enabled.",
            source=source,
            kind="conversation_command",
        ),
    )

    companion_session.submit(
        "one sentence mode",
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
        lambda user_text, source="text": make_turn(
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

    # New-turn persistence is intentionally the next integration
    # slice. Presentation cursor identity must already remain
    # independent of durable runtime identity.
    assert [
        entry.message_id
        for entry in entries[2:]
    ] == [
        None,
        None,
    ]

    assert [
        entry.exchange_id
        for entry in entries[2:]
    ] == [
        None,
        None,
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
