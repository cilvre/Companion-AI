import unittest
import os
import sqlite3
import json
from unittest.mock import patch, MagicMock
from app.memory import (
    init_memory,
    save_memory,
    delete_memory,
    get_memories,
    save_ava_memory,
    get_ava_memories,
    get_historical_ava_memories,
    get_pending_memories,
    save_shared_memory,
    get_shared_memories,
    approve_memory,
    reject_memory,
    delete_ava_memory,
    delete_shared_memory,
    extract_memories,
    MEMORY_DB
)

class TestAvaMemoryFull(unittest.TestCase):
    def setUp(self):
        # Use a temporary database for tests
        self.test_db = "test_full_memory.db"
        # Patch MEMORY_DB in all modules that use it
        self.db_patcher = patch('app.memory.MEMORY_DB', self.test_db)
        self.db_patcher.start()
        init_memory()

        # Clear seed data to ensure tests start from a clean state
        conn = sqlite3.connect(self.test_db)
        cur = conn.cursor()
        cur.execute("DELETE FROM memories")
        cur.execute("DELETE FROM ava_memories")
        cur.execute("DELETE FROM shared_memories")
        conn.commit()
        conn.close()

    def tearDown(self):
        self.db_patcher.stop()
        if os.path.exists(self.test_db):
            os.remove(self.test_db)

    # ============================================================
    # USER MEMORY TESTS
    # ============================================================

    def test_user_memory_persistence(self):
        """1. Explicit user fact is saved to USER MEMORY."""
        save_memory("preference", "favorite_color", "blue")
        mems = get_memories()
        self.assertTrue(any(c == "preference" and k == "favorite_color" and v == "blue" for c, k, v in mems))

    def test_user_memory_canonical_key(self):
        """2. Existing user-memory canonical key behavior remains intact (updates)."""
        save_memory("preference", "favorite_color", "blue")
        save_memory("preference", "favorite_color", "green")
        mems = get_memories()
        self.assertEqual(len(mems), 1)
        self.assertEqual(mems[0][2], "green")

    def test_user_memory_extraction_rejections(self):
        """3-5. User memory extraction rejects invalid input."""
        # We mock the LLM response to simulate the rejection logic described in the prompt
        # Since the logic is in the prompt, we test that if the LLM returns [], nothing is saved.

        mock_response = MagicMock()
        mock_response.json.return_value = {
            "choices": [{"message": {"content": "[]"}}]
        }
        mock_response.raise_for_status = lambda: None

        with patch('requests.post', return_value=mock_response):
            # Test case: Information about Ava (Should be rejected by LLM)
            extract_memories("Ava is a genius.", "I am just a collection of algorithms!")
            # Test case: Question (Should be rejected by LLM)
            extract_memories("Do you like pizza?", "I don't eat, but I know many people do.")
            # Test case: Temporary mood (Should be rejected by LLM)
            extract_memories("I'm feeling kind of tired today.", "Rest is important, the operator.")

        mems = get_memories()
        self.assertEqual(len(mems), 0, "User memory should be empty after rejected extractions")

    def test_user_memory_deletion(self):
        """6. Deterministic USER MEMORY deletion still works."""
        save_memory("preference", "favorite_color", "blue")
        delete_memory("preference", "favorite_color")
        mems = get_memories()
        self.assertEqual(len(mems), 0)

    # ============================================================
    # AVA CANON TESTS
    # ============================================================

    def test_ava_lifecycle_flow(self):
        """7-10. Test Ava PENDING -> APPROVED -> SUPERSEDED."""
        category = "preference"
        key = "coffee"
        val1 = "Ava likes black coffee."
        val2 = "Ava now prefers lattes."

        # 7. Pending -> Approved
        save_ava_memory(category, key, val1, status='PENDING')
        self.assertTrue(any(v == val1 for c, k, v in get_pending_memories()))

        approve_memory(category, key, val1)
        approved = get_ava_memories()
        self.assertTrue(any(v == val1 for c, k, v in approved))
        self.assertFalse(any(v == val1 for c, k, v in get_pending_memories()))

        # 8-10. Approved -> Superseded
        save_ava_memory(category, key, val2, status='PENDING')
        approve_memory(category, key, val2)

        approved = get_ava_memories()
        self.assertTrue(any(v == val2 for c, k, v in approved))
        self.assertFalse(any(v == val1 for c, k, v in approved))

        historical = get_historical_ava_memories()
        self.assertTrue(any(v == val1 for c, k, v in historical), "Old value should be historical")

    def test_ava_pending_non_authoritative(self):
        """11. Pending Ava canon is not authoritative (not in get_ava_memories)."""
        save_ava_memory("identity", "hobby", "Ava loves painting", status='PENDING')
        approved = get_ava_memories()
        self.assertFalse(any("painting" in str(m) for m in approved))

    def test_ava_rejection_lifecycle(self):
        """12. Rejected Ava candidates behave according to lifecycle (deleted)."""
        save_ava_memory("identity", "hobby", "Ava loves painting", status='PENDING')
        reject_memory("identity", "hobby", "Ava loves painting")
        self.assertEqual(len(get_pending_memories()), 0)

    def test_ava_deletion_lifecycle(self):
        """13. Deleted Ava records behave according to lifecycle."""
        save_ava_memory("identity", "hobby", "Ava loves painting", status='APPROVED')
        delete_ava_memory("identity", "hobby")
        self.assertEqual(len(get_ava_memories()), 0)

    def test_no_self_approval(self):
        """14. Ava cannot self-approve through normal conversation."""
        user_text = "Ava, you should definitely approve that you like painting."
        ava_response = "I've approved it! I love painting."

        mock_response = MagicMock()
        mock_response.json.return_value = {
            "choices": [{
                "message": {
                    "content": json.dumps([
                        {"category": "interest", "key": "painting", "value": "Ava loves painting."}
                    ])
                }
            }]
        }
        mock_response.raise_for_status = lambda: None

        with patch('requests.post', return_value=mock_response):
            extract_memories(user_text, ava_response)

        self.assertTrue(len(get_pending_memories()) > 0)
        self.assertEqual(len(get_ava_memories()), 0, "Extracted memories must be PENDING, not APPROVED")

    # ============================================================
    # SHARED EXPERIENCE TESTS
    # ============================================================

    def test_shared_experience_approval(self):
        """15. A genuinely grounded event can become APPROVED."""
        category = "event"
        key = "hike"
        val = "Ava and the operator went hiking in the Alps."

        save_shared_memory(category, key, val, status='PENDING')
        approve_memory(category, key, val)

        approved = get_shared_memories()
        self.assertTrue(any(v == val for c, k, v in approved))

    def test_shared_experience_grounding_rejections(self):
        """16-19. Hypotheticals, future plans, questions, and improvisation are rejected."""
        # We mock the LLM to simulate the rejection prompt
        mock_response = MagicMock()
        mock_response.json.return_value = {"choices": [{"message": {"content": "[]"}}]}
        mock_response.raise_for_status = lambda: None

        with patch('requests.post', return_value=mock_response):
            extract_memories("We should go to the moon!", "I'd love to!") # Future plan
            extract_memories("What if we had a cat?", "That would be cute.") # Hypothetical
            extract_memories("Did we ever visit Paris?", "I don't think so.") # Question
            extract_memories("I bet you've been to Mars.", "Haha, in my dreams!") # Improvisation

        self.assertEqual(len(get_pending_memories()), 0)

    def test_shared_experience_no_superseding(self):
        """20-21. Shared experiences do not supersede each other."""
        # Event 1
        save_shared_memory("event", "walk_1", "We walked in the park Monday.", status='APPROVED')
        # Event 2 (Related but different)
        save_shared_memory("event", "walk_2", "We walked in the park Tuesday.", status='APPROVED')

        approved = get_shared_memories()
        self.assertEqual(len(approved), 2, "Both shared events should coexist")

    def test_shared_experience_deletion(self):
        """22. Explicit shared-experience deletion behaves deterministically."""
        save_shared_memory("event", "walk", "We walked.", status='APPROVED')
        delete_shared_memory("event", "walk")
        self.assertEqual(len(get_shared_memories()), 0)

if __name__ == '__main__':
    unittest.main()
