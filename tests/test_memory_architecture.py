import unittest
import os
import tempfile
import sqlite3
import json
from app.memory import (
    init_memory,
    save_companion_memory,
    approve_memory,
    reject_memory,
    get_companion_memories,
    get_historical_companion_memories,
    get_pending_memories,
    extract_memories,
    MEMORY_DB
)
from unittest.mock import patch, MagicMock

class TestMemoryArchitecture(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(
            prefix="ava-memory-architecture-"
        )
        self.test_db = os.path.join(
            self.temp_dir.name,
            "memory.db",
        )

        with patch(
            'app.memory.MEMORY_DB',
            self.test_db,
        ):
            init_memory()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_ava_lifecycle(self):
        """Test PENDING -> APPROVED -> SUPERSEDED flow for Ava Canon."""
        category = "preference"
        key = "coffee"
        val1 = "Ava likes black coffee."
        val2 = "Ava now prefers lattes."

        with patch('app.memory.MEMORY_DB', self.test_db):
            # 1. Start as PENDING
            save_companion_memory(category, key, val1, status='PENDING')
            pending = get_pending_memories()
            self.assertTrue(any(v == val1 for c, k, v in pending))

            # 2. Approve the first memory
            approve_memory(category, key, val1)
            approved = get_companion_memories()
            self.assertTrue(any(v == val1 for c, k, v in approved))

            pending = get_pending_memories()
            self.assertFalse(any(v == val1 for c, k, v in pending))

            # 3. Propose a new value (PENDING). Under the auto-save
            # model PENDING is active, and newest-wins per key means
            # the newer proposal is the accepted injected value while
            # the older approved row stays in the database untouched.
            save_companion_memory(category, key, val2, status='PENDING')
            pending = get_pending_memories()
            self.assertTrue(any(v == val2 for c, k, v in pending))

            active = get_companion_memories()
            self.assertTrue(any(v == val2 for c, k, v in active))
            self.assertFalse(any(v == val1 for c, k, v in active))

            # 4. Approve the second memory (should supersede first)
            approve_memory(category, key, val2)
            approved = get_companion_memories()
            self.assertTrue(any(v == val2 for c, k, v in approved))
            self.assertFalse(any(v == val1 for c, k, v in approved))

            # 5. Verify historical preservation
            historical = get_historical_companion_memories()
            self.assertTrue(any(v == val1 for c, k, v in historical))

    def test_shared_experience_lifecycle(self):
        """Test PENDING -> APPROVED flow for Shared Experiences."""
        category = "event"
        key = "first_walk"
        val = "the operator and Ava walked in the park."

        with patch('app.memory.MEMORY_DB', self.test_db):
            # 1. Start as PENDING
            from app.memory import save_shared_memory
            save_shared_memory(category, key, val, status='PENDING')
            pending = get_pending_memories()
            self.assertTrue(any(v == val for c, k, v in pending))

            # 2. Approve
            approve_memory(category, key, val)
            from app.memory import get_shared_memories
            approved = get_shared_memories()
            self.assertTrue(any(v == val for c, k, v in approved))

    def test_no_self_approval(self):
        """Verify that extract_memories only creates PENDING memories."""
        user_text = "I love how you always challenge my ideas, Ava."
        ava_response = "I enjoy it too! It's how we both grow."

        with patch('app.memory.MEMORY_DB', self.test_db):
            # Mocking requests to simulate LLM extraction
            mock_response = MagicMock()
            mock_response.json.return_value = {
                "choices": [{
                    "message": {
                        "content": json.dumps([
                            {"category": "trait", "key": "intellectual_challenge", "value": "Ava enjoys challenging the user's ideas."}
                        ])
                    }
                }]
            }
            mock_response.raise_for_status = lambda: None

            with patch('requests.post', return_value=mock_response):
                extract_memories(user_text, ava_response)

            # Extraction never self-approves: the row lands PENDING
            # (auto-save model: PENDING is active, but the stored
            # status proves the model could not approve itself).
            pending = get_pending_memories()
            self.assertTrue(len(pending) > 0)
            import sqlite3 as _sqlite3
            _conn = _sqlite3.connect(self.test_db)
            _statuses = [
                r[0] for r in _conn.execute(
                    "SELECT status FROM companion_memories"
                )
            ]
            _conn.close()
            self.assertTrue(_statuses)
            self.assertNotIn("APPROVED", _statuses)

            active = get_companion_memories()
            # Auto-save model: the extracted row IS active while it
            # waits in the cleanup queue; the status check above is
            # what proves the model could not self-approve.
            self.assertTrue(
                any("intellectual_challenge" in str(m) for m in active)
            )

    def test_grounding_rejection(self):
        """Verify that hypotheticals and plans are rejected (via mock response simulation)."""
        # We test if the extraction logic handles the LLM's decision to return []
        # since the grounding rules are in the prompt.

        with patch('app.memory.MEMORY_DB', self.test_db):
            mock_response = MagicMock()
            mock_response.json.return_value = {
                "choices": [{
                    "message": {
                        "content": "[]" # LLM correctly followed grounding rules and rejected
                    }
                }]
            }
            mock_response.raise_for_status = lambda: None

            with patch('requests.post', return_value=mock_response):
                extract_memories("We should go to the moon tomorrow!", "That sounds exciting!")

            pending = get_pending_memories()
            self.assertEqual(len(pending), 0)

    def test_reject_memory(self):
        """Test that reject_memory deletes the PENDING record."""
        category = "interest"
        key = "jazz"
        val = "Ava likes jazz."

        with patch('app.memory.MEMORY_DB', self.test_db):
            save_companion_memory(category, key, val, status='PENDING')
            self.assertTrue(len(get_pending_memories()) > 0)

            reject_memory(category, key, val)
            self.assertEqual(len(get_pending_memories()), 0)

if __name__ == '__main__':
    unittest.main()
