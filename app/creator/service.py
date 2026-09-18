from collections.abc import Mapping
from pathlib import Path
from typing import (
    Protocol,
    runtime_checkable,
)

from app.companion_creation import (
    create_companion,
)
from app.creator.finalize import (
    MaterializedVoiceAsset,
    finalize_creation_review,
)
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
from app.creator.synthesis import (
    PersonaSynthesisBackend,
    PersonaSynthesisRequest,
    PersonaSynthesisResult,
)
from app.creator.voice_selection import (
    ClonedVoiceSelection,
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


@runtime_checkable
class VoiceMaterializationBackend(
    Protocol,
):
    """
    Backend-neutral contract for turning one selected cloning sample
    into a concrete voice asset.

    Upload storage, audio conversion, backend APIs, and generated voice
    naming all live behind this boundary.
    """

    def materialize(
        self,
        selection: ClonedVoiceSelection,
    ) -> MaterializedVoiceAsset:
        ...


class CompanionCreationService:
    """
    Orchestrates companion creation without knowing any particular
    synthesis model or speech backend.

    Questionnaire/domain logic stays in the pure creator modules.
    Persistence remains owned by create_companion().
    """

    def __init__(
        self,
        synthesis_backend,
        *,
        voice_materializer=None,
    ):
        if not isinstance(
            synthesis_backend,
            PersonaSynthesisBackend,
        ):
            raise TypeError(
                "synthesis_backend must implement "
                "PersonaSynthesisBackend"
            )

        if (
            voice_materializer is not None
            and not isinstance(
                voice_materializer,
                VoiceMaterializationBackend,
            )
        ):
            raise TypeError(
                "voice_materializer must implement "
                "VoiceMaterializationBackend"
            )

        self._synthesis_backend = (
            synthesis_backend
        )

        self._voice_materializer = (
            voice_materializer
        )

    def build_review(
        self,
        session,
    ):
        """
        Map one fully resolved questionnaire session, synthesize its
        persona, and return an editable review.

        No persistence or voice materialization occurs here.
        """

        if not isinstance(
            session,
            CreationSession,
        ):
            raise TypeError(
                "session must be a CreationSession"
            )

        draft = map_creation_session(
            session
        )

        request = (
            PersonaSynthesisRequest.from_draft(
                draft
            )
        )

        synthesis = (
            self._synthesis_backend.synthesize(
                request
            )
        )

        if not isinstance(
            synthesis,
            PersonaSynthesisResult,
        ):
            raise TypeError(
                "synthesis backend must return "
                "PersonaSynthesisResult"
            )

        return CompanionCreationReview(
            draft=draft,
            synthesis=synthesis,
        )

    def build_section_review(
        self,
        session,
        revisions,
        synthesis_state,
    ):
        """
        Build editable review from already-generated isolated sections.

        This boundary performs no model generation. The structured draft
        comes from the fully resolved session, while synthesized prose is
        deterministically assembled only from READY, current section
        generations.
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

        # Mapping first preserves the existing requirement that the
        # questionnaire itself be fully and validly resolved.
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

    def regenerate_review(
        self,
        review,
    ):
        """
        Run persona synthesis again from the authoritative structured
        draft while preserving review data such as the voice choice.

        A regenerated result clears the manual synthesis-edit flag
        through CompanionCreationReview.with_synthesis_result().
        """

        if not isinstance(
            review,
            CompanionCreationReview,
        ):
            raise TypeError(
                "review must be a CompanionCreationReview"
            )

        request = (
            PersonaSynthesisRequest.from_draft(
                review.draft
            )
        )

        synthesis = (
            self._synthesis_backend.synthesize(
                request
            )
        )

        if not isinstance(
            synthesis,
            PersonaSynthesisResult,
        ):
            raise TypeError(
                "synthesis backend must return "
                "PersonaSynthesisResult"
            )

        return review.with_synthesis_result(
            synthesis
        )

    def finalize_review(
        self,
        review,
        *,
        companion_id=None,
    ):
        """
        Produce a persistence-ready CompanionSeed.

        Existing voices are already concrete. A cloned voice is
        materialized only here, immediately before finalization.
        """

        if not isinstance(
            review,
            CompanionCreationReview,
        ):
            raise TypeError(
                "review must be a CompanionCreationReview"
            )

        materialized_voice = None

        if isinstance(
            review.voice_selection,
            ClonedVoiceSelection,
        ):
            if self._voice_materializer is None:
                raise RuntimeError(
                    "A voice materialization backend is "
                    "required for cloned voice selection"
                )

            materialized_voice = (
                self._voice_materializer.materialize(
                    review.voice_selection
                )
            )

            if not isinstance(
                materialized_voice,
                MaterializedVoiceAsset,
            ):
                raise TypeError(
                    "voice materialization backend must "
                    "return MaterializedVoiceAsset"
                )

        return finalize_creation_review(
            review,
            companion_id=companion_id,
            materialized_voice=materialized_voice,
        )

    def create(
        self,
        review,
        *,
        companion_id=None,
        definitions_dir: Path | None = None,
        data_home: Path | None = None,
    ):
        """
        Cross the final persistence boundary and create the companion.

        Collision validation and transactional filesystem/database
        creation remain authoritative in create_companion().
        """

        seed = self.finalize_review(
            review,
            companion_id=companion_id,
        )

        return create_companion(
            seed,
            definitions_dir=definitions_dir,
            data_home=data_home,
        )
