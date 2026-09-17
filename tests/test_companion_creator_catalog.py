from app.creator.catalog import (
    BASICS_QUESTIONS,
    DEFAULT_CREATOR_QUESTIONNAIRE,
    PERSONALITY_QUESTIONS,
)
from app.creator.questions import (
    ConditionOperator,
    QuestionKind,
)


def question(
    question_id,
):
    return DEFAULT_CREATOR_QUESTIONNAIRE.question(
        question_id
    )


def test_basics_have_expected_question_order():
    assert [
        item.id
        for item in BASICS_QUESTIONS
    ] == [
        "display_name",
        "identity_concept",
        "overall_presence",
        "overall_presence_other",
        "essential_identity_detail",
    ]


def test_creator_does_not_ask_for_technical_id():
    assert "companion_id" not in {
        item.id
        for item in DEFAULT_CREATOR_QUESTIONNAIRE.questions
    }


def test_overall_presence_is_bounded_multiselect():
    item = question(
        "overall_presence"
    )

    assert (
        item.kind
        is QuestionKind.MULTI_CHOICE
    )

    assert item.min_selections == 1
    assert item.max_selections == 3


def test_overall_presence_supports_custom_answer():
    source = question(
        "overall_presence"
    )

    custom = question(
        "overall_presence_other"
    )

    assert "something_else" in {
        option.value
        for option in source.options
    }

    assert (
        custom.condition.question_id
        == "overall_presence"
    )

    assert (
        custom.condition.operator
        is ConditionOperator.INCLUDES
    )


def test_identity_concept_has_reflection_guidance():
    item = question(
        "identity_concept"
    )

    assert item.help_text
    assert len(item.examples) >= 4
    assert item.guidance_note
    assert item.placeholder


def test_optional_identity_detail_preserves_memory_boundary():
    item = question(
        "essential_identity_detail"
    )

    assert not item.required

    assert (
        "Starting context"
        in item.guidance_note
    )

    assert "memory" not in (
        item.binding.path
    )


def test_core_personality_is_bounded_multiselect():
    item = question(
        "core_personality_qualities"
    )

    assert (
        item.kind
        is QuestionKind.MULTI_CHOICE
    )

    assert item.min_selections == 3
    assert item.max_selections == 5

    assert len(
        item.options
    ) >= 15


def test_core_personality_choices_are_not_only_positive_synonyms():
    values = {
        option.value
        for option in question(
            "core_personality_qualities"
        ).options
    }

    assert {
        "private",
        "skeptical",
        "competitive",
        "rebellious",
        "sentimental",
        "pragmatic",
    } <= values


def test_personality_covers_every_structured_temperament_dimension():
    expected = {
        "persona.temperament.warmth",
        (
            "persona.temperament."
            "emotional_expressiveness"
        ),
        "persona.temperament.confidence",
        "persona.temperament.assertiveness",
        "persona.temperament.curiosity",
        "persona.temperament.playfulness",
        "persona.temperament.optimism",
        "persona.temperament.patience",
        "persona.temperament.spontaneity",
        "persona.temperament.independence",
    }

    actual = {
        item.binding.path
        for item in PERSONALITY_QUESTIONS
        if item.kind is QuestionKind.SCALE
    }

    assert actual == expected


def test_all_personality_scales_have_behavioral_endpoints():
    scales = [
        item
        for item in PERSONALITY_QUESTIONS
        if item.kind is QuestionKind.SCALE
    ]

    assert len(scales) == 10

    for item in scales:
        assert item.scale_min_label
        assert item.scale_max_label

        assert (
            item.scale_min_label
            != item.scale_max_label
        )

        assert item.help_text


def test_unexpected_change_remains_single_instinct():
    item = question(
        "unexpected_change_style"
    )

    assert (
        item.kind
        is QuestionKind.SINGLE_CHOICE
    )

    assert "something_else" in {
        option.value
        for option in item.options
    }


def test_pressure_tendencies_allow_two_coexisting_responses():
    item = question(
        "pressure_tendencies"
    )

    assert (
        item.kind
        is QuestionKind.MULTI_CHOICE
    )

    assert item.min_selections == 1
    assert item.max_selections == 2

    assert "become_impatient" in {
        option.value
        for option in item.options
    }


def test_custom_followups_depend_on_earlier_questions():
    expectations = {
        "overall_presence_other": (
            "overall_presence",
            ConditionOperator.INCLUDES,
        ),
        "core_personality_other": (
            "core_personality_qualities",
            ConditionOperator.INCLUDES,
        ),
        "unexpected_change_other": (
            "unexpected_change_style",
            ConditionOperator.EQUALS,
        ),
        "pressure_tendencies_other": (
            "pressure_tendencies",
            ConditionOperator.INCLUDES,
        ),
    }

    for question_id, expected in expectations.items():
        item = question(
            question_id
        )

        assert item.condition is not None

        assert (
            item.condition.question_id,
            item.condition.operator,
        ) == expected


def test_distinctive_personality_has_varied_guidance():
    item = question(
        "distinctive_personality"
    )

    assert not item.required
    assert item.help_text
    assert item.guidance_note
    assert item.placeholder

    assert len(
        item.examples
    ) >= 6


def test_personality_freeform_does_not_bind_to_context_or_memory():
    for question_id in (
        "essential_identity_detail",
        "distinctive_personality",
    ):
        item = question(
            question_id
        )

        assert not (
            item.binding.path.startswith(
                "context."
            )
        )

        assert "memory" not in (
            item.binding.path
        )


def test_catalog_currently_contains_only_first_two_sections():
    assert {
        item.stage_id
        for item in DEFAULT_CREATOR_QUESTIONNAIRE.questions
    } == {
        "basics",
        "personality",
    }


def test_default_catalog_is_accepted_by_questionnaire_model():
    assert (
        DEFAULT_CREATOR_QUESTIONNAIRE.questions
        == BASICS_QUESTIONS + PERSONALITY_QUESTIONS
    )


def test_catalog_custom_multiselect_followup_changes_visibility():
    from app.creator.session import CreationSession

    session = CreationSession(
        DEFAULT_CREATOR_QUESTIONNAIRE
    )

    session.go_to_question(
        "overall_presence"
    )

    assert "overall_presence_other" not in {
        item.id
        for item in session.visible_questions()
    }

    session.answer_question(
        "overall_presence",
        (
            "quiet",
            "something_else",
        ),
    )

    assert "overall_presence_other" in {
        item.id
        for item in session.visible_questions()
    }

    session.answer_question(
        "overall_presence_other",
        "Watchful",
    )

    assert (
        session.answers[
            "overall_presence_other"
        ]
        == "Watchful"
    )

    session.answer_question(
        "overall_presence",
        (
            "quiet",
            "intense",
        ),
    )

    assert (
        "overall_presence_other"
        not in session.answers
    )


def test_personality_question_order_breaks_up_scale_run():
    assert [
        item.id
        for item in PERSONALITY_QUESTIONS
    ] == [
        "core_personality_qualities",
        "core_personality_other",
        "warmth",
        "emotional_expressiveness",
        "confidence",
        "unexpected_change_style",
        "unexpected_change_other",
        "assertiveness",
        "independence",
        "curiosity",
        "pressure_tendencies",
        "pressure_tendencies_other",
        "patience",
        "optimism",
        "spontaneity",
        "playfulness",
        "distinctive_personality",
    ]
