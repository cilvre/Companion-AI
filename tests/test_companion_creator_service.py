import sqlite3

import pytest

from app.creator.catalog import (
    DEFAULT_CREATOR_QUESTIONNAIRE,
)
from app.creator.finalize import (
    MaterializedVoiceAsset,
)
from app.creator.questions import (
    QuestionKind,
    question_is_visible,
)
from app.creator.service import (
    CompanionCreationService,
)
from app.creator.session import (
    CreationSession,
)
from app.creator.synthesis import (
    PersonaSynthesisRequest,
    PersonaSynthesisResult,
)
from app.creator.voice_selection import (
    ClonedVoiceSelection,
    ExistingVoiceSelection,
    VoiceCloneSample,
)


CONTROL_VALUES = {
    "something_else",
    "none_fit",
}


class FakeSynthesisBackend:
    def __init__(self):
        self.requests = []

    def synthesize(
        self,
        request,
    ):
        assert isinstance(
            request,
            PersonaSynthesisRequest,
        )

        self.requests.append(
            request
        )

        return PersonaSynthesisResult(
            identity=(
                f"{request.display_name} is thoughtful "
                "and independent."
            ),
            personality=(
                "They have a distinct and internally "
                "consistent temperament."
            ),
            conversation=(
                "Their conversational style follows "
                "the structured creator choices."
            ),
            relationship=(
                "They approach connection without "
                "inventing relationship history."
            ),
            inner_life=(
                "Their values and interests give them "
                "a life beyond the immediate conversation."
            ),
            presentation=(
                "Their spoken presence follows the "
                "selected presentation qualities."
            ),
        )


class BadSynthesisBackend:
    def synthesize(
        self,
        request,
    ):
        return {
            "not": "structured"
        }


class FakeVoiceMaterializer:
    def __init__(self):
        self.selections = []

    def materialize(
        self,
        selection,
    ):
        self.selections.append(
            selection
        )

        return MaterializedVoiceAsset(
            provider_id="speech",
            voice_id="generated-rowan",
            source_upload_id=(
                selection.sample.upload_id
            ),
        )


class BadVoiceMaterializer:
    def materialize(
        self,
        selection,
    ):
        return "not-an-asset"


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


def existing_voice():
    return ExistingVoiceSelection(
        provider_id="local-speech",
        voice_id="rowan-voice",
        display_name="Rowan Voice",
    )


def clone_voice():
    return ClonedVoiceSelection(
        sample=VoiceCloneSample(
            upload_id="upload-123",
            original_filename="reference.wav",
            duration_seconds=12.0,
            media_type="audio/wav",
        ),
        permission_confirmed=True,
    )


def test_service_builds_review_from_resolved_session():
    backend = FakeSynthesisBackend()

    service = CompanionCreationService(
        backend
    )

    review = service.build_review(
        resolved_session()
    )

    assert review.display_name == "Rowan Vale"

    assert len(
        backend.requests
    ) == 1

    assert (
        backend.requests[0].display_name
        == "Rowan Vale"
    )

    assert (
        review.synthesis.identity
        == (
            "Rowan Vale is thoughtful "
            "and independent."
        )
    )


def test_build_review_does_not_choose_voice():
    service = CompanionCreationService(
        FakeSynthesisBackend()
    )

    review = service.build_review(
        resolved_session()
    )

    assert review.voice_selection is None


def test_service_rejects_invalid_synthesis_result():
    service = CompanionCreationService(
        BadSynthesisBackend()
    )

    with pytest.raises(
        TypeError,
        match="PersonaSynthesisResult",
    ):
        service.build_review(
            resolved_session()
        )


def test_regeneration_preserves_voice_selection():
    backend = FakeSynthesisBackend()

    service = CompanionCreationService(
        backend
    )

    review = (
        service.build_review(
            resolved_session()
        )
        .with_voice_selection(
            existing_voice()
        )
        .with_synthesis_edits(
            personality="A manual edit.",
        )
    )

    refreshed = service.regenerate_review(
        review
    )

    assert (
        refreshed.voice_selection
        == review.voice_selection
    )

    assert refreshed.synthesis_edited is False

    assert len(
        backend.requests
    ) == 2


def test_existing_voice_finalizes_without_materializer():
    service = CompanionCreationService(
        FakeSynthesisBackend()
    )

    review = (
        service.build_review(
            resolved_session()
        )
        .with_voice_selection(
            existing_voice()
        )
    )

    seed = service.finalize_review(
        review
    )

    assert seed.id == "rowan-vale"
    assert seed.voice_provider == "local-speech"
    assert seed.voice_name == "rowan-voice"


def test_clone_requires_materialization_backend():
    service = CompanionCreationService(
        FakeSynthesisBackend()
    )

    review = (
        service.build_review(
            resolved_session()
        )
        .with_voice_selection(
            clone_voice()
        )
    )

    with pytest.raises(
        RuntimeError,
        match="materialization backend",
    ):
        service.finalize_review(
            review
        )


def test_clone_materializer_receives_selected_sample():
    materializer = FakeVoiceMaterializer()

    service = CompanionCreationService(
        FakeSynthesisBackend(),
        voice_materializer=materializer,
    )

    review = (
        service.build_review(
            resolved_session()
        )
        .with_voice_selection(
            clone_voice()
        )
    )

    seed = service.finalize_review(
        review
    )

    assert len(
        materializer.selections
    ) == 1

    assert (
        materializer.selections[0]
        == review.voice_selection
    )

    assert seed.voice_provider == "speech"
    assert seed.voice_name == "generated-rowan"


def test_bad_voice_materializer_fails_closed():
    service = CompanionCreationService(
        FakeSynthesisBackend(),
        voice_materializer=(
            BadVoiceMaterializer()
        ),
    )

    review = (
        service.build_review(
            resolved_session()
        )
        .with_voice_selection(
            clone_voice()
        )
    )

    with pytest.raises(
        TypeError,
        match="MaterializedVoiceAsset",
    ):
        service.finalize_review(
            review
        )


def test_service_create_crosses_existing_creation_boundary(
    tmp_path,
):
    definitions_dir = (
        tmp_path
        / "definitions"
    )

    data_home = (
        tmp_path
        / "data-home"
    )

    definitions_dir.mkdir()

    service = CompanionCreationService(
        FakeSynthesisBackend()
    )

    review = (
        service.build_review(
            resolved_session()
        )
        .with_voice_selection(
            existing_voice()
        )
    )

    profile = service.create(
        review,
        definitions_dir=definitions_dir,
        data_home=data_home,
    )

    assert profile.id == "rowan-vale"
    assert profile.display_name == "Rowan Vale"

    assert (
        profile.definition_dir
        == definitions_dir
        / "rowan-vale"
    )

    assert (
        profile.data_dir
        == data_home
        / "companions"
        / "rowan-vale"
    )

    assert profile.prompt_file.is_file()
    assert profile.memory_db_path.is_file()

    with sqlite3.connect(
        profile.memory_db_path
    ) as conn:
        shared = conn.execute(
            """
            SELECT category, key, value
            FROM shared_memories
            ORDER BY category, key
            """
        ).fetchall()

    assert any(
        row[0]
        == "relationship_state"
        for row in shared
    )


def test_service_does_not_activate_created_companion(
    tmp_path,
    monkeypatch,
):
    monkeypatch.delenv(
        "COMPANION_ACTIVE_ID",
        raising=False,
    )

    definitions_dir = (
        tmp_path
        / "definitions"
    )

    data_home = (
        tmp_path
        / "data-home"
    )

    definitions_dir.mkdir()

    service = CompanionCreationService(
        FakeSynthesisBackend()
    )

    review = (
        service.build_review(
            resolved_session()
        )
        .with_voice_selection(
            existing_voice()
        )
    )

    service.create(
        review,
        definitions_dir=definitions_dir,
        data_home=data_home,
    )

    import os

    assert (
        "COMPANION_ACTIVE_ID"
        not in os.environ
    )
