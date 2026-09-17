from app.memory_shared import (
    SHARED_CONTEXT_CATEGORIES,
    get_shared_context,
    get_shared_history,
    get_shared_memories,
    save_shared_memory,
)
from app.memory_storage import (
    init_memory,
)


def memory_db(
    tmp_path,
):
    path = (
        tmp_path
        / "memory.db"
    )

    init_memory(
        path
    )

    return path


def test_shared_memory_generic_view_still_returns_every_domain(
    tmp_path,
):
    db = memory_db(
        tmp_path
    )

    save_shared_memory(
        db,
        "event",
        "museum_visit",
        "They visited a museum together.",
    )

    save_shared_memory(
        db,
        "relationship_state",
        "starting_state",
        "They are already familiar.",
    )

    save_shared_memory(
        db,
        "shared_context",
        "current_1",
        "They are reading the same novel.",
    )

    rows = get_shared_memories(
        db
    )

    assert len(rows) == 3


def test_explicit_context_categories_are_not_shared_history(
    tmp_path,
):
    db = memory_db(
        tmp_path
    )

    save_shared_memory(
        db,
        "event",
        "museum_visit",
        "They visited a museum together.",
    )

    save_shared_memory(
        db,
        "relationship_state",
        "starting_state",
        "They are already familiar.",
    )

    save_shared_memory(
        db,
        "shared_context",
        "current_1",
        "They are reading the same novel.",
    )

    assert get_shared_history(
        db
    ) == [
        (
            "event",
            "museum_visit",
            "They visited a museum together.",
        ),
    ]

    assert get_shared_context(
        db
    ) == [
        (
            "relationship_state",
            "starting_state",
            "They are already familiar.",
        ),
        (
            "shared_context",
            "current_1",
            "They are reading the same novel.",
        ),
    ]


def test_unknown_legacy_category_remains_history(
    tmp_path,
):
    db = memory_db(
        tmp_path
    )

    save_shared_memory(
        db,
        "legacy_category",
        "legacy_1",
        "An existing shared record.",
    )

    assert get_shared_history(
        db
    ) == [
        (
            "legacy_category",
            "legacy_1",
            "An existing shared record.",
        ),
    ]

    assert get_shared_context(
        db
    ) == []


def test_context_category_contract_is_explicit():
    assert SHARED_CONTEXT_CATEGORIES == {
        "relationship_state",
        "shared_context",
    }
