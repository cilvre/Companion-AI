import json
import sqlite3

from app.memory_companion import (
    save_companion_memory as save_companion_memory_db,
)
from app.memory_extraction import extract_memories
from app.memory_pending import (
    get_pending_memory_review_records,
)
from app.memory_shared import (
    save_shared_memory as save_shared_memory_db,
)
from app.memory_storage import init_memory


class FakeResponse:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        return None

    def json(self):
        return {
            "choices": [
                {
                    "message": {
                        "content": self.content,
                    },
                },
            ],
        }


def test_init_memory_adds_provenance_columns(
    tmp_path,
):
    memory_db = tmp_path / "legacy-memory.db"

    # This test constructs a pre-provenance database
    # explicitly, so guarantee that no fixture or prior
    # initialization has already created the file.
    memory_db.unlink(missing_ok=True)

    conn = sqlite3.connect(memory_db)

    conn.executescript(
        """
        CREATE TABLE companion_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            status TEXT DEFAULT 'APPROVED',
            created_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE shared_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            status TEXT DEFAULT 'APPROVED',
            created_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP
                DEFAULT CURRENT_TIMESTAMP
        );

        INSERT INTO companion_memories
            (category, key, value, status)
        VALUES
            ('preference', 'tea', 'Likes tea.', 'PENDING');

        INSERT INTO shared_memories
            (category, key, value, status)
        VALUES
            ('event', 'walk', 'Took a walk.', 'PENDING');
        """
    )

    conn.commit()
    conn.close()

    init_memory(memory_db)

    conn = sqlite3.connect(memory_db)

    try:
        for table in (
            "companion_memories",
            "shared_memories",
        ):
            columns = {
                row[1]
                for row in conn.execute(
                    f'PRAGMA table_info("{table}")'
                )
            }

            assert "evidence_user_text" in columns
            assert "evidence_companion_text" in columns

        companion_row = conn.execute(
            """
            SELECT
                status,
                evidence_user_text,
                evidence_companion_text
            FROM companion_memories
            WHERE key = 'tea'
            """
        ).fetchone()

        shared_row = conn.execute(
            """
            SELECT
                status,
                evidence_user_text,
                evidence_companion_text
            FROM shared_memories
            WHERE key = 'walk'
            """
        ).fetchone()

        assert companion_row == (
            "PENDING",
            None,
            None,
        )

        assert shared_row == (
            "PENDING",
            None,
            None,
        )

    finally:
        conn.close()


def test_extracted_pending_memories_store_provenance(
    tmp_path,
):
    memory_db = tmp_path / "memory.db"
    init_memory(memory_db)

    user_text = (
        "You really do prefer tea, and yesterday "
        "we finished the interface together."
    )

    companion_response = (
        "Yes, tea suits me, and finishing that "
        "interface together felt meaningful."
    )

    extracted = [
        {
            "category": "preference",
            "key": "drink",
            "value": "Prefers tea.",
        },
        {
            "category": "event",
            "key": "interface_finished",
            "value": (
                "The companion and user finished "
                "the interface together."
            ),
        },
    ]

    def fake_post(
        _url,
        json=None,
        timeout=None,
    ):
        return FakeResponse(
            json_module.dumps(extracted)
        )

    def save_companion(
        category,
        key,
        value,
        status="APPROVED",
        evidence_user_text=None,
        evidence_companion_text=None,
    ):
        save_companion_memory_db(
            memory_db,
            category,
            key,
            value,
            status,
            evidence_user_text=evidence_user_text,
            evidence_companion_text=(
                evidence_companion_text
            ),
        )

    def save_shared(
        category,
        key,
        value,
        status="APPROVED",
        evidence_user_text=None,
        evidence_companion_text=None,
    ):
        save_shared_memory_db(
            memory_db,
            category,
            key,
            value,
            status,
            evidence_user_text=evidence_user_text,
            evidence_companion_text=(
                evidence_companion_text
            ),
        )

    extract_memories(
        user_text,
        companion_response,
        "Test Companion",
        memory_db,
        "http://example.invalid",
        "test-model",
        save_companion,
        save_shared,
        fake_post,
    )

    rows = get_pending_memory_review_records(
        memory_db
    )

    assert len(rows) == 2

    assert {
        row["source"]
        for row in rows
    } == {
        "companion",
        "shared",
    }

    for row in rows:
        assert row["evidence_user_text"] == user_text
        assert (
            row["evidence_companion_text"]
            == companion_response
        )


# Keep the fake HTTP parameter named `json` because that is
# how requests.post is invoked, while retaining access to
# the JSON module for response construction.
json_module = json
