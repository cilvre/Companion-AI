import sqlite3

from app.memory_pending import (
    get_pending_memory_records,
    get_pending_memory_review_records,
)
from app.memory_storage import init_memory


def create_memory_db(path):
    init_memory(path)

    conn = sqlite3.connect(path)

    try:
        # The test environment may already have initialized this
        # database. Start each case from a controlled empty state.
        conn.execute(
            "DELETE FROM companion_memories"
        )
        conn.execute(
            "DELETE FROM shared_memories"
        )

        conn.execute(
            """
            INSERT INTO companion_memories
                (
                    category,
                    key,
                    value,
                    status,
                    created_at
                )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "preference",
                "quiet_evenings",
                "Enjoys quiet evenings.",
                "PENDING",
                "2026-09-15 20:00:00",
            ),
        )

        conn.execute(
            """
            INSERT INTO shared_memories
                (
                    category,
                    key,
                    value,
                    status,
                    created_at
                )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "event",
                "conversation",
                "Had a long conversation.",
                "PENDING",
                "2026-09-15 21:00:00",
            ),
        )

        conn.execute(
            """
            INSERT INTO companion_memories
                (
                    category,
                    key,
                    value,
                    status,
                    created_at
                )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "identity",
                "approved_example",
                "Already approved.",
                "APPROVED",
                "2026-09-15 22:00:00",
            ),
        )

        conn.commit()

    finally:
        conn.close()


def test_review_records_include_metadata(
    tmp_path,
):
    memory_db = tmp_path / "memory.db"
    create_memory_db(memory_db)

    rows = get_pending_memory_review_records(
        memory_db
    )

    assert len(rows) == 2

    assert rows[0]["source"] == "shared"
    assert isinstance(rows[0]["memory_id"], int)
    assert rows[0]["category"] == "event"
    assert rows[0]["key"] == "conversation"
    assert (
        rows[0]["value"]
        == "Had a long conversation."
    )
    assert (
        rows[0]["created_at"]
        == "2026-09-15 21:00:00"
    )

    assert rows[1]["source"] == "companion"
    assert isinstance(rows[1]["memory_id"], int)
    assert rows[1]["category"] == "preference"
    assert rows[1]["key"] == "quiet_evenings"
    assert (
        rows[1]["value"]
        == "Enjoys quiet evenings."
    )
    assert (
        rows[1]["created_at"]
        == "2026-09-15 20:00:00"
    )


def test_legacy_pending_shape_is_preserved(
    tmp_path,
):
    memory_db = tmp_path / "memory.db"
    create_memory_db(memory_db)

    rows = get_pending_memory_records(
        memory_db
    )

    assert len(rows) == 2

    assert rows[0][0] == "shared"
    assert isinstance(rows[0][1], int)
    assert rows[0][2:] == (
        "event",
        "conversation",
        "Had a long conversation.",
    )

    assert rows[1][0] == "companion"
    assert isinstance(rows[1][1], int)
    assert rows[1][2:] == (
        "preference",
        "quiet_evenings",
        "Enjoys quiet evenings.",
    )


def test_approved_records_are_not_reviewable(
    tmp_path,
):
    memory_db = tmp_path / "memory.db"
    create_memory_db(memory_db)

    rows = get_pending_memory_review_records(
        memory_db
    )

    assert all(
        row["key"] != "approved_example"
        for row in rows
    )
