import pytest

from app.creator.flow import (
    DEFAULT_CREATION_STAGES,
)
from app.creator.questions import (
    AnswerBinding,
    ConditionOperator,
    QuestionCondition,
    QuestionDefinition,
    QuestionnaireDefinition,
    QuestionKind,
    QuestionOption,
)
from app.creator.session import (
    CreationSession,
    validate_question_answer,
)


def option(
    value,
    label=None,
):
    return QuestionOption(
        value=value,
        label=label or value.title(),
    )


def sample_questionnaire():
    return QuestionnaireDefinition(
        (
            QuestionDefinition(
                id="name",
                stage_id="basics",
                prompt="What should they be called?",
                kind=QuestionKind.SHORT_TEXT,
                binding=AnswerBinding(
                    "identity.display_name"
                ),
            ),
            QuestionDefinition(
                id="identity",
                stage_id="basics",
                prompt="Who are they?",
                kind=QuestionKind.LONG_TEXT,
                binding=AnswerBinding(
                    "persona.identity_summary"
                ),
            ),
            QuestionDefinition(
                id="warmth",
                stage_id="personality",
                prompt="How warm are they?",
                kind=QuestionKind.SCALE,
                binding=AnswerBinding(
                    "persona.temperament.warmth"
                ),
            ),
            QuestionDefinition(
                id="humor",
                stage_id="personality",
                prompt="What kind of humor?",
                kind=QuestionKind.SINGLE_CHOICE,
                binding=AnswerBinding(
                    "persona.temperament.notes"
                ),
                options=(
                    option("dry"),
                    option("playful"),
                    option("none"),
                ),
            ),
            QuestionDefinition(
                id="teasing",
                stage_id="personality",
                prompt="How much teasing?",
                kind=QuestionKind.SCALE,
                binding=AnswerBinding(
                    "persona.conversation.teasing"
                ),
                required=False,
                condition=QuestionCondition(
                    question_id="humor",
                    operator=(
                        ConditionOperator.EQUALS
                    ),
                    value="playful",
                ),
            ),
            QuestionDefinition(
                id="conversation_note",
                stage_id="conversation",
                prompt="How should they talk?",
                kind=QuestionKind.SHORT_TEXT,
                binding=AnswerBinding(
                    "persona.conversation.style_notes"
                ),
            ),
            QuestionDefinition(
                id="relationship_note",
                stage_id="relationship",
                prompt="How should they relate?",
                kind=QuestionKind.SHORT_TEXT,
                binding=AnswerBinding(
                    "persona.relationship.guidance"
                ),
            ),
            QuestionDefinition(
                id="interest",
                stage_id="own_life",
                prompt="Choose interests.",
                kind=QuestionKind.MULTI_CHOICE,
                binding=AnswerBinding(
                    "persona.inner_life.interest_themes"
                ),
                options=(
                    option("books"),
                    option("music"),
                    option("science"),
                ),
            ),
            QuestionDefinition(
                id="voice_note",
                stage_id="voice_presentation",
                prompt="Voice preference?",
                kind=QuestionKind.SHORT_TEXT,
                binding=AnswerBinding(
                    "presentation.voice_name"
                ),
                required=False,
            ),
            QuestionDefinition(
                id="context_note",
                stage_id="starting_context",
                prompt="Starting context?",
                kind=QuestionKind.LONG_TEXT,
                binding=AnswerBinding(
                    "context.companion_notes"
                ),
                required=False,
            ),
        )
    )


def answer_and_next(
    session,
    question_id,
    value,
):
    session.answer_question(
        question_id,
        value,
    )

    session.next()


def test_session_starts_at_first_question():
    session = CreationSession(
        sample_questionnaire()
    )

    assert (
        session.current_stage.id
        == "basics"
    )

    assert (
        session.current_question().id
        == "name"
    )


def test_scale_answer_is_validated():
    question = QuestionDefinition(
        id="warmth",
        stage_id="personality",
        prompt="Warmth?",
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            "persona.temperament.warmth"
        ),
    )

    assert (
        validate_question_answer(
            question,
            5,
        )
        == 5
    )

    with pytest.raises(
        ValueError,
        match="between 1 and 5",
    ):
        validate_question_answer(
            question,
            6,
        )


def test_short_text_is_normalized():
    question = QuestionDefinition(
        id="name",
        stage_id="basics",
        prompt="Name?",
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "identity.display_name"
        ),
    )

    assert (
        validate_question_answer(
            question,
            "  Rowan   Vale  ",
        )
        == "Rowan Vale"
    )


def test_multi_choice_is_stored_in_definition_order():
    questionnaire = sample_questionnaire()

    question = questionnaire.question(
        "interest"
    )

    assert validate_question_answer(
        question,
        (
            "science",
            "books",
        ),
    ) == (
        "books",
        "science",
    )


def test_next_requires_current_question_resolution():
    session = CreationSession(
        sample_questionnaire()
    )

    with pytest.raises(
        ValueError,
        match="answered or skipped",
    ):
        session.next()


def test_answer_and_next_moves_to_next_question():
    session = CreationSession(
        sample_questionnaire()
    )

    answer_and_next(
        session,
        "name",
        "Rowan",
    )

    assert (
        session.current_question().id
        == "identity"
    )


def test_required_question_cannot_be_skipped():
    session = CreationSession(
        sample_questionnaire()
    )

    with pytest.raises(
        ValueError,
        match="Required questions",
    ):
        session.skip_question(
            "name"
        )


def test_optional_skip_counts_as_resolved():
    session = CreationSession(
        sample_questionnaire()
    )

    session.go_to_question(
        "voice_note"
    )

    before = session.section_progress()

    assert before.resolved_questions == 0
    assert before.visible_questions == 1

    session.skip_question(
        "voice_note"
    )

    after = session.section_progress()

    assert after.complete
    assert after.percent == 100


def test_conditional_question_appears_from_answer():
    session = CreationSession(
        sample_questionnaire()
    )

    session.go_to_question(
        "warmth"
    )

    assert [
        question.id
        for question in session.visible_questions()
    ] == [
        "warmth",
        "humor",
    ]

    session.answer_question(
        "humor",
        "playful",
    )

    assert [
        question.id
        for question in session.visible_questions()
    ] == [
        "warmth",
        "humor",
        "teasing",
    ]


def test_hidden_answer_is_removed_when_condition_changes():
    session = CreationSession(
        sample_questionnaire()
    )

    session.go_to_question(
        "warmth"
    )

    session.answer_question(
        "humor",
        "playful",
    )

    session.answer_question(
        "teasing",
        4,
    )

    assert (
        session.answers["teasing"]
        == 4
    )

    session.answer_question(
        "humor",
        "dry",
    )

    assert "teasing" not in session.answers

    assert "teasing" not in (
        session.skipped_question_ids
    )


def test_completed_section_becomes_incomplete_after_new_condition():
    session = CreationSession(
        sample_questionnaire()
    )

    session.go_to_question(
        "warmth"
    )

    session.answer_question(
        "warmth",
        4,
    )

    session.answer_question(
        "humor",
        "dry",
    )

    session.complete_current_stage()

    assert "personality" in (
        session.completed_stage_ids
    )

    session.answer_question(
        "humor",
        "playful",
    )

    assert "personality" not in (
        session.completed_stage_ids
    )

    assert not (
        session.section_progress().complete
    )


def test_back_does_not_reduce_overall_progress():
    session = CreationSession(
        sample_questionnaire()
    )

    answer_and_next(
        session,
        "name",
        "Rowan",
    )

    session.answer_question(
        "identity",
        "A thoughtful companion.",
    )

    session.next()

    progress_after_basics = (
        session.creation_progress()
        .overall_percent
    )

    session.back()

    assert (
        session.current_stage.id
        == "basics"
    )

    assert (
        session.creation_progress()
        .overall_percent
        >= progress_after_basics
    )


def test_questionnaire_stage_advances_when_complete():
    session = CreationSession(
        sample_questionnaire()
    )

    answer_and_next(
        session,
        "name",
        "Rowan",
    )

    session.answer_question(
        "identity",
        "A thoughtful companion.",
    )

    session.next()

    assert (
        session.current_stage.id
        == "personality"
    )

    assert "basics" in (
        session.completed_stage_ids
    )


def test_editing_earlier_stage_invalidates_downstream_completion():
    session = CreationSession(
        sample_questionnaire()
    )

    session.go_to_question(
        "name"
    )

    session.answer_question(
        "name",
        "Rowan",
    )

    session.answer_question(
        "identity",
        "A thoughtful companion.",
    )

    session.complete_current_stage()

    session.go_to_question(
        "warmth"
    )

    session.answer_question(
        "warmth",
        4,
    )

    session.answer_question(
        "humor",
        "dry",
    )

    session.complete_current_stage()

    assert set(
        session.completed_stage_ids
    ) >= {
        "basics",
        "personality",
    }

    session.answer_question(
        "name",
        "Ember",
    )

    assert "basics" not in (
        session.completed_stage_ids
    )

    assert "personality" not in (
        session.completed_stage_ids
    )


def test_overall_progress_has_high_water_mark_after_edit():
    session = CreationSession(
        sample_questionnaire()
    )

    session.answer_question(
        "name",
        "Rowan",
    )

    session.answer_question(
        "identity",
        "A thoughtful companion.",
    )

    session.complete_current_stage()

    session.go_to_question(
        "warmth"
    )

    session.answer_question(
        "warmth",
        4,
    )

    session.answer_question(
        "humor",
        "dry",
    )

    session.complete_current_stage()

    high_water = (
        session.creation_progress()
        .overall_percent
    )

    session.answer_question(
        "name",
        "Ember",
    )

    assert (
        session.creation_progress()
        .overall_percent
        >= high_water
    )


def test_non_questionnaire_stage_requires_explicit_completion():
    session = CreationSession(
        QuestionnaireDefinition(())
    )

    # Move across the empty questionnaire stages. Empty sections are
    # valid and immediately complete when advanced.
    for expected in (
        "basics",
        "personality",
        "conversation",
        "relationship",
        "own_life",
        "voice_presentation",
        "naming",
        "starting_context",
    ):
        assert (
            session.current_stage.id
            == expected
        )

        session.next()

    assert (
        session.current_stage.id
        == "persona_synthesis"
    )

    with pytest.raises(
        ValueError,
        match="must be completed",
    ):
        session.next()

    session.mark_current_stage_complete()
    session.next()

    assert (
        session.current_stage.id
        == "review"
    )


def test_creation_stage_reaches_100_only_after_completion():
    session = CreationSession(
        QuestionnaireDefinition(())
    )

    while (
        session.current_stage.id
        != "creation"
    ):
        if (
            session.current_stage.id
            in {
                "persona_synthesis",
                "review",
                "voice_setup",
            }
        ):
            session.mark_current_stage_complete()

        session.next()

    assert (
        session.creation_progress()
        .overall_percent
        == 98
    )

    session.mark_current_stage_complete()

    assert (
        session.creation_progress()
        .overall_percent
        == 100
    )


def test_snapshot_contains_both_progress_models():
    session = CreationSession(
        sample_questionnaire()
    )

    session.answer_question(
        "name",
        "Rowan",
    )

    snapshot = session.snapshot()

    assert (
        snapshot.current_stage_id
        == "basics"
    )

    assert (
        snapshot.current_question_id
        == "name"
    )

    assert (
        snapshot.section_progress
        .resolved_questions
        == 1
    )

    assert (
        snapshot.creation_progress
        .overall_percent
        > 0
    )


def test_multi_choice_enforces_minimum_selections():
    question = QuestionDefinition(
        id="core_traits",
        stage_id="personality",
        prompt="Choose core traits.",
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.temperament.traits"
        ),
        options=(
            option("curious"),
            option("private"),
            option("bold"),
            option("playful"),
        ),
        min_selections=2,
        max_selections=3,
    )

    with pytest.raises(
        ValueError,
        match="at least 2 selections",
    ):
        validate_question_answer(
            question,
            ("curious",),
        )


def test_multi_choice_enforces_maximum_selections():
    question = QuestionDefinition(
        id="core_traits",
        stage_id="personality",
        prompt="Choose core traits.",
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.temperament.traits"
        ),
        options=(
            option("curious"),
            option("private"),
            option("bold"),
            option("playful"),
        ),
        min_selections=2,
        max_selections=3,
    )

    with pytest.raises(
        ValueError,
        match="at most 3 selections",
    ):
        validate_question_answer(
            question,
            (
                "curious",
                "private",
                "bold",
                "playful",
            ),
        )


def test_multi_choice_accepts_answer_inside_bounds():
    question = QuestionDefinition(
        id="core_traits",
        stage_id="personality",
        prompt="Choose core traits.",
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.temperament.traits"
        ),
        options=(
            option("curious"),
            option("private"),
            option("bold"),
            option("playful"),
        ),
        min_selections=2,
        max_selections=3,
    )

    assert validate_question_answer(
        question,
        (
            "private",
            "curious",
            "playful",
        ),
    ) == (
        "curious",
        "private",
        "playful",
    )

def test_restore_allows_cursor_inside_completed_questionnaire_prefix():
    session = CreationSession(
        sample_questionnaire()
    )

    session.answer_question(
        "name",
        "Rowan",
    )

    session.answer_question(
        "identity",
        "A thoughtful companion.",
    )

    session.complete_current_stage()

    session.go_to_question(
        "warmth"
    )

    session.answer_question(
        "warmth",
        4,
    )

    session.answer_question(
        "humor",
        "dry",
    )

    session.complete_current_stage()

    session.go_to_question(
        "name"
    )

    snapshot = session.snapshot()

    restored = CreationSession.restore(
        sample_questionnaire(),
        current_stage_id=(
            snapshot.current_stage_id
        ),
        current_question_id=(
            snapshot.current_question_id
        ),
        answers=snapshot.answers,
        skipped_question_ids=(
            snapshot.skipped_question_ids
        ),
        completed_stage_ids=(
            snapshot.completed_stage_ids
        ),
        overall_floor=(
            session
            .creation_progress()
            .overall_fraction
        ),
    )

    assert (
        restored.current_stage.id
        == "basics"
    )

    assert (
        restored.current_question().id
        == "name"
    )

    assert set(
        restored.completed_stage_ids
    ) >= {
        "basics",
        "personality",
    }


def test_reconfirming_identical_answer_preserves_completed_stages():
    session = CreationSession(
        sample_questionnaire()
    )

    session.answer_question(
        "name",
        "Rowan",
    )

    session.answer_question(
        "identity",
        "A thoughtful companion.",
    )

    session.complete_current_stage()

    session.go_to_question(
        "warmth"
    )

    session.answer_question(
        "warmth",
        4,
    )

    session.answer_question(
        "humor",
        "dry",
    )

    session.complete_current_stage()

    session.go_to_question(
        "name"
    )

    before = (
        session.completed_stage_ids
    )

    session.answer_question(
        "name",
        "Rowan",
    )

    assert (
        session.completed_stage_ids
        == before
    )
