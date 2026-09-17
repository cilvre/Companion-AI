import pytest

from app.creator.questions import (
    AnswerBinding,
    BindingMode,
    ConditionOperator,
    QuestionCondition,
    QuestionDefinition,
    QuestionnaireDefinition,
    QuestionKind,
    QuestionOption,
    condition_matches,
)


def option(
    value,
    label=None,
):
    return QuestionOption(
        value=value,
        label=label or value.title(),
    )


def test_scale_question_can_bind_to_persona_dimension():
    question = QuestionDefinition(
        id="warmth",
        stage_id="personality",
        prompt="How naturally warm should they be?",
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            "persona.temperament.warmth"
        ),
        scale_min_label="Reserved",
        scale_max_label="Very warm",
    )

    assert (
        question.binding.path
        == "persona.temperament.warmth"
    )

    assert (
        question.kind
        is QuestionKind.SCALE
    )


def test_choice_question_requires_options():
    with pytest.raises(
        ValueError,
        match="at least two options",
    ):
        QuestionDefinition(
            id="energy",
            stage_id="personality",
            prompt="Choose an energy.",
            kind=QuestionKind.SINGLE_CHOICE,
            binding=AnswerBinding(
                "persona.temperament.notes"
            ),
        )


def test_choice_option_values_are_unique():
    with pytest.raises(
        ValueError,
        match="unique",
    ):
        QuestionDefinition(
            id="energy",
            stage_id="personality",
            prompt="Choose an energy.",
            kind=QuestionKind.SINGLE_CHOICE,
            binding=AnswerBinding(
                "persona.temperament.notes"
            ),
            options=(
                option("quiet"),
                option("quiet"),
            ),
        )


def test_non_choice_question_rejects_options():
    with pytest.raises(
        ValueError,
        match="Only choice questions",
    ):
        QuestionDefinition(
            id="summary",
            stage_id="basics",
            prompt="Describe them.",
            kind=QuestionKind.LONG_TEXT,
            binding=AnswerBinding(
                "persona.identity_summary"
            ),
            options=(
                option("one"),
                option("two"),
            ),
        )


def test_multi_choice_can_extend_collection():
    question = QuestionDefinition(
        id="values",
        stage_id="own_life",
        prompt="Which values matter to them?",
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.inner_life.values",
            mode=BindingMode.EXTEND,
        ),
        options=(
            option("curiosity"),
            option("loyalty"),
            option("independence"),
        ),
    )

    assert (
        question.binding.mode
        is BindingMode.EXTEND
    )


def test_scale_cannot_extend_collection():
    with pytest.raises(
        ValueError,
        match="Scale questions cannot extend",
    ):
        QuestionDefinition(
            id="warmth",
            stage_id="personality",
            prompt="Warmth?",
            kind=QuestionKind.SCALE,
            binding=AnswerBinding(
                "persona.temperament.traits",
                mode=BindingMode.EXTEND,
            ),
        )


def test_question_stage_must_be_questionnaire_stage():
    with pytest.raises(
        ValueError,
        match="not a questionnaire stage",
    ):
        QuestionDefinition(
            id="review_choice",
            stage_id="review",
            prompt="Ready?",
            kind=QuestionKind.SHORT_TEXT,
            binding=AnswerBinding(
                "persona.temperament.notes"
            ),
        )


def test_conditions_support_equals():
    condition = QuestionCondition(
        question_id="humor_style",
        operator=ConditionOperator.EQUALS,
        value="playful",
    )

    assert condition_matches(
        condition,
        {
            "humor_style": "playful",
        },
    )

    assert not condition_matches(
        condition,
        {
            "humor_style": "dry",
        },
    )


def test_conditions_support_multi_choice_membership():
    condition = QuestionCondition(
        question_id="interests",
        operator=ConditionOperator.INCLUDES,
        value="music",
    )

    assert condition_matches(
        condition,
        {
            "interests": (
                "music",
                "books",
            ),
        },
    )


def test_missing_condition_answer_is_not_visible():
    condition = QuestionCondition(
        question_id="humor_style",
        operator=ConditionOperator.EQUALS,
        value="playful",
    )

    assert not condition_matches(
        condition,
        {},
    )


def test_questionnaire_rejects_duplicate_ids():
    first = QuestionDefinition(
        id="warmth",
        stage_id="personality",
        prompt="Warmth?",
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            "persona.temperament.warmth"
        ),
    )

    second = QuestionDefinition(
        id="warmth",
        stage_id="conversation",
        prompt="Again?",
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            "persona.conversation.directness"
        ),
    )

    with pytest.raises(
        ValueError,
        match="Duplicate question id",
    ):
        QuestionnaireDefinition(
            (
                first,
                second,
            )
        )


def test_condition_must_reference_earlier_question():
    dependent = QuestionDefinition(
        id="humor_details",
        stage_id="conversation",
        prompt="What kind?",
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "persona.conversation.style_notes",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="uses_humor",
            operator=ConditionOperator.EQUALS,
            value="yes",
        ),
    )

    source = QuestionDefinition(
        id="uses_humor",
        stage_id="conversation",
        prompt="Use humor?",
        kind=QuestionKind.SINGLE_CHOICE,
        binding=AnswerBinding(
            "persona.conversation.style_notes"
        ),
        options=(
            option("yes"),
            option("no"),
        ),
    )

    with pytest.raises(
        ValueError,
        match="earlier question",
    ):
        QuestionnaireDefinition(
            (
                dependent,
                source,
            )
        )


def test_visible_questions_follow_answers():
    source = QuestionDefinition(
        id="humor_style",
        stage_id="conversation",
        prompt="Humor style?",
        kind=QuestionKind.SINGLE_CHOICE,
        binding=AnswerBinding(
            "persona.conversation.style_notes"
        ),
        options=(
            option("dry"),
            option("playful"),
        ),
    )

    dependent = QuestionDefinition(
        id="teasing_level",
        stage_id="conversation",
        prompt="How much teasing?",
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            "persona.conversation.teasing"
        ),
        condition=QuestionCondition(
            question_id="humor_style",
            operator=ConditionOperator.EQUALS,
            value="playful",
        ),
    )

    questionnaire = QuestionnaireDefinition(
        (
            source,
            dependent,
        )
    )

    assert questionnaire.visible_questions(
        "conversation",
        {},
    ) == (
        source,
    )

    assert questionnaire.visible_questions(
        "conversation",
        {
            "humor_style": "playful",
        },
    ) == (
        source,
        dependent,
    )


def test_question_examples_are_normalized():
    question = QuestionDefinition(
        id="distinctive_quality",
        stage_id="personality",
        prompt="What makes them distinctive?",
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "persona.temperament.notes"
        ),
        help_text=(
            "Use this for personality details "
            "that do not fit elsewhere."
        ),
        examples=(
            "  Quiet at first, but becomes animated "
            "when interested.  ",
            "Confident   without needing to dominate.",
        ),
        required=False,
    )

    assert question.examples == (
        (
            "Quiet at first, but becomes animated "
            "when interested."
        ),
        "Confident without needing to dominate.",
    )


def test_question_examples_reject_blank_entries():
    with pytest.raises(
        ValueError,
        match="examples cannot contain blank",
    ):
        QuestionDefinition(
            id="distinctive_quality",
            stage_id="personality",
            prompt="What makes them distinctive?",
            kind=QuestionKind.LONG_TEXT,
            binding=AnswerBinding(
                "persona.temperament.notes"
            ),
            examples=(
                "A real example.",
                "   ",
            ),
            required=False,
        )


def test_question_guidance_fields_are_normalized():
    question = QuestionDefinition(
        id="distinctive_quality",
        stage_id="personality",
        prompt="What makes them distinctive?",
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "persona.temperament.notes"
        ),
        help_text=(
            "  Think about the things you would "
            "notice over time. "
        ),
        guidance_note=(
            " Personality belongs here; "
            "shared events belong later. "
        ),
        placeholder=(
            "  Describe something uniquely theirs... "
        ),
        required=False,
    )

    assert question.help_text == (
        "Think about the things you would notice "
        "over time."
    )

    assert question.guidance_note == (
        "Personality belongs here; "
        "shared events belong later."
    )

    assert question.placeholder == (
        "Describe something uniquely theirs..."
    )


def test_multi_choice_can_define_selection_bounds():
    question = QuestionDefinition(
        id="core_traits",
        stage_id="personality",
        prompt="Which qualities feel central?",
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.temperament.traits",
            mode=BindingMode.EXTEND,
        ),
        options=(
            option("curious"),
            option("private"),
            option("bold"),
            option("playful"),
            option("patient"),
        ),
        min_selections=2,
        max_selections=4,
    )

    assert question.min_selections == 2
    assert question.max_selections == 4


def test_selection_bounds_only_apply_to_multi_choice():
    with pytest.raises(
        ValueError,
        match="only be used with multi-choice",
    ):
        QuestionDefinition(
            id="warmth",
            stage_id="personality",
            prompt="Warmth?",
            kind=QuestionKind.SCALE,
            binding=AnswerBinding(
                "persona.temperament.warmth"
            ),
            min_selections=1,
        )


def test_multi_choice_rejects_invalid_selection_range():
    with pytest.raises(
        ValueError,
        match="cannot exceed max_selections",
    ):
        QuestionDefinition(
            id="core_traits",
            stage_id="personality",
            prompt="Which qualities feel central?",
            kind=QuestionKind.MULTI_CHOICE,
            binding=AnswerBinding(
                "persona.temperament.traits",
                mode=BindingMode.EXTEND,
            ),
            options=(
                option("curious"),
                option("private"),
                option("bold"),
            ),
            min_selections=3,
            max_selections=2,
        )


def test_selection_bound_cannot_exceed_option_count():
    with pytest.raises(
        ValueError,
        match="number of available options",
    ):
        QuestionDefinition(
            id="core_traits",
            stage_id="personality",
            prompt="Which qualities feel central?",
            kind=QuestionKind.MULTI_CHOICE,
            binding=AnswerBinding(
                "persona.temperament.traits",
                mode=BindingMode.EXTEND,
            ),
            options=(
                option("curious"),
                option("private"),
                option("bold"),
            ),
            max_selections=4,
        )
