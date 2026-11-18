"""Milestone 6 increment 2: retained speech artifacts owned by messages."""

import io
import json
import wave
from datetime import datetime, timedelta, timezone

import pytest

from app.runtime_storage import (
    init_runtime_storage,
    link_message_speech,
    list_message_speech,
    list_exchange_message_speech,
    RuntimeStorageError,
)
from app.speech_artifacts import (
    SpeechArtifactError,
    SpeechArtifactStore,
    SpeechProvenance,
)


def wav_bytes(seconds=0.5, rate=24000):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * int(rate * seconds))
    return buffer.getvalue()


def provenance():
    return SpeechProvenance(
        provider_id="qwen",
        model="test-model",
        voice_id="voice-1",
        emotion="warm",
        seed=42,
        generation_seconds=1.5,
    )


# --- store round trip -------------------------------------------------


def test_store_round_trips_bytes_and_record(tmp_path):
    store = SpeechArtifactStore("testcompanion", root=tmp_path)

    record = store.store(data=wav_bytes(), provenance=provenance())

    assert record.byte_size > 0
    assert record.duration_seconds == pytest.approx(0.5)
    assert record.provenance.seed == 42

    loaded = store.load_record(record.artifact_id)
    assert loaded == record

    assert store.read_bytes(record.artifact_id) == wav_bytes()


def test_store_rejects_non_wav(tmp_path):
    store = SpeechArtifactStore("testcompanion", root=tmp_path)

    with pytest.raises(SpeechArtifactError):
        store.store(data=b"not audio", provenance=provenance())


def test_store_rejects_empty(tmp_path):
    store = SpeechArtifactStore("testcompanion", root=tmp_path)

    with pytest.raises(SpeechArtifactError):
        store.store(data=b"", provenance=provenance())


def test_read_bytes_fails_closed_on_tamper(tmp_path):
    store = SpeechArtifactStore("testcompanion", root=tmp_path)
    record = store.store(data=wav_bytes(), provenance=provenance())

    wav_path = tmp_path / f"{record.artifact_id}.wav"
    wav_path.write_bytes(wav_bytes(seconds=0.25))

    with pytest.raises(SpeechArtifactError):
        store.read_bytes(record.artifact_id)


def test_list_artifacts_is_newest_first(tmp_path):
    store = SpeechArtifactStore("testcompanion", root=tmp_path)

    base = datetime.now(timezone.utc)
    first = store.store(
        data=wav_bytes(),
        provenance=provenance(),
        created_at=base,
    )
    second = store.store(
        data=wav_bytes(),
        provenance=provenance(),
        created_at=base + timedelta(seconds=1),
    )

    listed = store.list_artifacts()

    assert [record.artifact_id for record in listed] == [
        second.artifact_id,
        first.artifact_id,
    ]


# --- bounded cap ------------------------------------------------------


def test_enforce_cap_prunes_oldest(tmp_path):
    store = SpeechArtifactStore("testcompanion", root=tmp_path)

    base = datetime.now(timezone.utc)
    ids = [
        store.store(
            data=wav_bytes(),
            provenance=provenance(),
            created_at=base + timedelta(seconds=index),
        ).artifact_id
        for index in range(5)
    ]

    removed = store.enforce_cap(3)

    assert removed == (ids[1], ids[0])
    assert len(store.list_artifacts()) == 3
    # Newest survive; oldest went.
    surviving = {
        record.artifact_id for record in store.list_artifacts()
    }
    assert ids[4] in surviving
    assert ids[0] not in surviving


def test_enforce_cap_zero_disables_pruning(tmp_path):
    store = SpeechArtifactStore("testcompanion", root=tmp_path)

    store.store(data=wav_bytes(), provenance=provenance())

    assert store.enforce_cap(0) == ()
    assert len(store.list_artifacts()) == 1


def test_enforce_cap_rejects_non_integer(tmp_path):
    store = SpeechArtifactStore("testcompanion", root=tmp_path)

    with pytest.raises(SpeechArtifactError):
        store.enforce_cap("many")


# --- crash-safe reconciliation -----------------------------------------


def test_reconcile_removes_orphan_bytes_and_temps(tmp_path):
    store = SpeechArtifactStore("testcompanion", root=tmp_path)
    record = store.store(data=wav_bytes(), provenance=provenance())

    # Crash leftovers: bytes with no record, and a temp file.
    orphan = tmp_path / "orphan-id.wav"
    orphan.write_bytes(wav_bytes())
    leftover_temp = tmp_path / "half-written.wav.tmp"
    leftover_temp.write_bytes(wav_bytes())

    removed = store.reconcile_orphans()

    assert "orphan-id.wav" in removed
    assert "half-written.wav.tmp" in removed
    assert not orphan.exists()
    assert not leftover_temp.exists()
    # The complete artifact is untouched.
    assert store.read_bytes(record.artifact_id) == wav_bytes()


def test_reconcile_is_idempotent(tmp_path):
    store = SpeechArtifactStore("testcompanion", root=tmp_path)

    assert store.reconcile_orphans() == ()
    store.store(data=wav_bytes(), provenance=provenance())
    assert store.reconcile_orphans() == ()
    assert len(store.list_artifacts()) == 1


# --- durable link table ------------------------------------------------


def seed_message(
    db,
    message_id="message-1",
    exchange_id="exchange-1",
    ordinal=0,
):
    import sqlite3

    conn = sqlite3.connect(db)
    try:
        conn.execute(
            """
            INSERT OR IGNORE INTO conversation_exchanges
                (exchange_id, source, kind, state, created_at)
            VALUES (?, 'text', 'conversation', 'completed',
                CURRENT_TIMESTAMP)
            """,
            (exchange_id,),
        )
        conn.execute(
            """
            INSERT INTO conversation_messages
                (message_id, exchange_id, role, text, ordinal,
                 created_at)
            VALUES (?, ?, 'companion', 'hello', ?,
                CURRENT_TIMESTAMP)
            """,
            (
                message_id,
                exchange_id,
                ordinal,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def test_link_and_replace_message_speech(tmp_path):
    db = tmp_path / "runtime.db"
    init_runtime_storage(db)
    seed_message(db)

    link_message_speech(db, "message-1", "artifact-a")
    assert list_message_speech(db, "message-1") == "artifact-a"

    # Regeneration replaces: one message owns at most one artifact.
    link_message_speech(db, "message-1", "artifact-b")
    assert list_message_speech(db, "message-1") == "artifact-b"


def test_speech_link_rejects_unknown_message(tmp_path):
    db = tmp_path / "runtime.db"
    init_runtime_storage(db)

    with pytest.raises(RuntimeStorageError):
        link_message_speech(db, "ghost-message", "artifact-a")


def test_exchange_speech_map(tmp_path):
    db = tmp_path / "runtime.db"
    init_runtime_storage(db)
    seed_message(db, "message-1")
    seed_message(
        db, "message-2", "exchange-1", ordinal=1
    )

    link_message_speech(db, "message-2", "artifact-b")

    mapping = list_exchange_message_speech(db, "exchange-1")

    assert mapping == {"message-2": "artifact-b"}
