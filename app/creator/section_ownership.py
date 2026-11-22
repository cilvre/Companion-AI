"""Explicit creator ownership and synthesis dependencies, without session state.

Stage dependencies identify possible effects. Path dependencies identify the
actual effects once changed bindings are known. These rules do not perform
mapping, generation, navigation, or invalidation themselves.
"""

from enum import Enum
from types import MappingProxyType


class SynthesisOutput(str, Enum):
    IDENTITY = "identity"
    PERSONALITY = "personality"
    CONVERSATION = "conversation"
    RELATIONSHIP = "relationship"
    INNER_LIFE = "inner_life"
    PRESENTATION = "presentation"


# Every authorized binding is listed literally; prefixes grant no authority.
STAGE_BINDING_PATHS = MappingProxyType({
    "basics": frozenset({
        "persona.identity_summary",
        "persona.identity_notes",
        "persona.temperament.presence_traits",
    }),
    "personality": frozenset({
        "persona.temperament.assertiveness",
        "persona.temperament.confidence",
        "persona.temperament.curiosity",
        "persona.temperament.emotional_expressiveness",
        "persona.temperament.independence",
        "persona.temperament.notes",
        "persona.temperament.optimism",
        "persona.temperament.patience",
        "persona.temperament.playfulness",
        "persona.temperament.spontaneity",
        "persona.temperament.traits",
        "persona.temperament.warmth",
    }),
    "conversation": frozenset({
        "persona.conversation.directness",
        "persona.conversation.emotional_reflection",
        "persona.conversation.formality",
        "persona.conversation.humor_frequency",
        "persona.conversation.initiative",
        "persona.conversation.language_preferences",
        "persona.conversation.question_frequency",
        "persona.conversation.style_notes",
        "persona.conversation.teasing",
        "persona.conversation.verbosity",
    }),
    "relationship": frozenset({
        "persona.relationship.affection",
        "persona.relationship.autonomy",
        "persona.relationship.boundaries",
        "persona.relationship.challenge",
        "persona.relationship.closeness",
        "persona.relationship.guidance",
        "persona.relationship.reassurance",
        "persona.relationship.relational_initiative",
    }),
    "own_life": frozenset({
        "persona.inner_life.interest_themes",
        "persona.inner_life.motivations",
        "persona.inner_life.notes",
        "persona.inner_life.preferences",
        "persona.inner_life.quirks",
        "persona.inner_life.values",
    }),
    "voice_presentation": frozenset({
        "presentation.accent_notes",
        "presentation.notes",
        "presentation.speaking_pace",
        "presentation.vocal_energy",
        "presentation.vocal_presentation",
        "presentation.voice_qualities",
    }),
    "naming": frozenset({
        "identity.display_name",
    }),
    "starting_context": frozenset({
        "context.companion_facts",
        "context.relationship_state",
        "context.shared_context",
        "context.shared_history",
        "context.user_facts",
    }),
})


SYNTHESIS_INPUT_PATHS = MappingProxyType({
    SynthesisOutput.IDENTITY: frozenset({
        "identity.display_name",
        "persona.identity_summary",
        "persona.identity_notes",
    }),
    SynthesisOutput.PERSONALITY: (
        STAGE_BINDING_PATHS["personality"]
        | frozenset({"persona.temperament.presence_traits"})
    ),
    SynthesisOutput.CONVERSATION: STAGE_BINDING_PATHS["conversation"],
    SynthesisOutput.RELATIONSHIP: STAGE_BINDING_PATHS["relationship"],
    SynthesisOutput.INNER_LIFE: STAGE_BINDING_PATHS["own_life"],
    SynthesisOutput.PRESENTATION: STAGE_BINDING_PATHS["voice_presentation"],
})


def _binding_owners():
    owners = {}
    for stage_id, paths in STAGE_BINDING_PATHS.items():
        for path in paths:
            if path in owners:
                raise ValueError(f"Multiple questionnaire owners for {path!r}")
            owners[path] = stage_id
    return MappingProxyType(owners)


BINDING_OWNERS = _binding_owners()

PATH_SYNTHESIS_OUTPUTS = MappingProxyType({
    path: frozenset(
        output for output, inputs in SYNTHESIS_INPUT_PATHS.items()
        if path in inputs
    )
    for path in BINDING_OWNERS
})

STAGE_SYNTHESIS_OUTPUTS = MappingProxyType({
    stage_id: frozenset(
        output for path in paths for output in PATH_SYNTHESIS_OUTPUTS[path]
    )
    for stage_id, paths in STAGE_BINDING_PATHS.items()
})


def binding_owner(path):
    """Return the sole owner; unknown paths fail closed."""
    if not isinstance(path, str):
        raise TypeError("binding path must be a string")
    if path not in BINDING_OWNERS:
        raise ValueError(f"Unknown questionnaire binding path: {path!r}")
    return BINDING_OWNERS[path]


def validate_binding_owner(stage_id, path):
    """Require an explicitly authorized stage/path pair."""
    synthesis_outputs_for_stage(stage_id)
    owner = binding_owner(path)
    if stage_id != owner:
        raise ValueError(
            f"Binding path {path!r} belongs to stage {owner!r}, "
            f"not {stage_id!r}"
        )


def synthesis_outputs_for_path(path):
    """Return exact output dependencies, including an empty set for context."""
    binding_owner(path)
    return PATH_SYNTHESIS_OUTPUTS[path]


def synthesis_outputs_for_stage(stage_id):
    """Return possible output dependencies, not navigation invalidation."""
    if not isinstance(stage_id, str):
        raise TypeError("stage_id must be a string")
    if stage_id not in STAGE_BINDING_PATHS:
        raise ValueError(f"Unknown questionnaire stage: {stage_id!r}")
    return STAGE_SYNTHESIS_OUTPUTS[stage_id]
