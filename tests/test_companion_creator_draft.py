import pytest

from app.creator.draft import (
    CompanionCreationDraft,
    PresentationBlueprint,
    StartingContextBlueprint,
)
from app.creator.persona import (
    PersonaBlueprint,
    PersonaLevel,
)


def presentation():
    return PresentationBlueprint(
        vocal_presentation="feminine",
        voice_qualities=(
            "Warm",
            "Grounded",
        ),
        vocal_energy=PersonaLevel.BALANCED,
        speaking_pace="measured",
    )


def context():
    return StartingContextBlueprint(
        relationship_state="first_meeting",
    )


def persona():
    return PersonaBlueprint(
        identity_summary=(
            "A thoughtful and independent person."
        ),
    )


def test_presentation_normalizes_vocal_description():
    value = PresentationBlueprint(
        vocal_presentation="  feminine  ",
        voice_qualities=(
            " Warm ",
            "Grounded",
            "Warm",
        ),
        vocal_energy=3,
        speaking_pace="  measured ",
        accent_notes="  natural   English ",
        notes=(
            " Gets quieter when serious. ",
        ),
    )

    assert value.vocal_presentation == "feminine"

    assert value.voice_qualities == (
        "Warm",
        "Grounded",
    )

    assert (
        value.vocal_energy
        is PersonaLevel.BALANCED
    )

    assert value.speaking_pace == "measured"

    assert (
        value.accent_notes
        == "natural English"
    )

    assert value.notes == (
        "Gets quieter when serious.",
    )


def test_presentation_does_not_require_concrete_tts_voice():
    value = presentation()

    assert value.voice_provider is None
    assert value.voice_name is None


def test_presentation_can_receive_voice_selection_later():
    value = PresentationBlueprint(
        vocal_presentation="feminine",
        voice_qualities=(
            "Warm",
            "Textured",
        ),
        vocal_energy=4,
        speaking_pace="adaptive",
        voice_provider="alltalk",
        voice_name="voice.wav",
    )

    assert value.voice_provider == "alltalk"
    assert value.voice_name == "voice.wav"


def test_presentation_requires_voice_qualities():
    with pytest.raises(
        ValueError,
        match="at least one",
    ):
        PresentationBlueprint(
            vocal_presentation="androgynous",
            voice_qualities=(),
            vocal_energy=3,
            speaking_pace="natural",
        )


def test_starting_context_keeps_fact_domains_separate():
    value = StartingContextBlueprint(
        relationship_state="familiar",
        user_facts=(
            "The user works nights.",
        ),
        companion_facts=(
            "They grew up near the coast.",
        ),
        shared_history=(
            "They met while discussing books.",
        ),
        shared_context=(
            "They are reading the same novel.",
        ),
    )

    assert value.user_facts == (
        "The user works nights.",
    )

    assert value.companion_facts == (
        "They grew up near the coast.",
    )

    assert value.shared_history == (
        "They met while discussing books.",
    )

    assert value.shared_context == (
        "They are reading the same novel.",
    )


def test_starting_context_requires_relationship_state():
    with pytest.raises(
        ValueError,
        match="relationship_state is required",
    ):
        StartingContextBlueprint(
            relationship_state="   ",
        )


def test_starting_context_deduplicates_without_reordering():
    value = StartingContextBlueprint(
        relationship_state="close",
        user_facts=(
            "Works nights.",
            "Likes direct answers.",
            "Works nights.",
        ),
    )

    assert value.user_facts == (
        "Works nights.",
        "Likes direct answers.",
    )


def test_creation_draft_combines_structured_domains():
    value = CompanionCreationDraft(
        display_name="  Rowan Vale ",
        persona=persona(),
        presentation=presentation(),
        context=context(),
    )

    assert value.display_name == "Rowan Vale"
    assert isinstance(
        value.persona,
        PersonaBlueprint,
    )
    assert isinstance(
        value.presentation,
        PresentationBlueprint,
    )
    assert isinstance(
        value.context,
        StartingContextBlueprint,
    )
    assert value.schema_version == 1


def test_creation_draft_rejects_unstructured_persona():
    with pytest.raises(
        TypeError,
        match="PersonaBlueprint",
    ):
        CompanionCreationDraft(
            display_name="Rowan",
            persona={},
            presentation=presentation(),
            context=context(),
        )
