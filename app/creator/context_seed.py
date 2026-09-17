from dataclasses import dataclass

from app.companion_creation import (
    SeedMemory,
)
from app.creator.draft import (
    StartingContextBlueprint,
)


STARTING_CONTEXT_CATEGORY = "starting_context"
RELATIONSHIP_STATE_CATEGORY = "relationship_state"
SHARED_HISTORY_CATEGORY = "shared_history"
SHARED_CONTEXT_CATEGORY = "shared_context"


@dataclass(frozen=True)
class StartingContextSeedMemories:
    """
    Persistence-ready seed memories derived only from Starting Context.

    Persona, presentation, synthesized prose, and runtime prompt
    material cannot enter through this boundary.
    """

    user_memories: tuple[SeedMemory, ...] = ()
    companion_memories: tuple[SeedMemory, ...] = ()
    shared_memories: tuple[SeedMemory, ...] = ()

    def __post_init__(self):
        for field_name in (
            "user_memories",
            "companion_memories",
            "shared_memories",
        ):
            values = tuple(
                getattr(
                    self,
                    field_name,
                )
            )

            if not all(
                isinstance(
                    value,
                    SeedMemory,
                )
                for value in values
            ):
                raise TypeError(
                    f"{field_name} must contain "
                    "SeedMemory records"
                )

            object.__setattr__(
                self,
                field_name,
                values,
            )


def _numbered_memories(
    values,
    *,
    category,
    key_prefix,
):
    return tuple(
        SeedMemory(
            category=category,
            key=(
                f"{key_prefix}_{index:03d}"
            ),
            value=value,
        )
        for index, value in enumerate(
            values,
            start=1,
        )
    )


def starting_context_to_seed_memories(
    context,
):
    """
    Convert explicit author-supplied Starting Context into approved
    creation-time memory records.

    Each authored text block remains intact. This layer does not try
    to infer, split, summarize, rewrite, or enrich factual content.
    """

    if not isinstance(
        context,
        StartingContextBlueprint,
    ):
        raise TypeError(
            "context must be a StartingContextBlueprint"
        )

    user_memories = _numbered_memories(
        context.user_facts,
        category=STARTING_CONTEXT_CATEGORY,
        key_prefix="user_fact",
    )

    companion_memories = _numbered_memories(
        context.companion_facts,
        category=STARTING_CONTEXT_CATEGORY,
        key_prefix="companion_fact",
    )

    shared_memories = (
        SeedMemory(
            category=RELATIONSHIP_STATE_CATEGORY,
            key="starting_state",
            value=context.relationship_state,
        ),
        *_numbered_memories(
            context.shared_history,
            category=SHARED_HISTORY_CATEGORY,
            key_prefix="history",
        ),
        *_numbered_memories(
            context.shared_context,
            category=SHARED_CONTEXT_CATEGORY,
            key_prefix="context",
        ),
    )

    return StartingContextSeedMemories(
        user_memories=user_memories,
        companion_memories=companion_memories,
        shared_memories=shared_memories,
    )
