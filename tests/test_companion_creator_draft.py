import json
from dataclasses import replace
from datetime import (
    datetime,
    timezone,
)
from uuid import uuid4

import pytest

from app.creator.catalog import (
    DEFAULT_CREATOR_QUESTIONNAIRE,
)
from app.creator.creator_draft import (
    CREATOR_DRAFT_SCHEMA_VERSION,
    CreatorDraft,
    CreatorDraftSessionState,
)
from app.creator.flow import (
    DEFAULT_CREATION_STAGES,
    QUESTIONNAIRE_STAGE_IDS,
)
from app.creator.output_provenance import (
    derive_output_provenance,
)
from app.creator.questions import (
    QuestionKind,
)
from app.creator.section_generation import (
    SectionGeneration,
    SectionGenerationStatus,
)
from app.creator.section_ownership import (
    SYNTHESIS_INPUT_PATHS,
    SynthesisOutput,
    binding_owner,
)
from app.creator.section_revision import (
    SectionInputSnapshot,
    SectionRevision,
)
from app.creator.section_synthesis import (
    SectionSynthesisState,
)
from app.creator.session import (
    CreationSession,
)
from app.creator.synthesis import (
    PersonaSynthesisResult,
)
from app.creator.voice_selection import (
    ClonedVoiceSelection,
    ExistingVoiceSelection,
    VoiceCloneSample,
)
from app.creator.voice_delivery import (
    CreatorVoiceDeliveryState,
    CreatorVoiceDeliveryStatus,
)
from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
)
from app.creator.voice_resolution import (
    CreatorVoiceSetupResolution,
)
from app.creator.voice_workspace import (
    CreatorVoiceCloneWorkspace,
    CreatorVoiceSetupWorkspace,
)


def sample_answer(
    question,
):
    if question.kind is QuestionKind.SCALE:
        return 3

    if (
        question.kind
        is QuestionKind.SINGLE_CHOICE
    ):
        return question.options[
            0
        ].value

    if (
        question.kind
        is QuestionKind.MULTI_CHOICE
    ):
        count = max(
            1,
            question.min_selections
            or 1,
        )

        return tuple(
            option.value
            for option
            in question.options[
                :count
            ]
        )

    if (
        question.id
        == "display_name"
    ):
        return "Rowan Vale"

    if (
        question.kind
        is QuestionKind.SHORT_TEXT
    ):
        return (
            f"Sample answer for "
            f"{question.id}"
        )

    if (
        question.kind
        is QuestionKind.LONG_TEXT
    ):
        return (
            f"Sample notes for "
            f"{question.id}."
        )

    raise AssertionError(
        f"Unhandled question kind: "
        f"{question.kind}"
    )


def resolve_stage(
    session,
    stage_id,
):
    while True:
        answers = session.answers

        skipped = set(
            session.skipped_question_ids
        )

        unresolved = [
            question
            for question
            in session.visible_questions(
                stage_id
            )
            if (
                question.id
                not in answers
                and question.id
                not in skipped
            )
        ]

        if not unresolved:
            return

        question = unresolved[
            0
        ]

        session.answer_question(
            question.id,
            sample_answer(
                question
            ),
        )


def capture_revision(
    session,
    stage_id,
):
    questions = (
        session.questionnaire
        .questions_for_stage(
            stage_id
        )
    )

    snapshot = (
        SectionInputSnapshot
        .capture(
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
                in (
                    session
                    .skipped_question_ids
                )
            ),
        )
    )

    return SectionRevision(
        number=1,
        snapshot=snapshot,
    )


def complete_questionnaire_revisions():
    session = CreationSession(
        DEFAULT_CREATOR_QUESTIONNAIRE
    )

    revisions = {}

    for stage in DEFAULT_CREATION_STAGES:
        if (
            stage.id
            not in QUESTIONNAIRE_STAGE_IDS
        ):
            continue

        resolve_stage(
            session,
            stage.id,
        )

        revisions[
            stage.id
        ] = capture_revision(
            session,
            stage.id,
        )

    return session, revisions


def provenance_for(
    output,
    revisions,
):
    required_stages = {
        binding_owner(
            path
        )
        for path
        in SYNTHESIS_INPUT_PATHS[
            output
        ]
    }

    return derive_output_provenance(
        DEFAULT_CREATOR_QUESTIONNAIRE,
        output,
        {
            stage_id: revisions[
                stage_id
            ]
            for stage_id
            in required_stages
        },
    )


def ready_synthesis_state(
    revisions,
):
    generations = []

    for output in SynthesisOutput:
        provenance = provenance_for(
            output,
            revisions,
        )

        generations.append(
            SectionGeneration(
                output=output,
                status=(
                    SectionGenerationStatus
                    .READY
                ),
                attempt_number=1,
                provenance=provenance,
                text=(
                    f"Generated "
                    f"{output.value} section."
                ),
            )
        )

    return SectionSynthesisState(
        tuple(
            generations
        )
    )


def test_creator_draft_round_trips_through_json():
    session = CreationSession(
        DEFAULT_CREATOR_QUESTIONNAIRE
    )

    session.answer_question(
        "display_name",
        "Rowan Vale",
    )

    draft = CreatorDraft.capture(
        draft_id=str(
            uuid4()
        ),
        created_at=datetime(
            2026,
            9,
            18,
            16,
            0,
            tzinfo=timezone.utc,
        ),
        updated_at=datetime(
            2026,
            9,
            18,
            16,
            5,
            tzinfo=timezone.utc,
        ),
        session=session,
        revisions={},
        synthesis_state=(
            SectionSynthesisState
            .empty()
        ),
    )

    encoded = json.dumps(
        draft.to_mapping()
    )

    restored = (
        CreatorDraft.from_mapping(
            json.loads(
                encoded
            )
        )
    )

    assert restored == draft

    assert (
        restored.schema_version
        == CREATOR_DRAFT_SCHEMA_VERSION
    )

    assert (
        restored.display_name
        == "Rowan Vale"
    )


def test_creator_draft_round_trips_revisions_and_provenance():
    session, revisions = (
        complete_questionnaire_revisions()
    )

    synthesis_state = (
        ready_synthesis_state(
            revisions
        )
    )

    state = CreatorDraftSessionState(
        current_stage_id="persona_synthesis",
        current_question_id=None,
        answers=tuple(
            session.answers.items()
        ),
        skipped_question_ids=(
            session.skipped_question_ids
        ),
        completed_stage_ids=tuple(
            stage.id
            for stage
            in DEFAULT_CREATION_STAGES
            if (
                stage.id
                in QUESTIONNAIRE_STAGE_IDS
            )
        ),
        overall_floor=0.83,
    )

    draft = CreatorDraft(
        draft_id=str(
            uuid4()
        ),
        created_at=datetime(
            2026,
            9,
            18,
            16,
            0,
            tzinfo=timezone.utc,
        ),
        updated_at=datetime(
            2026,
            9,
            18,
            16,
            15,
            tzinfo=timezone.utc,
        ),
        display_name="Rowan Vale",
        session=state,
        revisions=tuple(
            revisions.values()
        ),
        synthesis_state=(
            synthesis_state
        ),
    )

    restored = (
        CreatorDraft.from_mapping(
            json.loads(
                json.dumps(
                    draft.to_mapping()
                )
            )
        )
    )

    assert restored == draft

    assert (
        restored
        .synthesis_state
        .generation(
            "personality"
        )
        .provenance
        is not None
    )


def test_creator_draft_converts_inflight_generation_to_stale():
    _session, revisions = (
        complete_questionnaire_revisions()
    )

    provenance = provenance_for(
        SynthesisOutput.IDENTITY,
        revisions,
    )

    generations = []

    for output in SynthesisOutput:
        if (
            output
            is SynthesisOutput.IDENTITY
        ):
            generation = SectionGeneration(
                output=output,
                status=(
                    SectionGenerationStatus
                    .SYNTHESIZING
                ),
                attempt_number=2,
                provenance=provenance,
            )
        else:
            generation = (
                SectionGeneration.absent(
                    output
                )
            )

        generations.append(
            generation
        )

    state = CreatorDraftSessionState(
        current_stage_id="personality",
        current_question_id=None,
        answers=(
            (
                "display_name",
                "Rowan Vale",
            ),
        ),
        overall_floor=0.2,
    )

    draft = CreatorDraft(
        draft_id=str(
            uuid4()
        ),
        created_at=datetime(
            2026,
            9,
            18,
            16,
            0,
            tzinfo=timezone.utc,
        ),
        updated_at=datetime(
            2026,
            9,
            18,
            16,
            1,
            tzinfo=timezone.utc,
        ),
        display_name="Rowan Vale",
        session=state,
        revisions=(),
        synthesis_state=(
            SectionSynthesisState(
                tuple(
                    generations
                )
            )
        ),
    )

    identity = (
        draft
        .synthesis_state
        .generation(
            "identity"
        )
    )

    assert (
        identity.status
        is SectionGenerationStatus.STALE
    )

    assert identity.attempt_number == 2
    assert identity.provenance == provenance

    assert (
        draft
        .to_mapping()[
            "synthesis"
        ][
            "identity"
        ][
            "status"
        ]
        == "stale"
    )


def test_creator_draft_round_trips_edited_review():
    session, revisions = (
        complete_questionnaire_revisions()
    )

    synthesis_state = (
        ready_synthesis_state(
            revisions
        )
    )

    generated = {
        generation.output.value: (
            generation.text
        )
        for generation
        in synthesis_state.generations
    }

    generated[
        "identity"
    ] = (
        "Human-edited identity section."
    )

    review_synthesis = (
        PersonaSynthesisResult
        .from_mapping(
            generated
        )
    )

    state = CreatorDraftSessionState(
        current_stage_id="review",
        current_question_id=None,
        answers=tuple(
            session.answers.items()
        ),
        skipped_question_ids=(
            session.skipped_question_ids
        ),
        completed_stage_ids=tuple(
            stage.id
            for stage
            in DEFAULT_CREATION_STAGES
            if (
                stage.id
                != "review"
                and stage.id
                != "voice_setup"
                and stage.id
                != "creation"
            )
        ),
        overall_floor=0.98,
    )

    draft = CreatorDraft(
        draft_id=str(
            uuid4()
        ),
        created_at=datetime(
            2026,
            9,
            18,
            16,
            0,
            tzinfo=timezone.utc,
        ),
        updated_at=datetime(
            2026,
            9,
            18,
            16,
            30,
            tzinfo=timezone.utc,
        ),
        display_name="Rowan Vale",
        session=state,
        revisions=tuple(
            revisions.values()
        ),
        synthesis_state=(
            synthesis_state
        ),
        review_synthesis=(
            review_synthesis
        ),
        review_synthesis_edited=True,
    )

    restored = (
        CreatorDraft.from_mapping(
            json.loads(
                json.dumps(
                    draft.to_mapping()
                )
            )
        )
    )

    assert restored == draft

    assert (
        restored
        .review_synthesis
        .identity
        == (
            "Human-edited identity section."
        )
    )

    assert (
        restored.review_synthesis_edited
        is True
    )


def test_creator_draft_rejects_unknown_top_level_field():
    session = CreatorDraftSessionState(
        current_stage_id="basics",
        current_question_id=None,
        answers=(),
    )

    draft = CreatorDraft(
        draft_id=str(
            uuid4()
        ),
        created_at=datetime(
            2026,
            9,
            18,
            16,
            0,
            tzinfo=timezone.utc,
        ),
        updated_at=datetime(
            2026,
            9,
            18,
            16,
            0,
            tzinfo=timezone.utc,
        ),
        display_name=None,
        session=session,
        revisions=(),
        synthesis_state=(
            SectionSynthesisState
            .empty()
        ),
    )

    payload = draft.to_mapping()

    payload[
        "unexpected"
    ] = True

    with pytest.raises(
        ValueError,
        match="unknown field",
    ):
        CreatorDraft.from_mapping(
            payload
        )


def test_creator_draft_rejects_unsupported_schema_version():
    session = CreatorDraftSessionState(
        current_stage_id="basics",
        current_question_id=None,
        answers=(),
    )

    draft = CreatorDraft(
        draft_id=str(
            uuid4()
        ),
        created_at=datetime(
            2026,
            9,
            18,
            16,
            0,
            tzinfo=timezone.utc,
        ),
        updated_at=datetime(
            2026,
            9,
            18,
            16,
            0,
            tzinfo=timezone.utc,
        ),
        display_name=None,
        session=session,
        revisions=(),
        synthesis_state=(
            SectionSynthesisState
            .empty()
        ),
    )

    payload = draft.to_mapping()

    payload[
        "schema_version"
    ] = 999

    with pytest.raises(
        ValueError,
        match="schema_version",
    ):
        CreatorDraft.from_mapping(
            payload
        )


def test_creator_draft_rejects_display_name_drift():
    with pytest.raises(
        ValueError,
        match="does not match",
    ):
        CreatorDraft(
            draft_id=str(
                uuid4()
            ),
            created_at=datetime(
                2026,
                9,
                18,
                16,
                0,
                tzinfo=timezone.utc,
            ),
            updated_at=datetime(
                2026,
                9,
                18,
                16,
                0,
                tzinfo=timezone.utc,
            ),
            display_name="Ember Vale",
            session=(
                CreatorDraftSessionState(
                    current_stage_id="basics",
                    current_question_id=None,
                    answers=(
                        (
                            "display_name",
                            "Rowan Vale",
                        ),
                    ),
                )
            ),
            revisions=(),
            synthesis_state=(
                SectionSynthesisState
                .empty()
            ),
        )


def review_ready_draft_with_voice(
    voice_selection,
):
    session, revisions = (
        complete_questionnaire_revisions()
    )

    synthesis_state = (
        ready_synthesis_state(
            revisions
        )
    )

    generated = {
        generation.output.value: (
            generation.text
        )
        for generation
        in synthesis_state.generations
    }

    review_synthesis = (
        PersonaSynthesisResult
        .from_mapping(
            generated
        )
    )

    state = CreatorDraftSessionState(
        current_stage_id="voice_setup",
        current_question_id=None,
        answers=tuple(
            session.answers.items()
        ),
        skipped_question_ids=(
            session.skipped_question_ids
        ),
        completed_stage_ids=tuple(
            stage.id
            for stage
            in DEFAULT_CREATION_STAGES
            if stage.id
            not in {
                "voice_setup",
                "creation",
            }
        ),
        overall_floor=0.98,
    )

    return CreatorDraft(
        draft_id=str(
            uuid4()
        ),
        created_at=datetime(
            2026,
            9,
            18,
            21,
            0,
            tzinfo=timezone.utc,
        ),
        updated_at=datetime(
            2026,
            9,
            18,
            21,
            1,
            tzinfo=timezone.utc,
        ),
        display_name="Rowan Vale",
        session=state,
        revisions=tuple(
            revisions.values()
        ),
        synthesis_state=(
            synthesis_state
        ),
        review_synthesis=(
            review_synthesis
        ),
        review_synthesis_edited=False,
        review_voice_selection=(
            voice_selection
        ),
    )


def schema_two_payload(
    voice_selection,
):
    draft = review_ready_draft_with_voice(
        None
    )

    payload = json.loads(
        json.dumps(
            draft.to_mapping()
        )
    )

    payload[
        "schema_version"
    ] = 2

    payload.pop(
        "voice_setup"
    )

    payload.pop(
        "voice_delivery"
    )

    payload[
        "review"
    ][
        "voice_selection"
    ] = voice_selection

    return payload


def schema_three_payload(
    draft,
):
    payload = json.loads(
        json.dumps(
            draft.to_mapping()
        )
    )

    payload[
        "schema_version"
    ] = 3

    payload.pop(
        "voice_delivery"
    )

    return payload


def schema_four_payload(
    draft,
):
    payload = json.loads(
        json.dumps(
            draft.to_mapping()
        )
    )

    payload[
        "schema_version"
    ] = 4

    payload[
        "voice_delivery"
    ].pop(
        "operation_id"
    )

    return payload


def test_creator_draft_schema_three_migrates_delivery_to_not_started():
    voice = CanonicalVoiceIdentity(
        canonical_voice_id=(
            "canonical-rowan-voice"
        ),
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    draft = replace(
        review_ready_draft_with_voice(
            None
        ),
        voice_setup_resolution=(
            CreatorVoiceSetupResolution
            .accepted(
                voice
            )
        ),
    )

    restored = CreatorDraft.from_mapping(
        schema_three_payload(
            draft
        )
    )

    assert (
        restored.schema_version
        == CREATOR_DRAFT_SCHEMA_VERSION
    )

    assert (
        restored.voice_setup_resolution
        == draft.voice_setup_resolution
    )

    assert (
        restored.voice_delivery_state
        == CreatorVoiceDeliveryState()
    )


def test_creator_draft_schema_four_migrates_not_started_delivery():
    draft = review_ready_draft_with_voice(
        None
    )

    restored = CreatorDraft.from_mapping(
        schema_four_payload(
            draft
        )
    )

    assert (
        restored.schema_version
        == CREATOR_DRAFT_SCHEMA_VERSION
    )

    assert (
        restored.voice_delivery_state
        == CreatorVoiceDeliveryState()
    )


def test_creator_draft_schema_four_migrates_started_delivery_stably():
    voice = CanonicalVoiceIdentity(
        canonical_voice_id=(
            "canonical-rowan-voice"
        ),
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    delivery = (
        CreatorVoiceDeliveryState
        .failed(
            "qwen",
            operation_id=(
                "schema-five-operation"
            ),
            attempt_number=2,
            error_message=(
                "Provider unavailable."
            ),
        )
    )

    draft = replace(
        review_ready_draft_with_voice(
            None
        ),
        voice_setup_resolution=(
            CreatorVoiceSetupResolution
            .accepted(
                voice
            )
        ),
        voice_delivery_state=delivery,
    )

    payload = schema_four_payload(
        draft
    )

    first = CreatorDraft.from_mapping(
        json.loads(
            json.dumps(
                payload
            )
        )
    )

    second = CreatorDraft.from_mapping(
        json.loads(
            json.dumps(
                payload
            )
        )
    )

    first_delivery = (
        first.voice_delivery_state
    )

    second_delivery = (
        second.voice_delivery_state
    )

    assert (
        first_delivery.status
        is CreatorVoiceDeliveryStatus
        .FAILED
    )

    assert first_delivery.provider_id == "qwen"
    assert first_delivery.attempt_number == 2

    assert (
        first_delivery.error_message
        == "Provider unavailable."
    )

    assert first_delivery.operation_id

    assert (
        first_delivery.operation_id
        == second_delivery.operation_id
    )

    assert (
        first_delivery.operation_id
        != "schema-five-operation"
    )


def test_creator_draft_schema_four_migrates_inflight_delivery_as_interrupted_with_stable_operation():
    voice = CanonicalVoiceIdentity(
        canonical_voice_id=(
            "canonical-rowan-voice"
        ),
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    draft = replace(
        review_ready_draft_with_voice(
            None
        ),
        voice_setup_resolution=(
            CreatorVoiceSetupResolution
            .accepted(
                voice
            )
        ),
        voice_delivery_state=(
            CreatorVoiceDeliveryState
            .provisioning(
                "qwen",
                operation_id=(
                    "schema-five-operation"
                ),
                attempt_number=3,
            )
        ),
    )

    payload = schema_four_payload(
        draft
    )

    first = CreatorDraft.from_mapping(
        json.loads(
            json.dumps(
                payload
            )
        )
    )

    second = CreatorDraft.from_mapping(
        json.loads(
            json.dumps(
                payload
            )
        )
    )

    first_delivery = (
        first.voice_delivery_state
    )

    second_delivery = (
        second.voice_delivery_state
    )

    assert (
        first_delivery.status
        is CreatorVoiceDeliveryStatus
        .INTERRUPTED
    )

    assert first_delivery.provider_id == "qwen"
    assert first_delivery.attempt_number == 3
    assert first_delivery.operation_id

    assert (
        first_delivery.operation_id
        == second_delivery.operation_id
    )

    assert (
        first_delivery.operation_id
        != "schema-five-operation"
    )

    assert (
        first_delivery.error_message
        == (
            "Voice delivery provisioning "
            "was interrupted before completion."
        )
    )


def test_creator_draft_round_trips_ready_delivery_state():
    voice = CanonicalVoiceIdentity(
        canonical_voice_id=(
            "canonical-rowan-voice"
        ),
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    delivery = (
        CreatorVoiceDeliveryState
        .provisioned(
            "qwen",
            "rowan-runtime-001",
            operation_id="operation-2",
            attempt_number=2,
        )
    )

    draft = replace(
        review_ready_draft_with_voice(
            None
        ),
        voice_setup_resolution=(
            CreatorVoiceSetupResolution
            .accepted(
                voice
            )
        ),
        voice_delivery_state=delivery,
    )

    restored = CreatorDraft.from_mapping(
        json.loads(
            json.dumps(
                draft.to_mapping()
            )
        )
    )

    assert (
        restored.voice_delivery_state
        == delivery
    )


def test_creator_draft_restores_inflight_delivery_as_interrupted():
    voice = CanonicalVoiceIdentity(
        canonical_voice_id=(
            "canonical-rowan-voice"
        ),
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    draft = replace(
        review_ready_draft_with_voice(
            None
        ),
        voice_setup_resolution=(
            CreatorVoiceSetupResolution
            .accepted(
                voice
            )
        ),
    )

    payload = draft.to_mapping()

    payload[
        "voice_delivery"
    ] = {
        "status": "provisioning",
        "attempt_number": 3,
        "provider_id": "qwen",
        "operation_id": "operation-3",
        "voice_id": None,
        "error_message": None,
    }

    restored = CreatorDraft.from_mapping(
        payload
    )

    state = (
        restored
        .voice_delivery_state
    )

    assert (
        state.status
        is CreatorVoiceDeliveryStatus
        .INTERRUPTED
    )

    assert state.attempt_number == 3
    assert state.provider_id == "qwen"
    assert state.retryable is True


@pytest.mark.parametrize(
    "resolution",
    (
        CreatorVoiceSetupResolution(),
        CreatorVoiceSetupResolution
        .deferred(),
        CreatorVoiceSetupResolution
        .no_voice(),
    ),
)
def test_creator_draft_rejects_delivery_without_canonical_voice(
    resolution,
):
    with pytest.raises(
        ValueError,
        match="accepted canonical voice",
    ):
        replace(
            review_ready_draft_with_voice(
                None
            ),
            voice_setup_resolution=resolution,
            voice_delivery_state=(
                CreatorVoiceDeliveryState
                .provisioning(
                    "qwen",
                    operation_id="operation-1",
                )
            ),
        )


def test_creator_draft_schema_five_round_trips_voice_setup_state():
    workspace = CreatorVoiceSetupWorkspace(
        active_flow="clone",
        clone=CreatorVoiceCloneWorkspace(
            upload_id=str(
                uuid4()
            ),
            reference_text=(
                "This is the reviewed "
                "English transcript."
            ),
        ),
    )

    canonical_voice = (
        CanonicalVoiceIdentity(
            canonical_voice_id=(
                "canonical-rowan-voice"
            ),
            source_provider_id="qwen",
            source_candidate_id=(
                "design-run-42-option-2"
            ),
            source_kind="designed",
        )
    )

    resolution = (
        CreatorVoiceSetupResolution
        .accepted(
            canonical_voice
        )
    )

    draft = replace(
        review_ready_draft_with_voice(
            None
        ),
        voice_setup_workspace=(
            workspace
        ),
        voice_setup_resolution=(
            resolution
        ),
    )

    payload = draft.to_mapping()

    assert (
        payload[
            "schema_version"
        ]
        == CREATOR_DRAFT_SCHEMA_VERSION
    )

    assert (
        "voice_selection"
        not in payload[
            "review"
        ]
    )

    assert (
        payload[
            "voice_setup"
        ][
            "workspace"
        ]
        == workspace.to_mapping()
    )

    assert (
        payload[
            "voice_setup"
        ][
            "resolution"
        ]
        == {
            "canonical_voice": {
                "canonical_voice_id": (
                    "canonical-rowan-voice"
                ),
                "source_provider_id": "qwen",
                "source_candidate_id": (
                    "design-run-42-option-2"
                ),
                "source_kind": "designed",
            },
            "disposition": None,
        }
    )

    restored = CreatorDraft.from_mapping(
        json.loads(
            json.dumps(
                payload
            )
        )
    )

    assert (
        restored.voice_setup_workspace
        == workspace
    )

    assert (
        restored.voice_setup_resolution
        == resolution
    )

    assert (
        restored.review_voice_selection
        is None
    )


@pytest.mark.parametrize(
    "resolution",
    (
        CreatorVoiceSetupResolution
        .deferred(),
        CreatorVoiceSetupResolution
        .no_voice(),
    ),
)
def test_creator_draft_schema_five_round_trips_non_voice_resolution(
    resolution,
):
    draft = replace(
        review_ready_draft_with_voice(
            None
        ),
        voice_setup_resolution=(
            resolution
        ),
    )

    restored = CreatorDraft.from_mapping(
        json.loads(
            json.dumps(
                draft.to_mapping()
            )
        )
    )

    assert (
        restored.voice_setup_resolution
        == resolution
    )


@pytest.mark.parametrize(
    "legacy_selection",
    (
        {
            "kind": "existing",
            "provider_id": (
                "speech-provider"
            ),
            "voice_id": "warm-voice",
            "display_name": (
                "Warm Voice"
            ),
        },
        {
            "kind": "clone",
            "sample": {
                "upload_id": "upload-123",
                "original_filename": (
                    "sample.wav"
                ),
                "duration_seconds": 12.5,
                "media_type": "audio/wav",
            },
            "permission_confirmed": True,
        },
    ),
)
def test_creator_draft_migrates_schema_two_voice_to_unresolved(
    legacy_selection,
):
    restored = CreatorDraft.from_mapping(
        schema_two_payload(
            legacy_selection
        )
    )

    assert (
        restored.schema_version
        == CREATOR_DRAFT_SCHEMA_VERSION
    )

    assert (
        restored.voice_setup_workspace
        == CreatorVoiceSetupWorkspace()
    )

    assert (
        restored.voice_setup_resolution
        == CreatorVoiceSetupResolution()
    )

    assert (
        restored.review_voice_selection
        is None
    )


def test_creator_draft_migrates_schema_two_deferred_voice():
    restored = CreatorDraft.from_mapping(
        schema_two_payload(
            {
                "kind": "deferred",
            }
        )
    )

    assert (
        restored.schema_version
        == CREATOR_DRAFT_SCHEMA_VERSION
    )

    assert (
        restored.voice_setup_workspace
        == CreatorVoiceSetupWorkspace()
    )

    assert (
        restored.voice_setup_resolution
        == (
            CreatorVoiceSetupResolution
            .deferred()
        )
    )

    assert (
        restored.review_voice_selection
        is None
    )



def test_creator_draft_migrates_schema_one_review_without_voice():
    draft = review_ready_draft_with_voice(
        None
    )

    payload = json.loads(
        json.dumps(
            draft.to_mapping()
        )
    )

    payload[
        "schema_version"
    ] = 1

    payload.pop(
        "voice_setup"
    )

    payload.pop(
        "voice_delivery"
    )

    restored = CreatorDraft.from_mapping(
        payload
    )

    assert (
        restored.schema_version
        == CREATOR_DRAFT_SCHEMA_VERSION
    )

    assert (
        restored.review_voice_selection
        is None
    )

    assert (
        restored.voice_setup_workspace
        == CreatorVoiceSetupWorkspace()
    )

    assert (
        restored.voice_setup_resolution
        == CreatorVoiceSetupResolution()
    )



def test_creator_draft_rejects_unknown_schema_two_voice_selection_field():
    payload = schema_two_payload(
        {
            "kind": "existing",
            "provider_id": (
                "speech-provider"
            ),
            "voice_id": "warm-voice",
            "display_name": (
                "Warm Voice"
            ),
            "unexpected": True,
        }
    )

    with pytest.raises(
        ValueError,
        match="unknown field",
    ):
        CreatorDraft.from_mapping(
            payload
        )



def test_creator_draft_restores_legacy_cleared_inner_life():
    draft = review_ready_draft_with_voice(
        ExistingVoiceSelection(
            provider_id="speech-provider",
            voice_id="warm-voice",
            display_name="Warm Voice",
        )
    )

    payload = json.loads(
        json.dumps(
            draft.to_mapping()
        )
    )

    payload[
        "review"
    ][
        "synthesis"
    ][
        "identity"
    ] = "Legacy human-edited identity."

    payload[
        "review"
    ][
        "synthesis"
    ][
        "inner_life"
    ] = None

    payload[
        "review"
    ][
        "synthesis_edited"
    ] = True

    restored = CreatorDraft.from_mapping(
        payload
    )

    generated_inner_life = (
        restored
        .synthesis_state
        .generation(
            SynthesisOutput.INNER_LIFE
        )
        .text
    )

    assert (
        restored
        .review_synthesis
        .inner_life
        == generated_inner_life
    )

    assert (
        restored
        .review_synthesis
        .identity
        == "Legacy human-edited identity."
    )

    assert (
        restored.review_synthesis_edited
        is True
    )
