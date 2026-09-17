import pytest

from app.creator.catalog import (
    DEFAULT_CREATOR_QUESTIONNAIRE,
)
from app.creator.mapping import (
    CONTROL_OPTION_VALUES,
    QuestionnaireMappingError,
    map_questionnaire_answers,
)
from app.creator.persona import (
    PersonaLevel,
)
from app.creator.questions import (
    AnswerBinding,
    QuestionDefinition,
    QuestionnaireDefinition,
    QuestionKind,
    question_is_visible,
)


def _answer_for(
    question,
):
    if question.kind is QuestionKind.SCALE:
        return 3

    if (
        question.kind
        is QuestionKind.SINGLE_CHOICE
    ):
        return next(
            option.value
            for option in question.options
            if (
                option.value
                not in CONTROL_OPTION_VALUES
            )
        )

    if (
        question.kind
        is QuestionKind.MULTI_CHOICE
    ):
        count = (
            question.min_selections
            or 1
        )

        available = [
            option.value
            for option in question.options
            if (
                option.value
                not in CONTROL_OPTION_VALUES
            )
        ]

        return tuple(
            available[
                :count
            ]
        )

    if question.id == "display_name":
        return "Rowan Vale"

    if question.id == "identity_concept":
        return (
            "A thoughtful, independent person "
            "with a strong curiosity about the world."
        )

    return "A concrete creator answer."


def resolved_questionnaire():
    answers = {}
    skipped = set()

    for question in (
        DEFAULT_CREATOR_QUESTIONNAIRE
        .questions
    ):
        if not question_is_visible(
            question,
            answers,
        ):
            continue

        if not question.required:
            skipped.add(
                question.id
            )
            continue

        answers[
            question.id
        ] = _answer_for(
            question
        )

    return (
        answers,
        skipped,
    )


def map_resolved():
    answers, skipped = (
        resolved_questionnaire()
    )

    return map_questionnaire_answers(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        answers,
        skipped_question_ids=skipped,
    )


def test_complete_questionnaire_maps_to_creation_draft():
    draft = map_resolved()

    assert (
        draft.display_name
        == "Rowan Vale"
    )

    assert (
        draft.persona.identity_summary
        == (
            "A thoughtful, independent person "
            "with a strong curiosity about the world."
        )
    )

    assert (
        draft.persona.temperament.warmth
        is PersonaLevel.BALANCED
    )

    assert (
        draft.persona.conversation.verbosity
        is PersonaLevel.BALANCED
    )

    assert (
        draft.persona.relationship.closeness
        is PersonaLevel.BALANCED
    )

    assert (
        draft.presentation.vocal_energy
        is PersonaLevel.BALANCED
    )


def test_choice_tokens_become_human_facing_labels():
    draft = map_resolved()

    assert (
        "Quiet"
        in draft.persona.temperament.presence_traits
    )

    assert (
        "quiet"
        not in draft.persona.temperament.presence_traits
    )


def test_control_sentinel_is_not_written_into_persona():
    answers, skipped = (
        resolved_questionnaire()
    )

    answers[
        "overall_presence"
    ] = (
        "quiet",
        "something_else",
    )

    answers[
        "overall_presence_other"
    ] = "Watchful"

    draft = map_questionnaire_answers(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        answers,
        skipped_question_ids=skipped,
    )

    assert (
        "Quiet"
        in draft.persona.temperament.presence_traits
    )

    assert (
        "Watchful"
        in draft.persona.temperament.presence_traits
    )

    assert (
        "something_else"
        not in draft.persona.temperament.presence_traits
    )

    assert (
        "Something else entirely…"
        not in draft.persona.temperament.presence_traits
    )


def test_none_fit_control_value_disappears():
    answers, skipped = (
        resolved_questionnaire()
    )

    skipped.remove(
        "quirk_tendencies"
    )

    answers[
        "quirk_tendencies"
    ] = (
        "none_fit",
    )

    draft = map_questionnaire_answers(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        answers,
        skipped_question_ids=skipped,
    )

    assert (
        draft.persona.inner_life.quirks
        == ()
    )


def test_existing_voice_is_not_chosen_by_questionnaire_mapper():
    draft = map_resolved()

    assert (
        draft.presentation.voice_provider
        is None
    )

    assert (
        draft.presentation.voice_name
        is None
    )


def test_first_meeting_keeps_shared_domains_empty():
    draft = map_resolved()

    assert (
        draft.context.relationship_state
        == "This is the first meeting"
    )

    assert (
        draft.context.shared_history
        == ()
    )

    assert (
        draft.context.shared_context
        == ()
    )


def test_mapper_rejects_unknown_answer_id():
    answers, skipped = (
        resolved_questionnaire()
    )

    answers[
        "not_a_real_question"
    ] = "value"

    with pytest.raises(
        QuestionnaireMappingError,
        match="Unknown questionnaire answer id",
    ):
        map_questionnaire_answers(
            DEFAULT_CREATOR_QUESTIONNAIRE,
            answers,
            skipped_question_ids=skipped,
        )


def test_mapper_rejects_answer_for_hidden_question():
    answers, skipped = (
        resolved_questionnaire()
    )

    answers[
        "shared_history"
    ] = "This should not be visible."

    with pytest.raises(
        QuestionnaireMappingError,
        match="Hidden question has a stale answer",
    ):
        map_questionnaire_answers(
            DEFAULT_CREATOR_QUESTIONNAIRE,
            answers,
            skipped_question_ids=skipped,
        )


def test_mapper_requires_explicit_optional_skip():
    answers, skipped = (
        resolved_questionnaire()
    )

    skipped.remove(
        "distinctive_voice"
    )

    with pytest.raises(
        QuestionnaireMappingError,
        match="Visible question is unresolved",
    ):
        map_questionnaire_answers(
            DEFAULT_CREATOR_QUESTIONNAIRE,
            answers,
            skipped_question_ids=skipped,
        )


def test_mapper_rejects_required_question_marked_skipped():
    answers, skipped = (
        resolved_questionnaire()
    )

    answers.pop(
        "display_name"
    )

    skipped.add(
        "display_name"
    )

    with pytest.raises(
        QuestionnaireMappingError,
        match="Required question cannot be skipped",
    ):
        map_questionnaire_answers(
            DEFAULT_CREATOR_QUESTIONNAIRE,
            answers,
            skipped_question_ids=skipped,
        )


def test_mapper_rejects_unknown_binding_path():
    questionnaire = QuestionnaireDefinition(
        (
            QuestionDefinition(
                id="bad_binding",
                stage_id="basics",
                prompt="Bad binding?",
                kind=QuestionKind.SHORT_TEXT,
                binding=AnswerBinding(
                    "persona.not_a_real_field"
                ),
            ),
        )
    )

    with pytest.raises(
        QuestionnaireMappingError,
        match="Unsupported questionnaire binding path",
    ):
        map_questionnaire_answers(
            questionnaire,
            {
                "bad_binding": "value",
            },
        )


def test_collection_extension_preserves_question_order():
    answers, skipped = (
        resolved_questionnaire()
    )

    answers[
        "overall_presence"
    ] = (
        "quiet",
        "grounded",
    )

    draft = map_questionnaire_answers(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        answers,
        skipped_question_ids=skipped,
    )

    assert (
        draft.persona.temperament.presence_traits[
            :2
        ]
        == (
            "Quiet",
            "Grounded",
        )
    )


def test_control_option_values_are_explicit():
    assert CONTROL_OPTION_VALUES == {
        "something_else",
        "none_fit",
    }


def test_mapping_preserves_basics_and_personality_ownership():
    answers, skipped = resolved_questionnaire()
    answers.update({
        "overall_presence": ("quiet",),
        "essential_identity_detail": "A fundamentally independent person.",
        "distinctive_personality": "Becomes animated when intrigued.",
    })
    skipped.difference_update({"essential_identity_detail", "distinctive_personality"})
    draft = map_questionnaire_answers(
        DEFAULT_CREATOR_QUESTIONNAIRE, answers, skipped_question_ids=skipped,
    )
    assert draft.persona.identity_notes == ("A fundamentally independent person.",)
    assert "A fundamentally independent person." not in draft.persona.temperament.notes
    assert "Becomes animated when intrigued." in draft.persona.temperament.notes
    assert draft.persona.temperament.presence_traits == ("Quiet",)
    assert "Quiet" not in draft.persona.temperament.traits
    assert draft.persona.temperament.traits
