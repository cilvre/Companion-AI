from collections.abc import Mapping

from app.creator.flow import (
    QUESTIONNAIRE_STAGE_IDS,
)
from app.creator.mapping import (
    map_creation_session,
)
from app.creator.review import (
    CompanionCreationReview,
)
from app.creator.section_revision import (
    SectionInputSnapshot,
    SectionRevision,
)
from app.creator.section_synthesis import (
    SectionSynthesisState,
    assemble_persona_synthesis_result,
)
from app.creator.session import (
    CreationSession,
)


def _require_current_section_revisions(
    session,
    revisions,
):
    """
    Require one confirmed revision for every questionnaire stage and ensure
    each snapshot still matches the authoritative CreationSession state.
    """

    if not isinstance(
        session,
        CreationSession,
    ):
        raise TypeError(
            "session must be a CreationSession"
        )

    if not isinstance(
        revisions,
        Mapping,
    ):
        raise TypeError(
            "revisions must be a mapping"
        )

    expected_stage_ids = set(
        QUESTIONNAIRE_STAGE_IDS
    )

    if set(
        revisions
    ) != expected_stage_ids:
        raise ValueError(
            "revisions must contain every "
            "questionnaire stage exactly once"
        )

    for stage_id in QUESTIONNAIRE_STAGE_IDS:
        revision = revisions[
            stage_id
        ]

        if not isinstance(
            revision,
            SectionRevision,
        ):
            raise TypeError(
                "revisions must contain "
                "SectionRevision values"
            )

        if revision.stage_id != stage_id:
            raise ValueError(
                f"Revision mapped under {stage_id!r} "
                "belongs to stage "
                f"{revision.stage_id!r}"
            )

        questions = (
            session.questionnaire
            .questions_for_stage(
                stage_id
            )
        )

        snapshot = SectionInputSnapshot.capture(
            stage_id,
            {
                question.id: session.answers[
                    question.id
                ]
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

        if revision.snapshot != snapshot:
            raise ValueError(
                "confirmed revision for stage "
                f"{stage_id!r} is not current "
                "for the session"
            )


def build_section_review(
    session,
    revisions,
    synthesis_state,
):
    """
    Build review from the authoritative questionnaire and isolated outputs.

    No model generation, persistence, voice materialization, or filesystem
    work occurs at this boundary.
    """

    if not isinstance(
        session,
        CreationSession,
    ):
        raise TypeError(
            "session must be a CreationSession"
        )

    if not isinstance(
        synthesis_state,
        SectionSynthesisState,
    ):
        raise TypeError(
            "synthesis_state must be a "
            "SectionSynthesisState"
        )

    draft = map_creation_session(
        session
    )

    _require_current_section_revisions(
        session,
        revisions,
    )

    synthesis = (
        assemble_persona_synthesis_result(
            session.questionnaire,
            revisions,
            synthesis_state,
        )
    )

    return CompanionCreationReview(
        draft=draft,
        synthesis=synthesis,
    )
