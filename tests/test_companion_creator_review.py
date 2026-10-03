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
from app.creator.review import (
    CompanionCreationReview,
)
from app.creator.synthesis import (
    PersonaSynthesisResult,
)
from app.creator.voice_selection import (
    DeferredVoiceSelection,
    ClonedVoiceSelection,
    ExistingVoiceSelection,
    VoiceCloneSample,
)


def draft():
    return CompanionCreationDraft(
        display_name="Rowan",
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
            relationship_state="familiar",
            user_facts=(
                "The user works nights.",
            ),
            companion_facts=(
                "Rowan grew up near the coast.",
            ),
            shared_history=(
                "They have discussed books before.",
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
            "They are warm, grounded, and "
            "comfortable forming their own judgments."
        ),
        conversation=(
            "They speak deliberately and leave room "
            "for silence."
        ),
        relationship=(
            "They allow closeness without treating "
            "autonomy as distance."
        ),
        inner_life=(
            "They have an active inner life shaped "
            "by curiosity and reflection."
        ),
        presentation=(
            "Their spoken presence is warm and grounded."
        ),
    )


def review():
    return CompanionCreationReview(
        draft=draft(),
        synthesis=synthesis(),
    )


def test_review_exposes_structured_creation_domains():
    value = review()

    assert value.display_name == "Rowan"
    assert value.context == draft().context
    assert value.presentation == draft().presentation
    assert value.schema_version == 1


def test_runtime_prompt_is_derived_from_reviewed_synthesis():
    value = review()

    assert (
        synthesis().identity
        in value.prompt_template
    )

    assert (
        synthesis().personality
        in value.prompt_template
    )


def test_review_does_not_put_starting_context_into_prompt():
    value = review()

    prompt = value.prompt_template

    assert (
        "The user works nights."
        not in prompt
    )

    assert (
        "Rowan grew up near the coast."
        not in prompt
    )

    assert (
        "They have discussed books before."
        not in prompt
    )

    assert (
        "They are reading the same novel."
        not in prompt
    )


def test_human_synthesis_edit_immediately_changes_prompt():
    value = review()

    edited = value.with_synthesis_edits(
        personality=(
            "Rowan is noticeably more skeptical "
            "than their warmth initially suggests."
        ),
    )

    assert (
        edited.synthesis.personality
        == (
            "Rowan is noticeably more skeptical "
            "than their warmth initially suggests."
        )
    )

    assert (
        edited.synthesis.personality
        in edited.prompt_template
    )

    assert edited.synthesis_edited is True

    assert (
        edited.prompt_template
        != value.prompt_template
    )


def test_human_edit_preserves_unedited_sections():
    value = review()

    edited = value.with_synthesis_edits(
        conversation=(
            "They prefer concise, direct exchanges."
        ),
    )

    assert (
        edited.synthesis.identity
        == value.synthesis.identity
    )

    assert (
        edited.synthesis.relationship
        == value.synthesis.relationship
    )


def test_human_edit_reuses_synthesis_validation():
    value = review()

    with pytest.raises(
        ValueError,
        match="reserved runtime marker",
    ):
        value.with_synthesis_edits(
            personality=(
                "Bad edit {{USER_MEMORY}}"
            ),
        )


def test_human_edit_rejects_unknown_section():
    value = review()

    with pytest.raises(
        ValueError,
        match="Unknown synthesis review field",
    ):
        value.with_synthesis_edits(
            biography="Invent something.",
        )


def test_new_model_synthesis_clears_manual_edit_flag():
    value = review().with_synthesis_edits(
        identity="Manually edited identity.",
    )

    replacement = synthesis()

    refreshed = (
        value.with_synthesis_result(
            replacement
        )
    )

    assert (
        refreshed.synthesis
        == replacement
    )

    assert (
        refreshed.synthesis_edited
        is False
    )


def test_review_starts_without_voice_selection():
    value = review()

    assert (
        value.voice_selection
        is None
    )

    assert (
        value.has_voice_selection
        is False
    )


def test_review_accepts_existing_voice_selection():
    selection = ExistingVoiceSelection(
        provider_id="local-speech",
        voice_id="voice-17",
        display_name="Warm Voice",
    )

    value = review().with_voice_selection(
        selection
    )

    assert (
        value.voice_selection
        == selection
    )

    assert (
        value.has_voice_selection
        is True
    )


def test_review_accepts_voice_clone_selection():
    selection = ClonedVoiceSelection(
        sample=VoiceCloneSample(
            upload_id="upload-1",
            original_filename="reference.wav",
            duration_seconds=12.0,
            media_type="audio/wav",
        ),
        permission_confirmed=True,
    )

    value = review().with_voice_selection(
        selection
    )

    assert (
        value.voice_selection
        == selection
    )

    assert (
        value.has_voice_selection
        is True
    )


def test_changing_voice_does_not_change_runtime_prompt():
    value = review()

    prompt = value.prompt_template

    selection = ExistingVoiceSelection(
        provider_id="local-speech",
        voice_id="voice-17",
        display_name="Warm Voice",
    )

    changed = value.with_voice_selection(
        selection
    )

    assert (
        changed.prompt_template
        == prompt
    )


def test_voice_selection_can_be_removed():
    selection = ExistingVoiceSelection(
        provider_id="local-speech",
        voice_id="voice-17",
        display_name="Warm Voice",
    )

    value = (
        review()
        .with_voice_selection(
            selection
        )
        .without_voice_selection()
    )

    assert (
        value.voice_selection
        is None
    )

    assert (
        value.has_voice_selection
        is False
    )


def test_review_rejects_unstructured_voice_selection():
    with pytest.raises(
        TypeError,
        match="voice_selection",
    ):
        CompanionCreationReview(
            draft=draft(),
            synthesis=synthesis(),
            voice_selection={},
        )


def test_human_review_cannot_clear_inner_life():
    value = review()

    original = value.synthesis.inner_life

    with pytest.raises(
        TypeError,
        match="inner_life",
    ):
        value.with_synthesis_edits(
            inner_life=None,
        )

    assert (
        value.synthesis.inner_life
        == original
    )

    assert value.synthesis_edited is False



def test_deferred_voice_resolves_voice_setup():
    value = (
        review()
        .with_voice_selection(
            DeferredVoiceSelection()
        )
    )

    assert value.voice_setup_resolved is True
    assert value.has_voice_selection is True

    assert isinstance(
        value.voice_selection,
        DeferredVoiceSelection,
    )


def test_missing_voice_choice_keeps_voice_setup_unresolved():
    value = review()

    assert value.voice_setup_resolved is False
    assert value.has_voice_selection is False
