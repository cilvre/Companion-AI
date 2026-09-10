import sqlite3
import os
from app.memory import (
    init_memory, save_memory, get_memories, delete_memory,
    save_ava_memory, get_ava_memories, get_historical_ava_memories,
    save_shared_memory, get_shared_memories,
    delete_ava_memory, delete_shared_memory,
    approve_memory, reject_memory
)
from app.config import MEMORY_DB

TEST_DB = "test_memory.db"

def setup_test_db():
    # Override MEMORY_DB for testing
    import app.config
    app.config.MEMORY_DB = TEST_DB
    if os.path.exists(TEST_DB):
        os.remove(TEST_DB)
    init_memory()

def teardown_test_db():
    if os.path.exists(TEST_DB):
        os.remove(TEST_DB)

def test_user_memory_lifecycle():
    print("Testing User Memory Lifecycle...")
    save_memory("preference", "favorite_color", "blue")
    memories = get_memories()
    assert any(m == ("preference", "favorite_color", "blue") for m in memories)

    # Update
    save_memory("preference", "favorite_color", "red")
    memories = get_memories()
    assert any(m == ("preference", "favorite_color", "red") for m in memories)
    assert not any(m == ("preference", "favorite_color", "blue") for m in memories)

    # Delete
    delete_memory("preference", "favorite_color")
    memories = get_memories()
    assert not any(m[1] == "favorite_color" for m in memories)
    print("User Memory Lifecycle: PASSED")

def test_ava_memory_superseding():
    print("Testing Ava Memory Superseding...")
    # Initial approval
    save_ava_memory("preference", "coffee", "Black", status='APPROVED')
    mems = get_ava_memories()
    assert any(m == ("preference", "coffee", "Black") for m in mems)

    # New approval should supersede
    save_ava_memory("preference", "coffee", "Latte", status='APPROVED')
    mems = get_ava_memories()
    assert any(m == ("preference", "coffee", "Latte") for m in mems)
    assert not any(m == ("preference", "coffee", "Black") for m in mems)

    hist = get_historical_ava_memories()
    assert any(m == ("preference", "coffee", "Black") for m in hist)
    print("Ava Memory Superseding: PASSED")

def test_shared_memory_non_superseding():
    print("Testing Shared Memory Non-Superseding...")
    # First event
    save_shared_memory("event", "first_meeting", "We met in the garden", status='APPROVED')
    # Second event with same key but different value (should not supersede)
    save_shared_memory("event", "first_meeting", "We met in the library", status='APPROVED')

    mems = get_shared_memories()
    # Both should be present because shared memories are additive/historical
    assert any(m == ("event", "first_meeting", "We met in the garden") for m in mems)
    assert any(m == ("event", "first_meeting", "We met in the library") for m in mems)
    print("Shared Memory Non-Superseding: PASSED")

def test_pending_approval_flow():
    print("Testing Pending Approval Flow...")
    # Ava
    save_ava_memory("trait", "bravery", "Very brave", status='PENDING')
    approve_memory("trait", "bravery", "Very brave")
    assert any(m == ("trait", "bravery", "Very brave") for m in get_ava_memories())

    # Shared
    save_shared_memory("project", "ai_test", "Tested the memory", status='PENDING')
    reject_memory("project", "ai_test", "Tested the memory")
    assert not any(m == ("project", "ai_test", "Tested the memory") for m in get_shared_memories())
    print("Pending Approval Flow: PASSED")

def test_explicit_deletion():
    print("Testing Explicit Deletion...")
    save_ava_memory("preference", "tea", "Green", status='APPROVED')
    delete_ava_memory("preference", "tea")
    assert not any(m[1] == "tea" for m in get_ava_memories())

    save_shared_memory("event", "walk", "Walked in rain", status='APPROVED')
    delete_shared_memory("event", "walk")
    assert not any(m[1] == "walk" for m in get_shared_memories())
    print("Explicit Deletion: PASSED")

if __name__ == "__main__":
    setup_test_db()
    try:
        test_user_memory_lifecycle()
        test_ava_memory_superseding()
        test_shared_memory_non_superseding()
        test_pending_approval_flow()
        test_explicit_deletion()
        print("\nALL MEMORY TESTS PASSED!")
    finally:
        teardown_test_db()
