import sqlite3
from unittest.mock import patch

from app.memory import (
    approve_memory,
    get_pending_memory_records,
    process_memory_command,
    reject_memory,
    save_user_memory,
    save_shared_memory,
    save_companion_memory,
    init_memory,
)


def make_db(tmp_path):
    db = str(tmp_path / "memory.db")

    with patch("app.memory.MEMORY_DB", db):
        init_memory()

    return db


def test_shared_preference_is_not_misrouted_to_ava(tmp_path):
    db = make_db(tmp_path)

    with patch("app.memory.MEMORY_DB", db):
        save_shared_memory(
            "preference",
            "movie_choice",
            "We chose the same movie.",
            status="PENDING",
        )

        assert approve_memory(
            "preference",
            "movie_choice",
            "We chose the same movie.",
        )

    conn = sqlite3.connect(db)

    shared = conn.execute(
        """
        SELECT status
        FROM shared_memories
        WHERE category = ?
          AND key = ?
        """,
        ("preference", "movie_choice"),
    ).fetchone()

    ava = conn.execute(
        """
        SELECT status
        FROM companion_memories
        WHERE category = ?
          AND key = ?
        """,
        ("preference", "movie_choice"),
    ).fetchone()

    conn.close()

    assert shared == ("APPROVED",)
    assert ava is None


def test_unknown_ava_category_uses_actual_source(tmp_path):
    db = make_db(tmp_path)

    with patch("app.memory.MEMORY_DB", db):
        save_companion_memory(
            "background",
            "childhood_home",
            "Ava grew up near the coast.",
            status="PENDING",
        )

        assert approve_memory(
            "background",
            "childhood_home",
            "Ava grew up near the coast.",
        )

    conn = sqlite3.connect(db)

    row = conn.execute(
        """
        SELECT status
        FROM companion_memories
        WHERE category = ?
          AND key = ?
        """,
        ("background", "childhood_home"),
    ).fetchone()

    conn.close()

    assert row == ("APPROVED",)


def test_ambiguous_untyped_approval_fails(tmp_path):
    db = make_db(tmp_path)

    args = (
        "preference",
        "same_key",
        "Same pending value.",
    )

    with patch("app.memory.MEMORY_DB", db):
        save_companion_memory(*args, status="PENDING")
        save_shared_memory(*args, status="PENDING")

        assert approve_memory(*args) is False

        pending = get_pending_memory_records()

    assert len(pending) == 2
    assert {row[0] for row in pending} == {
        "companion",
        "shared",
    }


def test_typed_rejection_deletes_only_selected_source(tmp_path):
    db = make_db(tmp_path)

    args = (
        "preference",
        "same_key",
        "Same pending value.",
    )

    with patch("app.memory.MEMORY_DB", db):
        save_companion_memory(*args, status="PENDING")
        save_shared_memory(*args, status="PENDING")

        pending = get_pending_memory_records()

        shared = next(
            row
            for row in pending
            if row[0] == "shared"
        )

        (
            source,
            memory_id,
            category,
            key,
            value,
        ) = shared

        assert reject_memory(
            category,
            key,
            value,
            source=source,
            memory_id=memory_id,
        )

        remaining = get_pending_memory_records()

    assert len(remaining) == 1
    assert remaining[0][0] == "companion"


def test_forget_requires_exact_normalized_key(tmp_path):
    db = make_db(tmp_path)

    with patch("app.memory.MEMORY_DB", db):
        save_user_memory(
            "preference",
            "color",
            "blue",
        )

        assert (
            process_memory_command(
                "forget my color preference"
            )
            is False
        )

        conn = sqlite3.connect(db)
        row = conn.execute(
            """
            SELECT value
            FROM user_memories
            WHERE category = ?
              AND key = ?
            """,
            ("preference", "color"),
        ).fetchone()
        conn.close()

    assert row == ("blue",)


def test_existing_favorite_food_forget_still_works(tmp_path):
    db = make_db(tmp_path)

    with patch("app.memory.MEMORY_DB", db):
        save_user_memory(
            "preference",
            "favorite_food",
            "pizza",
        )

        assert process_memory_command(
            "forget my favorite food"
        )

        conn = sqlite3.connect(db)
        row = conn.execute(
            """
            SELECT value
            FROM user_memories
            WHERE category = ?
              AND key = ?
            """,
            ("preference", "favorite_food"),
        ).fetchone()
        conn.close()

    assert row is None
