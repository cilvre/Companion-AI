from app.creator.catalog import (
    BASICS_QUESTIONS,
    CONVERSATION_QUESTIONS,
    DEFAULT_CREATOR_QUESTIONNAIRE,
    OWN_LIFE_QUESTIONS,
    PERSONALITY_QUESTIONS,
    RELATIONSHIP_QUESTIONS,
    STARTING_CONTEXT_QUESTIONS,
    VOICE_PRESENTATION_QUESTIONS,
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


def test_scale_examples_use_position_wording():
    # Scale sliders render unlabeled dots, so examples must describe
    # slider positions instead of numbers (UX checklist #11).
    for question in DEFAULT_CREATOR_QUESTIONNAIRE.questions:
        if question.kind is not QuestionKind.SCALE:
            continue

        assert question.examples, question.id

        for example in question.examples:
            assert not example[0].isdigit(), (
                f"{question.id}: {example[:40]!r}"
            )

        assert any(
            example.startswith("Left — ")
            for example in question.examples
        ), question.id
        assert any(
            example.startswith("Center — ")
            for example in question.examples
        ), question.id
        assert any(
            example.startswith("Right — ")
            for example in question.examples
        ), question.id


def test_basics_have_expected_question_order():
    # The flow opens on low-friction structured picks; the freeform
    # identity question lands after them (Nov 7 review, G2).
    assert [
        item.id
        for item in BASICS_QUESTIONS
    ] == [
        "overall_presence",
        "overall_presence_other",
        "identity_concept",
        "essential_identity_detail",
        "display_name",
    ]


def test_display_name_ends_basics():
    # The name is asked at the end of the basics section, after the
    # structured presence picks and the freeform identity concept.
    basics_ids = [
        item.id
        for item in DEFAULT_CREATOR_QUESTIONNAIRE.questions
        if item.stage_id == "basics"
    ]

    assert basics_ids[-1] == "display_name"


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


def test_catalog_contains_all_questionnaire_sections():
    assert {
        item.stage_id
        for item in DEFAULT_CREATOR_QUESTIONNAIRE.questions
    } == {
        "basics",
        "personality",
        "conversation",
        "relationship",
        "own_life",
        "voice_presentation",
        "starting_context",
    }


def test_default_catalog_is_accepted_by_questionnaire_model():
    assert (
        DEFAULT_CREATOR_QUESTIONNAIRE.questions
        == (
            BASICS_QUESTIONS
            + PERSONALITY_QUESTIONS
            + CONVERSATION_QUESTIONS
            + RELATIONSHIP_QUESTIONS
            + OWN_LIFE_QUESTIONS
            + VOICE_PRESENTATION_QUESTIONS
            + STARTING_CONTEXT_QUESTIONS
        )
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


def test_conversation_question_order_varies_interaction_type():
    assert [
        item.id
        for item in CONVERSATION_QUESTIONS
    ] == [
        "conversation_texture",
        "conversation_texture_other",
        "verbosity",
        "initiative",
        "quiet_moment_instinct",
        "quiet_moment_other",
        "directness",
        "emotional_reflection",
        "question_frequency",
        "humor_frequency",
        "humor_styles",
        "humor_styles_other",
        "teasing",
        "formality",
        "language_preferences",
        "language_preferences_other",
        "distinctive_conversation",
    ]


def test_conversation_covers_all_structured_dimensions():
    expected = {
        "persona.conversation.verbosity",
        "persona.conversation.directness",
        "persona.conversation.initiative",
        "persona.conversation.question_frequency",
        "persona.conversation.humor_frequency",
        "persona.conversation.teasing",
        "persona.conversation.formality",
        "persona.conversation.emotional_reflection",
    }

    actual = {
        item.binding.path
        for item in CONVERSATION_QUESTIONS
        if item.kind is QuestionKind.SCALE
    }

    assert actual == expected


def test_conversation_is_not_only_scale_questions():
    kinds = {
        item.kind
        for item in CONVERSATION_QUESTIONS
    }

    assert QuestionKind.SCALE in kinds
    assert QuestionKind.SINGLE_CHOICE in kinds
    assert QuestionKind.MULTI_CHOICE in kinds
    assert QuestionKind.LONG_TEXT in kinds


def test_conversation_texture_is_bounded_multiselect():
    item = question(
        "conversation_texture"
    )

    assert (
        item.kind
        is QuestionKind.MULTI_CHOICE
    )

    assert item.min_selections == 2
    assert item.max_selections == 4


def test_quiet_moment_asks_for_dominant_instinct():
    item = question(
        "quiet_moment_instinct"
    )

    assert (
        item.kind
        is QuestionKind.SINGLE_CHOICE
    )

    assert "something_else" in {
        option.value
        for option in item.options
    }


def test_humor_style_is_hidden_when_humor_is_rare():
    item = question(
        "humor_styles"
    )

    assert item.condition is not None

    assert (
        item.condition.question_id
        == "humor_frequency"
    )

    assert (
        item.condition.operator
        is ConditionOperator.NOT_EQUALS
    )

    assert item.condition.value == 1


def test_humor_styles_are_bounded_multiselect():
    item = question(
        "humor_styles"
    )

    assert item.min_selections == 1
    assert item.max_selections == 3


def test_language_preferences_are_structured_separately():
    item = question(
        "language_preferences"
    )

    assert (
        item.binding.path
        == "persona.conversation.language_preferences"
    )

    assert (
        item.kind
        is QuestionKind.MULTI_CHOICE
    )

    assert item.min_selections == 1
    assert item.max_selections == 4


def test_conversation_custom_followups_depend_on_parent_questions():
    expectations = {
        "conversation_texture_other": (
            "conversation_texture",
            ConditionOperator.INCLUDES,
        ),
        "quiet_moment_other": (
            "quiet_moment_instinct",
            ConditionOperator.EQUALS,
        ),
        "humor_styles_other": (
            "humor_styles",
            ConditionOperator.INCLUDES,
        ),
        "language_preferences_other": (
            "language_preferences",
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


def test_distinctive_conversation_has_guided_freeform():
    item = question(
        "distinctive_conversation"
    )

    assert not item.required
    assert item.help_text
    assert item.guidance_note
    assert item.placeholder

    assert len(
        item.examples
    ) >= 5


def test_conversation_questions_do_not_bind_to_memory_or_context():
    for item in CONVERSATION_QUESTIONS:
        assert "memory" not in (
            item.binding.path
        )

        assert not (
            item.binding.path.startswith(
                "context."
            )
        )


def test_relationship_question_order_varies_interaction_type():
    assert [
        item.id
        for item in RELATIONSHIP_QUESTIONS
    ] == [
        "relationship_texture",
        "relationship_texture_other",
        "closeness",
        "autonomy",
        "affection_expressions",
        "affection_expressions_other",
        "affection",
        "relational_initiative",
        "disagreement_instinct",
        "disagreement_instinct_other",
        "challenge",
        "reassurance",
        "support_tendencies",
        "support_tendencies_other",
        "boundary_instincts",
        "boundary_instincts_other",
        "distinctive_relationship",
    ]


def test_relationship_covers_all_structured_dimensions():
    expected = {
        "persona.relationship.closeness",
        "persona.relationship.affection",
        "persona.relationship.reassurance",
        "persona.relationship.challenge",
        "persona.relationship.autonomy",
        "persona.relationship.relational_initiative",
    }

    actual = {
        item.binding.path
        for item in RELATIONSHIP_QUESTIONS
        if item.kind is QuestionKind.SCALE
    }

    assert actual == expected


def test_relationship_is_not_only_scale_questions():
    kinds = {
        item.kind
        for item in RELATIONSHIP_QUESTIONS
    }

    assert QuestionKind.SCALE in kinds
    assert QuestionKind.SINGLE_CHOICE in kinds
    assert QuestionKind.MULTI_CHOICE in kinds
    assert QuestionKind.LONG_TEXT in kinds


def test_relationship_texture_is_bounded_multiselect():
    item = question(
        "relationship_texture"
    )

    assert (
        item.kind
        is QuestionKind.MULTI_CHOICE
    )

    assert item.min_selections == 2
    assert item.max_selections == 4


def test_closeness_and_autonomy_are_separate_dimensions():
    closeness = question(
        "closeness"
    )

    autonomy = question(
        "autonomy"
    )

    assert (
        closeness.binding.path
        != autonomy.binding.path
    )

    assert (
        "separate dimensions"
        in autonomy.help_text
    )


def test_affection_expression_is_distinct_from_affection_level():
    expression = question(
        "affection_expressions"
    )

    level = question(
        "affection"
    )

    assert (
        expression.kind
        is QuestionKind.MULTI_CHOICE
    )

    assert (
        level.kind
        is QuestionKind.SCALE
    )


def test_disagreement_asks_for_dominant_instinct():
    item = question(
        "disagreement_instinct"
    )

    assert (
        item.kind
        is QuestionKind.SINGLE_CHOICE
    )

    assert "something_else" in {
        option.value
        for option in item.options
    }


def test_support_tendencies_are_bounded_multiselect():
    item = question(
        "support_tendencies"
    )

    assert item.min_selections == 1
    assert item.max_selections == 3

    values = {
        option.value
        for option in item.options
    }

    assert {
        "listen_first",
        "challenge_assumptions",
        "give_space",
        "stay_present",
    } <= values


def test_relationship_boundaries_have_separate_binding():
    item = question(
        "boundary_instincts"
    )

    assert (
        item.binding.path
        == "persona.relationship.boundaries"
    )

    assert item.min_selections == 2
    assert item.max_selections == 4


def test_relationship_custom_followups_depend_on_parent_questions():
    expectations = {
        "relationship_texture_other": (
            "relationship_texture",
            ConditionOperator.INCLUDES,
        ),
        "affection_expressions_other": (
            "affection_expressions",
            ConditionOperator.INCLUDES,
        ),
        "disagreement_instinct_other": (
            "disagreement_instinct",
            ConditionOperator.EQUALS,
        ),
        "support_tendencies_other": (
            "support_tendencies",
            ConditionOperator.INCLUDES,
        ),
        "boundary_instincts_other": (
            "boundary_instincts",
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


def test_relationship_guidance_protects_history_boundary():
    for question_id in (
        "relationship_texture",
        "distinctive_relationship",
    ):
        item = question(
            question_id
        )

        assert item.guidance_note
        assert (
            "Starting context"
            in item.guidance_note
        )


def test_distinctive_relationship_has_guided_freeform():
    item = question(
        "distinctive_relationship"
    )

    assert not item.required
    assert item.help_text
    assert item.guidance_note
    assert item.placeholder

    assert len(
        item.examples
    ) >= 5


def test_relationship_questions_do_not_bind_to_memory_or_context():
    for item in RELATIONSHIP_QUESTIONS:
        assert "memory" not in (
            item.binding.path
        )

        assert not (
            item.binding.path.startswith(
                "context."
            )
        )


def test_own_life_question_order_varies_interaction_type():
    assert [
        item.id
        for item in OWN_LIFE_QUESTIONS
    ] == [
        "core_values",
        "core_values_other",
        "core_motivations",
        "core_motivations_other",
        "personal_aims",
        "unstructured_time_instinct",
        "unstructured_time_other",
        "interest_themes",
        "interest_themes_other",
        "preference_signals",
        "preference_signals_other",
        "quirk_tendencies",
        "quirk_tendencies_other",
        "distinctive_inner_life",
    ]


def test_own_life_covers_all_structured_inner_life_collections():
    expected = {
        "persona.inner_life.values",
        "persona.inner_life.motivations",
        "persona.inner_life.interest_themes",
        "persona.inner_life.preferences",
        "persona.inner_life.quirks",
        "persona.inner_life.notes",
    }

    actual = {
        item.binding.path
        for item in OWN_LIFE_QUESTIONS
    }

    assert expected <= actual


def test_values_are_bounded_multiselect():
    item = question(
        "core_values"
    )

    assert (
        item.kind
        is QuestionKind.MULTI_CHOICE
    )

    assert item.min_selections == 3
    assert item.max_selections == 5


def test_values_include_different_life_orientations():
    values = {
        option.value
        for option in question(
            "core_values"
        ).options
    }

    assert {
        "freedom",
        "loyalty",
        "achievement",
        "stability",
        "privacy",
        "tradition",
        "wonder",
    } <= values


def test_motivations_are_distinct_from_values():
    values = question(
        "core_values"
    )

    motivations = question(
        "core_motivations"
    )

    assert (
        values.binding.path
        == "persona.inner_life.values"
    )

    assert (
        motivations.binding.path
        == "persona.inner_life.motivations"
    )

    assert (
        "Values describe what matters"
        in motivations.help_text
    )


def test_personal_aims_are_optional_and_future_facing():
    item = question(
        "personal_aims"
    )

    assert not item.required

    assert (
        item.kind
        is QuestionKind.LONG_TEXT
    )

    assert (
        "Future-facing"
        in item.guidance_note
    )

    assert (
        "Starting context"
        in item.guidance_note
    )


def test_unstructured_time_asks_for_dominant_instinct():
    item = question(
        "unstructured_time_instinct"
    )

    assert (
        item.kind
        is QuestionKind.SINGLE_CHOICE
    )

    assert "something_else" in {
        option.value
        for option in item.options
    }


def test_interests_are_broad_bounded_multiselect():
    item = question(
        "interest_themes"
    )

    assert (
        item.kind
        is QuestionKind.MULTI_CHOICE
    )

    assert item.min_selections == 3
    assert item.max_selections == 6

    assert len(
        item.options
    ) >= 15


def test_preferences_allow_contrasting_choices():
    item = question(
        "preference_signals"
    )

    values = {
        option.value
        for option in item.options
    }

    assert {
        "quiet_places",
        "lively_atmosphere",
        "familiar_routines",
        "novelty",
        "beautiful_things",
        "useful_things",
    } <= values

    assert item.min_selections == 3
    assert item.max_selections == 5


def test_quirks_are_optional_not_required_personality_decoration():
    item = question(
        "quirk_tendencies"
    )

    assert not item.required
    assert item.max_selections == 3

    assert (
        "does not need"
        in item.help_text
    )


def test_own_life_custom_followups_depend_on_parent_questions():
    expectations = {
        "core_values_other": (
            "core_values",
            ConditionOperator.INCLUDES,
        ),
        "core_motivations_other": (
            "core_motivations",
            ConditionOperator.INCLUDES,
        ),
        "unstructured_time_other": (
            "unstructured_time_instinct",
            ConditionOperator.EQUALS,
        ),
        "interest_themes_other": (
            "interest_themes",
            ConditionOperator.INCLUDES,
        ),
        "preference_signals_other": (
            "preference_signals",
            ConditionOperator.INCLUDES,
        ),
        "quirk_tendencies_other": (
            "quirk_tendencies",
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


def test_distinctive_inner_life_has_guided_freeform():
    item = question(
        "distinctive_inner_life"
    )

    assert not item.required
    assert item.help_text
    assert item.guidance_note
    assert item.placeholder

    assert len(
        item.examples
    ) >= 5


def test_own_life_keeps_biography_out_of_persona():
    for question_id in (
        "personal_aims",
        "distinctive_inner_life",
    ):
        item = question(
            question_id
        )

        assert (
            "Starting context"
            in item.guidance_note
        )


def test_own_life_questions_do_not_bind_to_memory_or_context():
    for item in OWN_LIFE_QUESTIONS:
        assert "memory" not in (
            item.binding.path
        )

        assert not (
            item.binding.path.startswith(
                "context."
            )
        )


def test_voice_presentation_question_order_is_compact():
    assert [
        item.id
        for item in VOICE_PRESENTATION_QUESTIONS
    ] == [
        "vocal_presentation",
        "vocal_presentation_other",
        "voice_qualities",
        "voice_qualities_other",
        "vocal_energy",
        "speaking_pace",
        "speaking_pace_other",
        "accent_or_vocal_character",
        "distinctive_voice",
    ]


def test_voice_qualities_are_bounded_multiselect():
    item = question(
        "voice_qualities"
    )

    assert (
        item.kind
        is QuestionKind.MULTI_CHOICE
    )

    assert item.min_selections == 2
    assert item.max_selections == 4


def test_voice_qualities_offer_contrasting_sound_profiles():
    values = {
        option.value
        for option in question(
            "voice_qualities"
        ).options
    }

    assert {
        "warm",
        "bright",
        "grounded",
        "soft",
        "crisp",
        "textured",
        "resonant",
        "energetic",
        "understated",
        "expressive",
    } <= values


def test_vocal_energy_is_distinct_from_personality_energy():
    item = question(
        "vocal_energy"
    )

    assert (
        item.kind
        is QuestionKind.SCALE
    )

    assert (
        item.binding.path
        == "presentation.vocal_energy"
    )

    assert (
        "delivery, not personality"
        in item.help_text
    )


def test_speaking_pace_asks_for_dominant_baseline():
    item = question(
        "speaking_pace"
    )

    assert (
        item.kind
        is QuestionKind.SINGLE_CHOICE
    )

    assert "adaptive" in {
        option.value
        for option in item.options
    }


def test_accent_notes_are_optional_and_non_stereotyping():
    item = question(
        "accent_or_vocal_character"
    )

    assert not item.required
    assert item.guidance_note

    assert (
        "stereotype"
        in item.guidance_note
    )


def test_actual_voice_is_not_hard_coded_into_static_catalog():
    binding_paths = {
        item.binding.path
        for item in VOICE_PRESENTATION_QUESTIONS
    }

    assert (
        "presentation.voice_name"
        not in binding_paths
    )

    assert (
        "presentation.voice_provider"
        not in binding_paths
    )


def test_voice_custom_followups_depend_on_parent_questions():
    expectations = {
        "vocal_presentation_other": (
            "vocal_presentation",
            ConditionOperator.EQUALS,
        ),
        "voice_qualities_other": (
            "voice_qualities",
            ConditionOperator.INCLUDES,
        ),
        "speaking_pace_other": (
            "speaking_pace",
            ConditionOperator.EQUALS,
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


def test_distinctive_voice_has_guided_freeform():
    item = question(
        "distinctive_voice"
    )

    assert not item.required
    assert item.help_text
    assert item.guidance_note
    assert item.placeholder

    assert len(
        item.examples
    ) >= 4


def test_voice_presentation_does_not_bind_to_persona_or_memory():
    for item in VOICE_PRESENTATION_QUESTIONS:
        assert (
            item.binding.path.startswith(
                "presentation."
            )
        )

        assert "memory" not in (
            item.binding.path
        )


def test_starting_context_question_order_is_domain_explicit():
    assert [
        item.id
        for item in STARTING_CONTEXT_QUESTIONS
    ] == [
        "starting_relationship",
        "starting_relationship_other",
        "initial_user_facts",
        "initial_companion_facts",
        "shared_history",
        "ongoing_shared_context",
        "additional_user_context",
    ]


def test_starting_context_uses_only_context_bindings():
    for item in STARTING_CONTEXT_QUESTIONS:
        assert (
            item.binding.path.startswith(
                "context."
            )
        )


def test_starting_context_has_explicit_fact_domains():
    binding_paths = {
        item.binding.path
        for item in STARTING_CONTEXT_QUESTIONS
    }

    assert {
        "context.relationship_state",
        "context.user_facts",
        "context.companion_facts",
        "context.shared_history",
        "context.shared_context",
    } <= binding_paths


def test_relationship_state_is_required_but_history_is_optional():
    relationship = question(
        "starting_relationship"
    )

    history = question(
        "shared_history"
    )

    assert relationship.required
    assert not history.required


def test_shared_history_is_hidden_for_first_meeting():
    item = question(
        "shared_history"
    )

    assert item.condition is not None

    assert (
        item.condition.question_id
        == "starting_relationship"
    )

    assert (
        item.condition.operator
        is ConditionOperator.NOT_EQUALS
    )

    assert (
        item.condition.value
        == "first_meeting"
    )


def test_ongoing_context_is_hidden_for_first_meeting():
    item = question(
        "ongoing_shared_context"
    )

    assert item.condition is not None

    assert (
        item.condition.question_id
        == "starting_relationship"
    )

    assert (
        item.condition.operator
        is ConditionOperator.NOT_EQUALS
    )

    assert (
        item.condition.value
        == "first_meeting"
    )


def test_companion_canon_is_optional_and_explicit():
    item = question(
        "initial_companion_facts"
    )

    assert not item.required

    assert (
        item.binding.path
        == "context.companion_facts"
    )

    assert (
        "companion canon"
        in item.guidance_note
    )


def test_user_context_is_not_persona_configuration():
    for question_id in (
        "initial_user_facts",
        "additional_user_context",
    ):
        item = question(
            question_id
        )

        assert (
            item.binding.path
            == "context.user_facts"
        )

        assert not (
            item.binding.path.startswith(
                "persona."
            )
        )


def test_starting_context_does_not_require_invented_history():
    for question_id in (
        "initial_user_facts",
        "initial_companion_facts",
        "shared_history",
        "ongoing_shared_context",
        "additional_user_context",
    ):
        assert not question(
            question_id
        ).required


def test_first_meeting_session_hides_shared_history_fields():
    from app.creator.session import CreationSession

    session = CreationSession(
        DEFAULT_CREATOR_QUESTIONNAIRE
    )

    session.go_to_question(
        "starting_relationship"
    )

    session.answer_question(
        "starting_relationship",
        "first_meeting",
    )

    visible_ids = {
        item.id
        for item in session.visible_questions()
    }

    assert "shared_history" not in visible_ids
    assert "ongoing_shared_context" not in visible_ids

    assert "initial_user_facts" in visible_ids
    assert "initial_companion_facts" in visible_ids


def test_existing_relationship_session_reveals_shared_context():
    from app.creator.session import CreationSession

    session = CreationSession(
        DEFAULT_CREATOR_QUESTIONNAIRE
    )

    session.go_to_question(
        "starting_relationship"
    )

    session.answer_question(
        "starting_relationship",
        "familiar",
    )

    visible_ids = {
        item.id
        for item in session.visible_questions()
    }

    assert "shared_history" in visible_ids
    assert "ongoing_shared_context" in visible_ids


def test_starting_context_preserves_persona_memory_boundary():
    for item in STARTING_CONTEXT_QUESTIONS:
        assert not (
            item.binding.path.startswith(
                "persona."
            )
        )

        assert not (
            item.binding.path.startswith(
                "presentation."
            )
        )
