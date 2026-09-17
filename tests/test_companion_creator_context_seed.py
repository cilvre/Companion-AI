import pytest

from app.companion_creation import (
    SeedMemory,
)
from app.creator.context_seed import (
    RELATIONSHIP_STATE_CATEGORY,
    SHARED_CONTEXT_CATEGORY,
    SHARED_HISTORY_CATEGORY,
    STARTING_CONTEXT_CATEGORY,
    StartingContextSeedMemories,
    starting_context_to_seed_memories,
)
from app.creator.draft import (
    StartingContextBlueprint,
)
from app.memory_shared import (
    SHARED_CONTEXT_CATEGORIES,
)


def context():
    return StartingContextBlueprint(
        relationship_state="They are already familiar.",
        user_facts=(
            "The user works nights.",
            "The user prefers direct answers.",
        ),
        companion_facts=(
            "Rowan grew up near the coast.",
            "Rowan keeps a handwritten journal.",
        ),
        shared_history=(
            "They previously discussed Ursula Le Guin.",
            "They once disagreed about an ending.",
        ),
        shared_context=(
            "They are currently reading the same novel.",
            "They are planning to discuss chapter six.",
        ),
    )


def test_context_maps_user_facts_only_to_user_memories():
    result = starting_context_to_seed_memories(
        context()
    )

    assert result.user_memories == (
        SeedMemory(
            category=STARTING_CONTEXT_CATEGORY,
            key="user_fact_001",
            value="The user works nights.",
        ),
        SeedMemory(
            category=STARTING_CONTEXT_CATEGORY,
            key="user_fact_002",
            value="The user prefers direct answers.",
        ),
    )


def test_context_maps_companion_facts_only_to_companion_memories():
    result = starting_context_to_seed_memories(
        context()
    )

    assert result.companion_memories == (
        SeedMemory(
            category=STARTING_CONTEXT_CATEGORY,
            key="companion_fact_001",
            value="Rowan grew up near the coast.",
        ),
        SeedMemory(
            category=STARTING_CONTEXT_CATEGORY,
            key="companion_fact_002",
            value="Rowan keeps a handwritten journal.",
        ),
    )


def test_relationship_state_is_shared_context_not_history():
    result = starting_context_to_seed_memories(
        context()
    )

    relationship = result.shared_memories[0]

    assert relationship == SeedMemory(
        category=RELATIONSHIP_STATE_CATEGORY,
        key="starting_state",
        value="They are already familiar.",
    )

    assert (
        relationship.category
        in SHARED_CONTEXT_CATEGORIES
    )


def test_shared_history_has_explicit_history_category():
    result = starting_context_to_seed_memories(
        context()
    )

    history = tuple(
        memory
        for memory in result.shared_memories
        if (
            memory.category
            == SHARED_HISTORY_CATEGORY
        )
    )

    assert history == (
        SeedMemory(
            category=SHARED_HISTORY_CATEGORY,
            key="history_001",
            value=(
                "They previously discussed "
                "Ursula Le Guin."
            ),
        ),
        SeedMemory(
            category=SHARED_HISTORY_CATEGORY,
            key="history_002",
            value=(
                "They once disagreed about an ending."
            ),
        ),
    )


def test_shared_context_has_explicit_context_category():
    result = starting_context_to_seed_memories(
        context()
    )

    current = tuple(
        memory
        for memory in result.shared_memories
        if (
            memory.category
            == SHARED_CONTEXT_CATEGORY
        )
    )

    assert current == (
        SeedMemory(
            category=SHARED_CONTEXT_CATEGORY,
            key="context_001",
            value=(
                "They are currently reading "
                "the same novel."
            ),
        ),
        SeedMemory(
            category=SHARED_CONTEXT_CATEGORY,
            key="context_002",
            value=(
                "They are planning to discuss "
                "chapter six."
            ),
        ),
    )

    assert (
        SHARED_CONTEXT_CATEGORY
        in SHARED_CONTEXT_CATEGORIES
    )


def test_history_category_is_not_classified_as_current_context():
    assert (
        SHARED_HISTORY_CATEGORY
        not in SHARED_CONTEXT_CATEGORIES
    )


def test_first_meeting_does_not_create_history():
    value = StartingContextBlueprint(
        relationship_state=(
            "This is the first meeting"
        ),
    )

    result = starting_context_to_seed_memories(
        value
    )

    assert result.shared_memories == (
        SeedMemory(
            category=RELATIONSHIP_STATE_CATEGORY,
            key="starting_state",
            value="This is the first meeting",
        ),
    )

    assert not any(
        memory.category
        == SHARED_HISTORY_CATEGORY
        for memory in result.shared_memories
    )


def test_empty_optional_context_creates_only_relationship_state():
    value = StartingContextBlueprint(
        relationship_state="Newly acquainted",
    )

    result = starting_context_to_seed_memories(
        value
    )

    assert result.user_memories == ()
    assert result.companion_memories == ()

    assert result.shared_memories == (
        SeedMemory(
            category=RELATIONSHIP_STATE_CATEGORY,
            key="starting_state",
            value="Newly acquainted",
        ),
    )


def test_authored_text_blocks_are_preserved_intact():
    authored = (
        "The user lives near the coast and usually "
        "works late, but keeps mornings quiet."
    )

    value = StartingContextBlueprint(
        relationship_state="Familiar",
        user_facts=(
            authored,
        ),
    )

    result = starting_context_to_seed_memories(
        value
    )

    assert (
        result.user_memories[0].value
        == authored
    )

    assert len(
        result.user_memories
    ) == 1


def test_keys_are_stable_and_deterministic():
    first = starting_context_to_seed_memories(
        context()
    )

    second = starting_context_to_seed_memories(
        context()
    )

    assert first == second

    assert [
        memory.key
        for memory in first.user_memories
    ] == [
        "user_fact_001",
        "user_fact_002",
    ]

    assert [
        memory.key
        for memory in first.companion_memories
    ] == [
        "companion_fact_001",
        "companion_fact_002",
    ]


def test_converter_accepts_only_starting_context():
    with pytest.raises(
        TypeError,
        match="StartingContextBlueprint",
    ):
        starting_context_to_seed_memories(
            {
                "user_facts": (
                    "This must not be accepted.",
                )
            }
        )


def test_seed_group_rejects_unstructured_records():
    with pytest.raises(
        TypeError,
        match="SeedMemory",
    ):
        StartingContextSeedMemories(
            user_memories=(
                {
                    "value": "Not structured",
                },
            ),
        )
