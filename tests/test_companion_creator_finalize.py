import pytest

from app.companion_creation import (
    SeedMemory,
)
from app.creator.draft import (
    CompanionCreationDraft,
    PresentationBlueprint,
    StartingContextBlueprint,
)
from app.creator.finalize import (
    derive_companion_id,
    finalize_creation_review,
)
from app.creator.persona import (
    PersonaBlueprint,
    PersonaLevel,
)
from app.creator.review import (
    CompanionCreationReview,
)
from app.creator.synthesis import (
    PersonaSynthesisResult,
)
from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
)
from app.creator.voice_resolution import (
    CreatorVoiceSetupResolution,
)
from app.creator.voice_delivery import (
    CreatorVoiceDeliveryState,
)
from app.prompt_template import (
    missing_prompt_markers,
)


def draft(
    *,
    relationship_state="Familiar",
):
    return CompanionCreationDraft(
        display_name="Rowan Vale",
        persona=PersonaBlueprint(
            identity_summary=(
                "A thoughtful and independent person."
            ),
        ),
        presentation=PresentationBlueprint(
            vocal_presentation="feminine",
            voice_qualities=(
                "Warm",
                "Grounded",
            ),
            vocal_energy=PersonaLevel.BALANCED,
            speaking_pace="Measured",
        ),
        context=StartingContextBlueprint(
            relationship_state=relationship_state,
            user_facts=(
                "The user works nights.",
            ),
            companion_facts=(
                "Rowan grew up near the coast.",
            ),
            shared_history=(
                "They previously discussed books.",
            ),
            shared_context=(
                "They are reading the same novel.",
            ),
        ),
    )


def synthesis():
    return PersonaSynthesisResult(
        identity=(
            "Rowan is thoughtful and independent."
        ),
        personality=(
            "They are warm without surrendering "
            "their own judgment."
        ),
        conversation=(
            "They speak deliberately and leave "
            "room for silence."
        ),
        relationship=(
            "They allow closeness while preserving "
            "mutual autonomy."
        ),
        inner_life=(
            "Curiosity and reflection give their "
            "inner life momentum."
        ),
        presentation=(
            "Their spoken presence is warm, grounded, "
            "and understated."
        ),
    )


def canonical_voice_identity():
    return CanonicalVoiceIdentity(
        canonical_voice_id=(
            "canonical-rowan-voice"
        ),
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )


def ready_voice_delivery():
    return (
        CreatorVoiceDeliveryState
        .provisioned(
            "qwen",
            "runtime-rowan-001",
            operation_id=(
                "operation-rowan-001"
            ),
            attempt_number=1,
        )
    )


def review_with_voice(
    *,
    creation_draft=None,
):
    return CompanionCreationReview(
        draft=(
            creation_draft
            or draft()
        ),
        synthesis=synthesis(),
    )


def finalize_with_ready_delivery(
    review,
    **kwargs,
):
    """Finalize through the canonical accepted-voice path."""

    return finalize_creation_review(
        review,
        voice_resolution=(
            CreatorVoiceSetupResolution
            .accepted(
                canonical_voice_identity()
            )
        ),
        voice_delivery_state=(
            ready_voice_delivery()
        ),
        **kwargs,
    )


def test_canonical_resolution_finalizes_with_ready_runtime_delivery():
    voice = canonical_voice_identity()

    review = CompanionCreationReview(
        draft=draft(),
        synthesis=synthesis(),
    )

    seed = finalize_creation_review(
        review,
        voice_resolution=(
            CreatorVoiceSetupResolution
            .accepted(
                voice
            )
        ),
        voice_delivery_state=(
            ready_voice_delivery()
        ),
    )

    assert (
        seed.canonical_voice
        == voice
    )

    assert (
        seed.voice_disposition
        is None
    )

    assert (
        seed.voice_provider
        == "qwen"
    )

    assert (
        seed.voice_name
        == "runtime-rowan-001"
    )

    assert (
        seed.voice_name
        != voice.canonical_voice_id
    )

def test_canonical_resolution_rejects_missing_runtime_delivery():
    review = CompanionCreationReview(
        draft=draft(),
        synthesis=synthesis(),
    )

    with pytest.raises(
        ValueError,
        match="requires ready runtime voice delivery",
    ):
        finalize_creation_review(
            review,
            voice_resolution=(
                CreatorVoiceSetupResolution
                .accepted(
                    canonical_voice_identity()
                )
            ),
        )


def test_canonical_resolution_rejects_nonready_runtime_delivery():
    review = CompanionCreationReview(
        draft=draft(),
        synthesis=synthesis(),
    )

    delivery = (
        CreatorVoiceDeliveryState
        .provisioning(
            "qwen",
            operation_id=(
                "operation-rowan-001"
            ),
        )
    )

    with pytest.raises(
        ValueError,
        match="requires ready runtime voice delivery",
    ):
        finalize_creation_review(
            review,
            voice_resolution=(
                CreatorVoiceSetupResolution
                .accepted(
                    canonical_voice_identity()
                )
            ),
            voice_delivery_state=delivery,
        )


def test_non_voice_resolution_rejects_started_runtime_delivery():
    review = CompanionCreationReview(
        draft=draft(),
        synthesis=synthesis(),
    )

    delivery = (
        CreatorVoiceDeliveryState
        .provisioning(
            "qwen",
            operation_id=(
                "operation-rowan-001"
            ),
        )
    )

    with pytest.raises(
        ValueError,
        match="cannot have runtime voice delivery",
    ):
        finalize_creation_review(
            review,
            voice_resolution=(
                CreatorVoiceSetupResolution
                .no_voice()
            ),
            voice_delivery_state=delivery,
        )


@pytest.mark.parametrize(
    "resolution,expected",
    (
        (
            CreatorVoiceSetupResolution
            .deferred(),
            "deferred",
        ),
        (
            CreatorVoiceSetupResolution
            .no_voice(),
            "no_voice",
        ),
    ),
)
def test_non_voice_resolution_finalizes_to_disposition(
    resolution,
    expected,
):
    review = CompanionCreationReview(
        draft=draft(),
        synthesis=synthesis(),
    )

    seed = finalize_creation_review(
        review,
        voice_resolution=resolution,
    )

    assert (
        seed.canonical_voice
        is None
    )

    assert (
        seed.voice_disposition
        == expected
    )

    assert (
        seed.voice_provider
        is None
    )

    assert (
        seed.voice_name
        is None
    )


def test_unresolved_voice_resolution_cannot_finalize():
    review = CompanionCreationReview(
        draft=draft(),
        synthesis=synthesis(),
    )

    with pytest.raises(
        ValueError,
        match="Voice Setup must be resolved",
    ):
        finalize_creation_review(
            review,
            voice_resolution=(
                CreatorVoiceSetupResolution()
            ),
        )


def test_resolution_path_requires_structured_resolution():
    review = CompanionCreationReview(
        draft=draft(),
        synthesis=synthesis(),
    )

    with pytest.raises(
        TypeError,
        match="CreatorVoiceSetupResolution",
    ):
        finalize_creation_review(
            review,
            voice_resolution={
                "disposition": "deferred",
            },
        )


def test_accepted_voice_finalizes_to_companion_seed():
    review = review_with_voice()

    seed = finalize_with_ready_delivery(
        review
    )

    assert seed.id == "rowan-vale"

    assert seed.display_name == "Rowan Vale"

    assert (
        seed.voice_provider
        == "qwen"
    )

    assert (
        seed.voice_name
        == "runtime-rowan-001"
    )

    assert (
        missing_prompt_markers(
            seed.prompt_template
        )
        == ()
    )


def test_finalization_uses_reviewed_prompt():
    review = (
        review_with_voice()
        .with_synthesis_edits(
            personality=(
                "Rowan is warm but distinctly "
                "skeptical and private."
            ),
        )
    )

    seed = finalize_with_ready_delivery(
        review
    )

    assert (
        "Rowan is warm but distinctly "
        "skeptical and private."
        in seed.prompt_template
    )


def test_finalization_maps_starting_context_domains():
    seed = finalize_with_ready_delivery(
        review_with_voice()
    )

    assert seed.user_memories == (
        SeedMemory(
            category="starting_context",
            key="user_fact_001",
            value="The user works nights.",
        ),
    )

    assert seed.companion_memories == (
        SeedMemory(
            category="starting_context",
            key="companion_fact_001",
            value="Rowan grew up near the coast.",
        ),
    )

    assert seed.shared_memories == (
        SeedMemory(
            category="relationship_state",
            key="starting_state",
            value="Familiar",
        ),
        SeedMemory(
            category="shared_history",
            key="history_001",
            value=(
                "They previously discussed books."
            ),
        ),
        SeedMemory(
            category="shared_context",
            key="context_001",
            value=(
                "They are reading the same novel."
            ),
        ),
    )


def test_persona_and_synthesis_do_not_become_seed_memories():
    seed = finalize_with_ready_delivery(
        review_with_voice()
    )

    values = tuple(
        memory.value
        for memory in (
            seed.user_memories
            + seed.companion_memories
            + seed.shared_memories
        )
    )

    assert (
        draft().persona.identity_summary
        not in values
    )

    assert (
        synthesis().personality
        not in values
    )

    assert (
        synthesis().conversation
        not in values
    )


def test_voice_resolution_is_required():
    review = CompanionCreationReview(
        draft=draft(),
        synthesis=synthesis(),
    )

    with pytest.raises(
        TypeError,
        match="voice_resolution",
    ):
        finalize_creation_review(
            review
        )


def test_companion_id_can_be_overridden_explicitly():
    seed = finalize_with_ready_delivery(
        review_with_voice(),
        companion_id="rowan-private",
    )

    assert seed.id == "rowan-private"


def test_default_companion_id_is_derived_from_display_name():
    seed = finalize_with_ready_delivery(
        review_with_voice()
    )

    assert seed.id == "rowan-vale"


def test_first_meeting_does_not_manufacture_history():
    creation_draft = CompanionCreationDraft(
        display_name="Rowan Vale",
        persona=PersonaBlueprint(
            identity_summary=(
                "A thoughtful person."
            ),
        ),
        presentation=PresentationBlueprint(
            vocal_presentation="feminine",
            voice_qualities=(
                "Warm",
                "Grounded",
            ),
            vocal_energy=PersonaLevel.BALANCED,
            speaking_pace="Measured",
        ),
        context=StartingContextBlueprint(
            relationship_state=(
                "This is the first meeting"
            ),
        ),
    )

    seed = finalize_with_ready_delivery(
        review_with_voice(
            creation_draft=creation_draft,
        )
    )

    assert seed.shared_memories == (
        SeedMemory(
            category="relationship_state",
            key="starting_state",
            value="This is the first meeting",
        ),
    )

    assert not any(
        memory.category
        == "shared_history"
        for memory in seed.shared_memories
    )


def test_finalizer_requires_structured_review():
    with pytest.raises(
        TypeError,
        match="CompanionCreationReview",
    ):
        finalize_creation_review(
            {},
            voice_resolution=(
                CreatorVoiceSetupResolution
                .deferred()
            ),
        )


def test_companion_id_derivation_slugifies_display_name():
    assert (
        derive_companion_id(
            "Rowan Vale"
        )
        == "rowan-vale"
    )


def test_companion_id_derivation_collapses_spacing_and_punctuation():
    assert (
        derive_companion_id(
            "  Rowan   Vale!!! "
        )
        == "rowan-vale"
    )


def test_companion_id_derivation_handles_common_diacritics():
    assert (
        derive_companion_id(
            "Élodie Vale"
        )
        == "elodie-vale"
    )


def test_companion_id_derivation_fails_when_no_valid_slug_exists():
    with pytest.raises(
        ValueError,
        match="provide companion_id explicitly",
    ):
        derive_companion_id(
            "李"
        )


def test_explicit_companion_id_remains_strictly_validated():
    with pytest.raises(
        ValueError,
        match="Invalid companion id",
    ):
        finalize_with_ready_delivery(
            review_with_voice(),
            companion_id="Rowan Vale",
        )



