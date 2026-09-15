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
        should_speak=(
            kind == "conversation"
            and response_text is not None
        ),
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
