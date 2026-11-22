from dataclasses import replace

import pytest

from app.creator.catalog import (
    DEFAULT_CREATOR_QUESTIONNAIRE,
)
from app.creator.mapping import (
    QuestionnaireMappingError,
    map_questionnaire_answers,
)
from app.creator.output_provenance import (
    derive_output_provenance,
)
from app.creator.questions import (
    ConditionOperator,
    QuestionCondition,
    QuestionKind,
    QuestionnaireDefinition,
    question_is_visible,
)
from app.creator.section_ownership import (
    SYNTHESIS_INPUT_PATHS,
    SynthesisOutput,
    binding_owner,
)
from app.creator.section_revision import (
    SectionInputSnapshot,
    SectionRevision,
    confirm_section_revision,
)
from app.creator.session import (
    validate_question_answer,
)


CONTROL_VALUES = {
    "something_else",
    "none_fit",
}


def _default_answer(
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
            for option
            in question.options
            if option.value
            not in CONTROL_VALUES
        )

    if (
        question.kind
        is QuestionKind.MULTI_CHOICE
    ):
        available = [
            option.value
            for option
            in question.options
            if option.value
            not in CONTROL_VALUES
        ]

        count = (
            question.min_selections
            or 1
        )

        return tuple(
            available[
                :count
            ]
        )

    if question.kind in (
        QuestionKind.SHORT_TEXT,
        QuestionKind.LONG_TEXT,
    ):
        return (
            f"{question.id} detail"
        )

    raise RuntimeError(
        "Unhandled question kind"
    )


def resolved_answers(
    *,
    overrides=None,
):
    overrides = dict(
        overrides
        or {}
    )

    answers = {}
    normalized = {}

    for question in (
        DEFAULT_CREATOR_QUESTIONNAIRE
        .questions
    ):
        if not question_is_visible(
            question,
            normalized,
        ):
            continue

        raw = overrides.get(
            question.id,
            _default_answer(
                question
            ),
        )

        value = (
            validate_question_answer(
                question,
                raw,
            )
        )

        answers[
            question.id
        ] = value

        normalized[
            question.id
        ] = value

    return answers


def revisions_for_output(
    output,
    answers,
    *,
    revision_numbers=None,
):
    revision_numbers = dict(
        revision_numbers
        or {}
    )

    stages = {
        binding_owner(
            path
        )
        for path
        in SYNTHESIS_INPUT_PATHS[
            output
        ]
    }

    revisions = {}

    for stage_id in stages:
        stage_answers = {
            question.id: answers[
                question.id
            ]
            for question
            in (
                DEFAULT_CREATOR_QUESTIONNAIRE
                .questions_for_stage(
                    stage_id
                )
            )
            if question.id
            in answers
        }

        snapshot = (
            SectionInputSnapshot.capture(
                stage_id,
                stage_answers,
            )
        )

        number = (
            revision_numbers.get(
                stage_id,
                1,
            )
        )

        revisions[
            stage_id
        ] = SectionRevision(
            number=number,
            snapshot=snapshot,
        )

    return revisions


def provenance_values(
    provenance,
):
    return {
        binding.path: binding.value
        for source
        in provenance.sources
        for binding
        in source.bindings
    }


def draft_value(
    draft,
    path,
):
    if path == "identity.display_name":
        return draft.display_name

    if path == "persona.identity_summary":
        return (
            draft.persona
            .identity_summary
        )

    if path == "persona.identity_notes":
        return (
            draft.persona
            .identity_notes
        )

    groups = (
        (
            "persona.temperament.",
            draft.persona.temperament,
        ),
        (
            "persona.conversation.",
            draft.persona.conversation,
        ),
        (
            "persona.relationship.",
            draft.persona.relationship,
        ),
        (
            "persona.inner_life.",
            draft.persona.inner_life,
        ),
        (
            "presentation.",
            draft.presentation,
        ),
    )

    for prefix, value in groups:
        if path.startswith(
            prefix
        ):
            return getattr(
                value,
                path[
                    len(
                        prefix
                    ):
                ],
            )

    raise AssertionError(
        f"Unhandled draft path: {path}"
    )


@pytest.mark.parametrize(
    "output",
    tuple(
        SynthesisOutput
    ),
)
def test_provenance_matches_full_draft_semantics(
    output,
):
    answers = resolved_answers()

    draft = map_questionnaire_answers(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        answers,
    )

    provenance = (
        derive_output_provenance(
            DEFAULT_CREATOR_QUESTIONNAIRE,
            output,
            revisions_for_output(
                output,
                answers,
            ),
        )
    )

    assert provenance_values(
        provenance
    ) == {
        path: draft_value(
            draft,
            path,
        )
        for path
        in SYNTHESIS_INPUT_PATHS[
            output
        ]
    }


def test_personality_maps_control_and_freeform_semantics():
    answers = resolved_answers(
        overrides={
            "overall_presence": (
                "quiet",
                "something_else",
            ),
            "overall_presence_other": (
                "Watchful"
            ),
        },
    )

    provenance = (
        derive_output_provenance(
            DEFAULT_CREATOR_QUESTIONNAIRE,
            SynthesisOutput.PERSONALITY,
            revisions_for_output(
                SynthesisOutput.PERSONALITY,
                answers,
            ),
        )
    )

    values = provenance_values(
        provenance
    )

    assert values[
        "persona.temperament.presence_traits"
    ] == (
        "Quiet",
        "Watchful",
    )


def test_irrelevant_basics_change_does_not_change_personality_inputs():
    first_answers = resolved_answers(
        overrides={
            "essential_identity_detail": (
                "Protective of autonomy."
            ),
        },
    )

    second_answers = resolved_answers(
        overrides={
            "essential_identity_detail": (
                "Strongly duty-oriented."
            ),
        },
    )

    first = derive_output_provenance(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        SynthesisOutput.PERSONALITY,
        revisions_for_output(
            SynthesisOutput.PERSONALITY,
            first_answers,
        ),
    )

    second = derive_output_provenance(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        SynthesisOutput.PERSONALITY,
        revisions_for_output(
            SynthesisOutput.PERSONALITY,
            second_answers,
            revision_numbers={
                "basics": 2,
            },
        ),
    )

    assert first != second
    assert first.same_inputs(
        second
    )


def test_presence_change_changes_personality_inputs():
    first_answers = resolved_answers(
        overrides={
            "overall_presence": (
                "quiet",
            ),
        },
    )

    second_answers = resolved_answers(
        overrides={
            "overall_presence": (
                "energetic",
            ),
        },
    )

    first = derive_output_provenance(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        SynthesisOutput.PERSONALITY,
        revisions_for_output(
            SynthesisOutput.PERSONALITY,
            first_answers,
        ),
    )

    second = derive_output_provenance(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        SynthesisOutput.PERSONALITY,
        revisions_for_output(
            SynthesisOutput.PERSONALITY,
            second_answers,
            revision_numbers={
                "basics": 2,
            },
        ),
    )

    assert not first.same_inputs(
        second
    )


def test_revision_number_only_does_not_change_inputs():
    answers = resolved_answers()

    first = derive_output_provenance(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        SynthesisOutput.IDENTITY,
        revisions_for_output(
            SynthesisOutput.IDENTITY,
            answers,
        ),
    )

    second = derive_output_provenance(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        SynthesisOutput.IDENTITY,
        revisions_for_output(
            SynthesisOutput.IDENTITY,
            answers,
            revision_numbers={
                "basics": 7,
            },
        ),
    )

    assert first != second
    assert first.same_inputs(
        second
    )


def test_missing_required_revision_fails_closed():
    answers = resolved_answers()

    with pytest.raises(
        ValueError,
        match="required source stages",
    ):
        derive_output_provenance(
            DEFAULT_CREATOR_QUESTIONNAIRE,
            SynthesisOutput.PERSONALITY,
            {
                "personality": (
                    revisions_for_output(
                        SynthesisOutput.PERSONALITY,
                        answers,
                    )[
                        "personality"
                    ]
                ),
            },
        )


def test_revision_key_must_match_revision_stage():
    answers = resolved_answers()

    revisions = revisions_for_output(
        SynthesisOutput.IDENTITY,
        answers,
    )

    basics = revisions["basics"]

    wrong = SectionRevision(
        number=basics.number,
        snapshot=replace(
            basics.snapshot,
            stage_id="personality",
        ),
    )

    with pytest.raises(
        ValueError,
        match="belongs to stage",
    ):
        derive_output_provenance(
            DEFAULT_CREATOR_QUESTIONNAIRE,
            SynthesisOutput.IDENTITY,
            {
                "basics": wrong,
                "naming": revisions["naming"],
            },
        )


def test_cross_output_condition_dependency_fails_closed():
    questionnaire = (
        DEFAULT_CREATOR_QUESTIONNAIRE
    )

    target = questionnaire.question(
        "essential_identity_detail"
    )

    invalid = replace(
        target,
        condition=QuestionCondition(
            question_id=(
                "overall_presence"
            ),
            operator=(
                ConditionOperator
                .INCLUDES
            ),
            value="quiet",
        ),
    )

    questionnaire = (
        QuestionnaireDefinition(
            questions=tuple(
                invalid
                if question.id
                == target.id
                else question
                for question
                in questionnaire.questions
            )
        )
    )

    answers = resolved_answers()

    with pytest.raises(
        QuestionnaireMappingError,
        match="different synthesis output",
    ):
        derive_output_provenance(
            questionnaire,
            SynthesisOutput.IDENTITY,
            revisions_for_output(
                SynthesisOutput.IDENTITY,
                answers,
            ),
        )


def test_cross_stage_condition_dependency_fails_closed():
    questionnaire = (
        DEFAULT_CREATOR_QUESTIONNAIRE
    )

    target = questionnaire.question(
        "distinctive_personality"
    )

    invalid = replace(
        target,
        condition=QuestionCondition(
            question_id=(
                "identity_concept"
            ),
            operator=(
                ConditionOperator
                .NOT_EQUALS
            ),
            value="impossible_value",
        ),
    )

    questionnaire = (
        QuestionnaireDefinition(
            questions=tuple(
                invalid
                if question.id
                == target.id
                else question
                for question
                in questionnaire.questions
            )
        )
    )

    answers = resolved_answers()

    with pytest.raises(
        QuestionnaireMappingError,
        match="crosses questionnaire stages",
    ):
        derive_output_provenance(
            questionnaire,
            SynthesisOutput.PERSONALITY,
            revisions_for_output(
                SynthesisOutput.PERSONALITY,
                answers,
            ),
        )
