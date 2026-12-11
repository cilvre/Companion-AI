import sqlite3
import os
from app.memory import (
    init_memory, save_user_memory, get_user_memories, delete_user_memory,
    save_companion_memory, get_companion_memories, get_historical_companion_memories,
    save_shared_memory, get_shared_memories,
    delete_companion_memory, delete_shared_memory,
    approve_memory, reject_memory
)
def test_user_memory_lifecycle():
    print("Testing User Memory Lifecycle...")
    save_user_memory("preference", "favorite_color", "blue")
    memories = get_user_memories()
    assert any(m == ("preference", "favorite_color", "blue") for m in memories)

    # Update
    save_user_memory("preference", "favorite_color", "red")
    memories = get_user_memories()
    assert any(m == ("preference", "favorite_color", "red") for m in memories)
    assert not any(m == ("preference", "favorite_color", "blue") for m in memories)

    # Delete
    delete_user_memory("preference", "favorite_color")
    memories = get_user_memories()
    assert not any(m[1] == "favorite_color" for m in memories)
    print("User Memory Lifecycle: PASSED")

def test_ava_memory_superseding():
    print("Testing Ava Memory Superseding...")
    # Initial approval
    save_companion_memory("preference", "coffee", "Black", status='APPROVED')
    mems = get_companion_memories()
    assert any(m == ("preference", "coffee", "Black") for m in mems)

    # New approval should supersede
    save_companion_memory("preference", "coffee", "Latte", status='APPROVED')
    mems = get_companion_memories()
    assert any(m == ("preference", "coffee", "Latte") for m in mems)
    assert not any(m == ("preference", "coffee", "Black") for m in mems)

    hist = get_historical_companion_memories()
    assert any(m == ("preference", "coffee", "Black") for m in hist)
    print("Ava Memory Superseding: PASSED")

def test_shared_memory_newest_wins():
    print("Testing Shared Memory Newest-Wins...")
    # First event
    save_shared_memory("event", "first_meeting", "We met in the garden", status='APPROVED')
    # Second record with same key but different value competes with it
    save_shared_memory("event", "first_meeting", "We met in the library", status='APPROVED')

    mems = get_shared_memories()
    # Newest-wins per (category, key): only the newest is injected.
    # The older row stays in the database (never deleted) and becomes
    # the accepted value again if the newer one is rejected.
    assert any(m == ("event", "first_meeting", "We met in the library") for m in mems)
    assert not any(m == ("event", "first_meeting", "We met in the garden") for m in mems)
    print("Shared Memory Newest-Wins: PASSED")

def test_pending_approval_flow():
    print("Testing Pending Approval Flow...")
    # Ava
    save_companion_memory("trait", "bravery", "Very brave", status='PENDING')
    approve_memory("trait", "bravery", "Very brave")
    assert any(m == ("trait", "bravery", "Very brave") for m in get_companion_memories())

    # Shared
    save_shared_memory("project", "ai_test", "Tested the memory", status='PENDING')
    reject_memory("project", "ai_test", "Tested the memory")
    assert not any(m == ("project", "ai_test", "Tested the memory") for m in get_shared_memories())
    print("Pending Approval Flow: PASSED")

def test_explicit_deletion():
    print("Testing Explicit Deletion...")
    save_companion_memory("preference", "tea", "Green", status='APPROVED')
    delete_companion_memory("preference", "tea")
    assert not any(m[1] == "tea" for m in get_companion_memories())

    save_shared_memory("event", "walk", "Walked in rain", status='APPROVED')
    delete_shared_memory("event", "walk")
    assert not any(m[1] == "walk" for m in get_shared_memories())
    print("Explicit Deletion: PASSED")

if __name__ == "__main__":
    import tempfile
    import app.memory as memory_module

    with tempfile.TemporaryDirectory(
        prefix="ava-memory-test-"
    ) as temp_dir:
        memory_module.MEMORY_DB = os.path.join(
            temp_dir,
            "memory.db",
        )

        init_memory()

        test_user_memory_lifecycle()
        test_ava_memory_superseding()
        test_shared_memory_non_superseding()
        test_pending_approval_flow()
        test_explicit_deletion()

        print("\nALL MEMORY TESTS PASSED!")
