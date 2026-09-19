import pytest

from app.creator.catalog import (
    DEFAULT_CREATOR_QUESTIONNAIRE,
)
from app.creator.flow import (
    QUESTIONNAIRE_STAGE_IDS,
)
from app.creator.questions import (
    QuestionKind,
    question_is_visible,
)
from app.creator.section_review import (
    build_section_review,
)
from app.creator.section_revision import (
    SectionInputSnapshot,
    confirm_section_revision,
)
from app.creator.section_synthesis import (
    SectionSynthesisState,
    complete_section_synthesis_task,
    execute_section_synthesis_task,
    plan_confirmed_section,
)
from app.creator.session import (
    CreationSession,
)
from app.creator.synthesis import (
    SectionSynthesisResult,
)


CONTROL_VALUES = {
    "something_else",
    "none_fit",
}


class FakeSectionSynthesisBackend:
    def __init__(
        self,
    ):
        self.requests = []

    def synthesize_section(
        self,
        request,
    ):
        self.requests.append(
            request
        )

        return SectionSynthesisResult(
            output=request.output,
            text=(
                f"{request.output.value} "
                "isolated prose."
            ),
        )


def answer_for(
    question,
):
    if question.id == "display_name":
        return "Rowan Vale"

    if question.id == "identity_concept":
        return (
            "A thoughtful, independent person "
            "with a strong curiosity about the world."
        )

    if question.kind is QuestionKind.SCALE:
        return 3

    if (
        question.kind
        is QuestionKind.SINGLE_CHOICE
    ):
        return next(
            option.value
            for option in question.options
            if option.value
            not in CONTROL_VALUES
        )

    if (
        question.kind
        is QuestionKind.MULTI_CHOICE
    ):
        count = (
            question.min_selections
            or 1
        )

        values = [
            option.value
            for option in question.options
            if option.value
            not in CONTROL_VALUES
        ]

        return tuple(
            values[:count]
        )

    return "A concrete creator answer."


def resolved_session():
    session = CreationSession(
        DEFAULT_CREATOR_QUESTIONNAIRE
    )

    for question in (
        DEFAULT_CREATOR_QUESTIONNAIRE
        .questions
    ):
        if not question_is_visible(
            question,
            session.answers,
        ):
            continue

        if question.required:
            session.answer_question(
                question.id,
                answer_for(
                    question
                ),
            )
        else:
            session.skip_question(
                question.id
            )

    return session


def confirmed_section_revisions(
    session,
):
    revisions = {}

    for stage_id in (
        QUESTIONNAIRE_STAGE_IDS
    ):
        questions = (
            session.questionnaire
            .questions_for_stage(
                stage_id
            )
        )

        snapshot = (
            SectionInputSnapshot.capture(
                stage_id,
                {
                    question.id: (
                        session.answers[
                            question.id
                        ]
                    )
                    for question
                    in questions
                    if question.id
                    in session.answers
                },
                skipped_question_ids=tuple(
                    question.id
                    for question
                    in questions
                    if question.id
                    in session.skipped_question_ids
                ),
            )
        )

        revisions[
            stage_id
        ] = confirm_section_revision(
            snapshot
        )

    return revisions


def ready_section_synthesis(
    session,
    revisions,
):
    state = SectionSynthesisState.empty()

    backend = (
        FakeSectionSynthesisBackend()
    )

    current_revisions = {}

    for stage_id in (
        QUESTIONNAIRE_STAGE_IDS
    ):
        revision = revisions[
            stage_id
        ]

        current_revisions[
            stage_id
        ] = revision

        plan = plan_confirmed_section(
            session.questionnaire,
            revision,
            current_revisions,
            state,
        )

        state = plan.state

        for task in plan.tasks:
            result = (
                execute_section_synthesis_task(
                    backend,
                    task,
                )
            )

            state = (
                complete_section_synthesis_task(
                    session.questionnaire,
                    current_revisions,
                    state,
                    task,
                    result,
                )
            )

    return (
        state,
        backend,
    )


def test_builds_review_from_isolated_section_state_without_model_call():
    session = resolved_session()

    revisions = (
        confirmed_section_revisions(
            session
        )
    )

    (
        synthesis_state,
        section_backend,
    ) = ready_section_synthesis(
        session,
        revisions,
    )

    calls_before = len(
        section_backend.requests
    )

    review = build_section_review(
        session,
        revisions,
        synthesis_state,
    )

    assert review.display_name == "Rowan Vale"

    assert (
        review.synthesis.identity
        == "identity isolated prose."
    )

    assert (
        review.synthesis.personality
        == "personality isolated prose."
    )

    assert (
        review.synthesis.conversation
        == "conversation isolated prose."
    )

    assert (
        review.synthesis.relationship
        == "relationship isolated prose."
    )

    assert (
        review.synthesis.inner_life
        == "inner_life isolated prose."
    )

    assert (
        review.synthesis.presentation
        == "presentation isolated prose."
    )

    assert len(
        section_backend.requests
    ) == calls_before


def test_section_review_requires_confirmed_starting_context():
    session = resolved_session()

    revisions = (
        confirmed_section_revisions(
            session
        )
    )

    synthesis_state, _backend = (
        ready_section_synthesis(
            session,
            revisions,
        )
    )

    del revisions[
        "starting_context"
    ]

    with pytest.raises(
        ValueError,
        match="every questionnaire stage",
    ):
        build_section_review(
            session,
            revisions,
            synthesis_state,
        )


def test_section_review_rejects_revision_not_current_for_session():
    session = resolved_session()

    revisions = (
        confirmed_section_revisions(
            session
        )
    )

    synthesis_state, _backend = (
        ready_section_synthesis(
            session,
            revisions,
        )
    )

    basics = revisions[
        "basics"
    ]

    changed_answers = (
        basics.snapshot.answer_mapping()
    )

    changed_answers[
        "display_name"
    ] = "Different Name"

    revisions[
        "basics"
    ] = confirm_section_revision(
        SectionInputSnapshot.capture(
            "basics",
            changed_answers,
            skipped_question_ids=(
                basics.snapshot
                .skipped_question_ids
            ),
        ),
        basics,
    )

    with pytest.raises(
        ValueError,
        match="basics.*not current",
    ):
        build_section_review(
            session,
            revisions,
            synthesis_state,
        )


def test_section_review_rejects_non_ready_synthesis_state():
    session = resolved_session()

    revisions = (
        confirmed_section_revisions(
            session
        )
    )

    with pytest.raises(
        ValueError,
        match="not ready",
    ):
        build_section_review(
            session,
            revisions,
            SectionSynthesisState.empty(),
        )
