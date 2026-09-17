from app.creator.catalog import (
    BASICS_QUESTIONS,
    DEFAULT_CREATOR_QUESTIONNAIRE,
    PERSONALITY_QUESTIONS,
)
from app.creator.questions import (
    QuestionKind,
)


def question_by_id(
    question_id,
):
    return (
        DEFAULT_CREATOR_QUESTIONNAIRE
        .question(
            question_id
        )
    )


def test_basics_have_expected_core_questions():
    assert [
        question.id
        for question in BASICS_QUESTIONS
    ] == [
        "display_name",
        "identity_concept",
        "overall_presence",
        "essential_identity_detail",
    ]


def test_creator_does_not_ask_for_technical_id():
    assert "companion_id" not in {
        question.id
        for question in (
            DEFAULT_CREATOR_QUESTIONNAIRE
            .questions
        )
    }


def test_identity_concept_has_reflection_guidance():
    question = question_by_id(
        "identity_concept"
    )

    assert question.help_text
    assert len(question.examples) >= 4
    assert question.guidance_note
    assert question.placeholder


def test_optional_identity_detail_protects_memory_boundary():
    question = question_by_id(
        "essential_identity_detail"
    )

    assert not question.required

    assert (
        "Starting context"
        in question.guidance_note
    )


def test_personality_covers_all_temperament_levels():
    expected_bindings = {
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

    actual_bindings = {
        question.binding.path
        for question in PERSONALITY_QUESTIONS
        if question.kind is QuestionKind.SCALE
    }

    assert actual_bindings == expected_bindings


def test_personality_is_not_only_scale_questions():
    kinds = {
        question.kind
        for question in PERSONALITY_QUESTIONS
    }

    assert QuestionKind.SCALE in kinds
    assert QuestionKind.SINGLE_CHOICE in kinds
    assert QuestionKind.LONG_TEXT in kinds


def test_distinctive_personality_has_varied_examples():
    question = question_by_id(
        "distinctive_personality"
    )

    assert not question.required
    assert question.help_text
    assert question.guidance_note
    assert question.placeholder
    assert len(question.examples) >= 6


def test_freeform_personality_questions_do_not_bind_to_memory():
    for question in (
        question_by_id(
            "essential_identity_detail"
        ),
        question_by_id(
            "distinctive_personality"
        ),
    ):
        assert "memory" not in (
            question.binding.path
        )

        assert not (
            question.binding.path.startswith(
                "context."
            )
        )


def test_personality_scale_endpoints_are_human_readable():
    scales = [
        question
        for question in PERSONALITY_QUESTIONS
        if question.kind is QuestionKind.SCALE
    ]

    assert scales

    for question in scales:
        assert question.scale_min_label
        assert question.scale_max_label

        assert (
            question.scale_min_label
            != question.scale_max_label
        )


def test_catalog_currently_contains_only_first_two_sections():
    assert {
        question.stage_id
        for question in (
            DEFAULT_CREATOR_QUESTIONNAIRE
            .questions
        )
    } == {
        "basics",
        "personality",
    }
