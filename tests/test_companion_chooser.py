import ast
from io import BytesIO
import dataclasses
import json
import time
from pathlib import Path
from threading import Event, Thread
import wave
from urllib.error import HTTPError
from urllib.request import (
    Request,
    urlopen,
)

import pytest

import app.companion_chooser as chooser
from app.companion import CompanionProfile
from app.voice_catalog import (
    AvailableVoice,
)
from app.creator.canonical_voice_asset import (
    CanonicalVoiceAsset,
    CanonicalVoiceAssetStore,
)
from app.creator.stored_voice_candidates import (
    StoredCreatorVoiceCandidateAccess,
    StoredCreatorVoiceCanonicalAssetStager,
)
from app.creator.voice_candidate_storage import (
    CreatorVoiceCandidateStore,
)
from app.creator.voice_candidates import (
    CreatorVoiceCandidateListing,
)
from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
    CreatorVoiceCandidate,
)
from app.creator.voice_delivery import (
    CreatorVoiceDeliveryAttempt,
    CreatorVoiceDeliveryState,
    CreatorVoiceDeliveryStatus,
)
from app.creator.voice_provisioning import (
    CreatorVoiceDeliveryProvisioningResult,
    CreatorVoiceDeliveryProvisioningUnavailable,
)

from app.creator.voice_audition import (
    CreatorVoiceAuditionResult,
    DEFAULT_CREATOR_VOICE_AUDITION_TEXT,
)
from app.creator.voice_selection import (
    ExistingVoiceSelection,
)

from app.creator.catalog import (
    DEFAULT_CREATOR_QUESTIONNAIRE,
)
from app.creator.section_synthesis import (
    SectionSynthesisState,
)
from app.creator.synthesis import (
    SectionSynthesisResult,
    SynthesisReadiness,
    SynthesisReadinessFailureKind,
)
from app.creator.session import (
    CreationSession,
)


class FakeCreatorSynthesisBackend:
    def __init__(
        self,
        *,
        ready=True,
        synthesis_gate=None,
        synthesis_error=None,
    ):
        self.ready = ready
        self.readiness_calls = 0
        self.synthesis_gate = (
            synthesis_gate
        )
        self.synthesis_error = (
            synthesis_error
        )
        self.synthesis_started = Event()
        self.synthesis_calls = []

    def check_readiness(
        self,
    ):
        self.readiness_calls += 1

        if self.ready:
            return SynthesisReadiness(
                ready=True,
                requested_model="test-model",
                reported_model="test-model",
                elapsed_seconds=0.01,
            )

        return SynthesisReadiness(
            ready=False,
            requested_model="test-model",
            reported_model=None,
            elapsed_seconds=0.01,
            failure_kind=(
                SynthesisReadinessFailureKind
                .CONTRACT
            ),
            message=(
                "Test synthesis backend is not ready"
            ),
        )

    def synthesize_section(
        self,
        request,
    ):
        self.synthesis_calls.append(
            request.output
        )

        self.synthesis_started.set()

        if self.synthesis_gate is not None:
            if not self.synthesis_gate.wait(
                timeout=2
            ):
                raise RuntimeError(
                    "test synthesis gate timed out"
                )

        if self.synthesis_error is not None:
            raise RuntimeError(
                self.synthesis_error
            )

        return SectionSynthesisResult(
            output=request.output,
            text=(
                "Generated "
                f"{request.output.value} section."
            ),
        )


class FakeCreatorResourceLifecycle:
    def __init__(
        self,
        *,
        ensure_error=None,
        release_error=None,
        release_required=True,
    ):
        self.ensure_error = ensure_error
        self.release_error = release_error
        self.release_required = (
            release_required
        )

        self.ensure_calls = 0
        self.release_policy_calls = 0
        self.release_calls = 0

    def ensure_creator_resources(
        self,
    ):
        self.ensure_calls += 1

        if self.ensure_error is not None:
            raise self.ensure_error

    def should_release_creator_resources(
        self,
    ):
        self.release_policy_calls += 1

        return self.release_required

    def release_creator_resources(
        self,
    ):
        self.release_calls += 1

        if self.release_error is not None:
            raise self.release_error


def make_profile(
    tmp_path,
    companion_id,
    display_name,
    *,
    avatar=False,
):
    definition_dir = (
        tmp_path
        / "definitions"
        / companion_id
    )

    data_dir = (
        tmp_path
        / "data"
        / companion_id
    )

    definition_dir.mkdir(
        parents=True
    )

    avatar_path = None

    if avatar:
        avatar_path = (
            definition_dir
            / "avatar.png"
        )

        avatar_path.write_bytes(
            b"test-avatar"
        )

    return CompanionProfile(
        id=companion_id,
        display_name=display_name,
        definition_dir=definition_dir,
        data_dir=data_dir,
        default_avatar=avatar_path,
    )


@pytest.fixture
def chooser_server(tmp_path):
    profiles = [
        make_profile(
            tmp_path,
            "rowan",
            "Rowan",
        ),
        make_profile(
            tmp_path,
            "ember",
            "Ember",
            avatar=True,
        ),
    ]

    draft_store = (
        chooser.CreatorDraftStore(
            tmp_path
            / "creator-drafts"
        )
    )

    server = (
        chooser.create_companion_chooser_server(
            profiles,
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint="/v1/chat/completions",
                    requested_model="test-model",
                )
            ),
            draft_store=draft_store,
            host="127.0.0.1",
            port=0,
        )
    )

    server.creator_draft_store = draft_store

    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def server_url(
    server,
    path,
):
    return (
        f"http://127.0.0.1:"
        f"{server.server_port}"
        f"{path}"
    )


def read_json(
    server,
    path,
):
    with urlopen(
        server_url(
            server,
            path,
        ),
        timeout=2,
    ) as response:
        return json.loads(
            response.read()
        )


def wait_for_voice_design_generation(
    server,
    timeout=10.0,
):
    """
    Poll creator state until the VoiceDesign generation batch settles.

    Returns the terminal generation mapping (status 'failed') or None
    when the batch completed successfully (state cleared).
    """

    deadline = time.monotonic() + timeout

    while True:
        payload = read_json(
            server,
            "/api/creator/state",
        )

        generation = (
            payload["creator"]
            .get("voice_setup", {})
            .get("generation")
        )

        if generation is None:
            return None

        if generation.get("status") == "failed":
            return generation

        if time.monotonic() > deadline:
            raise AssertionError(
                "VoiceDesign generation did not settle: "
                f"{generation}"
            )

        time.sleep(0.05)


def post_json(
    server,
    path,
    payload,
):
    request = Request(
        server_url(
            server,
            path,
        ),
        data=json.dumps(
            payload
        ).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
        },
        method="POST",
    )

    with urlopen(
        request,
        timeout=2,
    ) as response:
        return json.loads(
            response.read()
        )


def creator_answer_for(
    question,
):
    kind = question.kind.value

    if kind == "scale":
        return 3

    if kind == "single_choice":
        return question.options[0].value

    if kind == "multi_choice":
        count = (
            question.min_selections
            or 1
        )

        return tuple(
            option.value
            for option
            in question.options[:count]
        )

    if kind in {
        "short_text",
        "long_text",
    }:
        if question.id == "display_name":
            return "Rowan Vale"

        return "A concrete creator answer."

    raise AssertionError(
        f"Unhandled question kind: {kind}"
    )


def resolve_current_creator_section(
    server,
):
    creator_state = (
        server
        .chooser_state
        .creator_state()
    )

    session = creator_state.session()

    while not (
        session
        .section_progress()
        .complete
    ):
        question = (
            session.current_question()
        )

        assert question is not None

        if question.required:
            creator_state.answer_current(
                question.id,
                creator_answer_for(
                    question
                ),
            )
        else:
            creator_state.skip_current(
                question.id
            )


def test_chooser_module_has_no_active_runtime_imports():
    source = Path(
        chooser.__file__
    ).read_text(
        encoding="utf-8"
    )

    tree = ast.parse(
        source
    )

    imported_modules = set()

    for node in ast.walk(tree):
        if isinstance(
            node,
            ast.Import,
        ):
            imported_modules.update(
                alias.name
                for alias in node.names
            )

        elif isinstance(
            node,
            ast.ImportFrom,
        ):
            if node.module:
                imported_modules.add(
                    node.module
                )

    assert "app.config" not in imported_modules
    assert "app.memory" not in imported_modules
    assert "app.web_server" not in imported_modules


def test_companion_api_exposes_profiles(
    chooser_server,
):
    payload = read_json(
        chooser_server,
        "/api/companions",
    )

    assert payload == {
        "companions": [
            {
                "id": "ember",
                "display_name": "Ember",
                "has_avatar": True,
            },
            {
                "id": "rowan",
                "display_name": "Rowan",
                "has_avatar": False,
            },
        ]
    }


def test_chooser_page_contains_new_companion_card(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/",
        ),
        timeout=2,
    ) as response:
        html = (
            response
            .read()
            .decode("utf-8")
        )

    assert "Meet someone new" in html


def test_avatar_is_served_from_profile(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/api/avatar?companion_id=ember",
        ),
        timeout=2,
    ) as response:
        assert (
            response.read()
            == b"test-avatar"
        )


def test_select_companion_records_exact_profile(
    chooser_server,
):
    payload = post_json(
        chooser_server,
        "/api/select",
        {
            "companion_id": "rowan",
        },
    )

    assert payload == {
        "selected": {
            "id": "rowan",
            "display_name": "Rowan",
        }
    }

    selected = (
        chooser_server
        .chooser_state
        .selected_companion()
    )

    assert selected is not None
    assert selected.id == "rowan"


def test_unknown_selection_fails_closed(
    chooser_server,
):
    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/select",
            {
                "companion_id": "missing",
            },
        )

    error = exc_info.value

    try:

        assert error.code == 404

    finally:

        error.close()

    assert (
        chooser_server
        .chooser_state
        .selected_companion()
        is None
    )


def test_second_different_selection_is_rejected(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/select",
        {
            "companion_id": "rowan",
        },
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/select",
            {
                "companion_id": "ember",
            },
        )

    error = exc_info.value

    try:

        assert error.code == 409

    finally:

        error.close()

    assert (
        chooser_server
        .chooser_state
        .selected_companion()
        .id
        == "rowan"
    )


def test_empty_chooser_is_supported():
    server = (
        chooser.create_companion_chooser_server(
            [],
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/companions",
        )

        assert payload == {
            "companions": []
        }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_creator_start_initializes_separate_creator_state(
    chooser_server,
):
    payload = post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    assert payload[
        "creator"
    ][
        "started"
    ] is True

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    session = creator_state.session()

    assert isinstance(
        session,
        CreationSession,
    )

    assert (
        session.questionnaire
        is DEFAULT_CREATOR_QUESTIONNAIRE
    )

    assert creator_state.revisions() == {}

    assert isinstance(
        creator_state.synthesis_state(),
        SectionSynthesisState,
    )

    # Entering creation is not companion selection.
    assert (
        chooser_server
        .chooser_state
        .selected_companion()
        is None
    )

    assert (
        chooser_server
        .chooser_state
        .wait_for_selection(
            timeout=0
        )
        is None
    )


def test_starting_creator_again_resets_creation_attempt(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    first_session = (
        creator_state.session()
    )

    first_synthesis_state = (
        creator_state.synthesis_state()
    )

    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    assert (
        creator_state.session()
        is not first_session
    )

    assert (
        creator_state.synthesis_state()
        is not first_synthesis_state
    )

    assert creator_state.revisions() == {}


def test_creator_page_requires_started_creator(
    chooser_server,
):
    with pytest.raises(
        HTTPError,
    ) as exc_info:
        urlopen(
            server_url(
                chooser_server,
                "/creator",
            ),
            timeout=2,
        )

    error = exc_info.value

    try:

        assert error.code == 409

    finally:

        error.close()


def test_creator_page_is_served_after_start(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    with urlopen(
        server_url(
            chooser_server,
            "/creator",
        ),
        timeout=2,
    ) as response:
        html = (
            response
            .read()
            .decode("utf-8")
        )

    assert "Create a companion" in html
    assert "creator-stage-title" in html
    assert "/creator.js" in html


def test_chooser_javascript_enters_creator_via_api(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/chooser.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert "/api/creator/start" in javascript
    assert 'window.location.assign(' in javascript
    assert '"/creator"' in javascript


def test_creator_state_requires_started_creator(
    chooser_server,
):
    with pytest.raises(
        HTTPError,
    ) as exc_info:
        urlopen(
            server_url(
                chooser_server,
                "/api/creator/state",
            ),
            timeout=2,
        )

    error = exc_info.value

    try:

        assert error.code == 409

    finally:

        error.close()


def test_creator_state_exposes_current_questionnaire_section(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    payload = read_json(
        chooser_server,
        "/api/creator/state",
    )

    creator = payload[
        "creator"
    ]

    assert creator[
        "started"
    ] is True

    assert creator[
        "stage"
    ][
        "id"
    ] == "basics"

    assert creator[
        "current_question_id"
    ] == "display_name"

    assert creator[
        "section_progress"
    ][
        "resolved_questions"
    ] == 0

    assert creator[
        "section_progress"
    ][
        "visible_questions"
    ] == len(
        creator[
            "questions"
        ]
    )

    assert creator[
        "questions"
    ]

    first = creator[
        "questions"
    ][0]

    assert first[
        "id"
    ] == "display_name"

    assert first[
        "kind"
    ] == "short_text"

    assert first[
        "required"
    ] is True

    assert first[
        "answered"
    ] is False

    assert first[
        "skipped"
    ] is False

    # Internal mapping and visibility mechanics are not API surface.
    assert "binding" not in first
    assert "condition" not in first


def test_creator_javascript_loads_read_only_state(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert "/api/creator/state" in javascript
    assert "renderCreatorState" in javascript



def test_creator_answer_requires_started_creator(
    chooser_server,
):
    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/answer",
            {
                "question_id": "display_name",
                "answer": "Rowan",
            },
        )

    error = exc_info.value

    try:

        assert error.code == 409

    finally:

        error.close()


def test_creator_answer_normalizes_and_advances_within_section(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    payload = post_json(
        chooser_server,
        "/api/creator/answer",
        {
            "question_id": "display_name",
            "answer": "  Rowan   Vale  ",
        },
    )

    creator = payload[
        "creator"
    ]

    assert creator[
        "stage"
    ][
        "id"
    ] == "basics"

    assert creator[
        "current_question_id"
    ] != "display_name"

    first = next(
        question
        for question
        in creator["questions"]
        if question["id"]
        == "display_name"
    )

    assert first[
        "answered"
    ] is True

    assert first[
        "answer"
    ] == "Rowan Vale"

    # Answering alone does not confirm/complete the section.
    assert "basics" not in creator[
        "completed_stage_ids"
    ]

    assert (
        chooser_server
        .chooser_state
        .creator_state()
        .revisions()
        == {}
    )


def test_creator_rejects_stale_question_submission(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    post_json(
        chooser_server,
        "/api/creator/answer",
        {
            "question_id": "display_name",
            "answer": "Rowan",
        },
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/answer",
            {
                "question_id": "display_name",
                "answer": "Ember",
            },
        )

    error = exc_info.value

    try:

        assert error.code == 409

    finally:

        error.close()


def test_creator_answer_uses_domain_validation(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/answer",
            {
                "question_id": "display_name",
                "answer": 123,
            },
        )

    error = exc_info.value

    try:

        assert error.code == 400

    finally:

        error.close()


def test_creator_can_skip_current_optional_question(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    optional = next(
        question
        for question
        in DEFAULT_CREATOR_QUESTIONNAIRE
        .questions_for_stage(
            "basics"
        )
        if not question.required
    )

    creator_state.session().go_to_question(
        optional.id
    )

    payload = post_json(
        chooser_server,
        "/api/creator/skip",
        {
            "question_id": optional.id,
        },
    )

    skipped = next(
        question
        for question
        in payload[
            "creator"
        ][
            "questions"
        ]
        if question["id"]
        == optional.id
    )

    assert skipped[
        "skipped"
    ] is True

    assert skipped[
        "answered"
    ] is False


def test_creator_cannot_skip_required_question(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/skip",
            {
                "question_id": "display_name",
            },
        )

    error = exc_info.value

    try:

        assert error.code == 400

    finally:

        error.close()


def test_creator_javascript_posts_answers_and_skips(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert "/api/creator/answer" in javascript
    assert "/api/creator/skip" in javascript

    assert "single_choice" in javascript
    assert "multi_choice" in javascript
    assert "scale" in javascript
    assert "short_text" in javascript
    assert "long_text" in javascript


def test_creator_continue_requires_complete_section(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/continue",
            {},
        )

    error = exc_info.value

    try:

        assert error.code == 400

    finally:

        error.close()

    assert (
        chooser_server
        .chooser_state
        .creator_state()
        .revisions()
        == {}
    )


def test_creator_continue_confirms_revision_and_advances(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    resolve_current_creator_section(
        chooser_server
    )

    payload = post_json(
        chooser_server,
        "/api/creator/continue",
        {},
    )

    assert payload[
        "confirmed_revision"
    ] == {
        "stage_id": "basics",
        "number": 1,
    }

    assert payload[
        "creator"
    ][
        "stage"
    ][
        "id"
    ] == "personality"

    revision = (
        creator_state
        .revisions()[
            "basics"
        ]
    )

    assert revision.number == 1

    assert (
        revision.snapshot
        .answer_mapping()[
            "display_name"
        ]
        == "Rowan Vale"
    )

    identity = (
        creator_state
        .synthesis_state()
        .generation(
            "identity"
        )
    )

    assert identity.attempt_number == 1

    assert (
        identity.status.value
        in {
            "synthesizing",
            "ready",
        }
    )

    assert payload[
        "creator"
    ][
        "synthesis"
    ][
        "identity"
    ][
        "attempt_number"
    ] == 1


def test_creator_reconfirm_unchanged_section_preserves_revision(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    resolve_current_creator_section(
        chooser_server
    )

    post_json(
        chooser_server,
        "/api/creator/continue",
        {},
    )

    first = (
        creator_state
        .revisions()[
            "basics"
        ]
    )

    creator_state.session().go_to_question(
        "display_name"
    )

    payload = post_json(
        chooser_server,
        "/api/creator/continue",
        {},
    )

    second = (
        creator_state
        .revisions()[
            "basics"
        ]
    )

    assert second is first

    assert payload[
        "confirmed_revision"
    ][
        "number"
    ] == 1


def test_creator_changed_section_creates_next_revision(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    resolve_current_creator_section(
        chooser_server
    )

    post_json(
        chooser_server,
        "/api/creator/continue",
        {},
    )

    creator_state.session().go_to_question(
        "display_name"
    )

    creator_state.answer_current(
        "display_name",
        "Ember Vale",
    )

    payload = post_json(
        chooser_server,
        "/api/creator/continue",
        {},
    )

    revision = (
        creator_state
        .revisions()[
            "basics"
        ]
    )

    assert revision.number == 2

    assert (
        revision.snapshot
        .answer_mapping()[
            "display_name"
        ]
        == "Ember Vale"
    )

    assert payload[
        "confirmed_revision"
    ][
        "number"
    ] == 2


def test_creator_javascript_exposes_automatic_section_continue(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert "/api/creator/continue" in javascript

    assert (
        "advanceAfterQuestion"
        in javascript
    )


def test_creator_stage_identity_drives_visual_theme(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    with urlopen(
        server_url(
            chooser_server,
            "/styles.css",
        ),
        timeout=2,
    ) as response:
        stylesheet = (
            response
            .read()
            .decode("utf-8")
        )

    assert (
        "document.body.dataset.creatorStage"
        in javascript
    )

    for stage_id in (
        "basics",
        "personality",
        "conversation",
        "relationship",
        "own_life",
        "voice_presentation",
        "starting_context",
    ):
        assert (
            f'data-creator-stage="{stage_id}"'
            in stylesheet
        )


def test_creator_start_checks_synthesis_readiness():
    backend = FakeCreatorSynthesisBackend()

    state = chooser.CompanionChooserState(
        [],
        synthesis_backend=backend,
    )

    session = state.start_creator()

    assert isinstance(
        session,
        CreationSession,
    )

    assert backend.readiness_calls == 1


def test_creator_start_fails_closed_when_synthesis_not_ready(
    tmp_path,
):
    backend = FakeCreatorSynthesisBackend(
        ready=False
    )

    server = (
        chooser.create_companion_chooser_server(
            [
                make_profile(
                    tmp_path,
                    "rowan",
                    "Rowan",
                ),
            ],
            synthesis_backend=backend,
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/creator/start",
                {},
            )

        error = exc_info.value

        assert error.code == 503

        try:
            payload = json.loads(
                error.read()
            )
        finally:
            error.close()

        assert payload[
            "readiness"
        ][
            "ready"
        ] is False

        assert payload[
            "readiness"
        ][
            "failure_kind"
        ] == "contract"

        assert (
            server
            .chooser_state
            .creator_state()
            .started()
            is False
        )

        assert (
            server
            .chooser_state
            .selected_companion()
            is None
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_creator_start_without_backend_fails_closed(
    tmp_path,
):
    server = (
        chooser.create_companion_chooser_server(
            [
                make_profile(
                    tmp_path,
                    "rowan",
                    "Rowan",
                ),
            ],
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/creator/start",
                {},
            )

        error = exc_info.value

        try:

            assert error.code == 503

        finally:

            error.close()

        assert (
            server
            .chooser_state
            .creator_state()
            .started()
            is False
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_model_status_exposes_safe_ready_configuration(
    chooser_server,
):
    payload = read_json(
        chooser_server,
        "/api/model/status",
    )

    assert payload["model"] == {
        "state": "ready",
        "ready": True,
        "host": "127.0.0.1:1234",
        "endpoint": "/v1/chat/completions",
        "requested_model": "test-model",
        "reported_model": "test-model",
        "elapsed_seconds": 0.01,
        "failure_kind": None,
        "message": None,
    }


def test_model_check_reports_unavailable_without_starting_creator(
    tmp_path,
):
    backend = FakeCreatorSynthesisBackend(
        ready=False
    )

    server = (
        chooser.create_companion_chooser_server(
            [
                make_profile(
                    tmp_path,
                    "rowan",
                    "Rowan",
                ),
            ],
            synthesis_backend=backend,
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint="/v1/chat/completions",
                    requested_model="test-model",
                )
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = post_json(
            server,
            "/api/model/check",
            {},
        )

        model = payload["model"]

        assert model["state"] == "unavailable"
        assert model["ready"] is False
        assert model["host"] == "127.0.0.1:1234"
        assert model["requested_model"] == "test-model"
        assert model["reported_model"] is None
        assert model["failure_kind"] == "contract"

        assert (
            server
            .chooser_state
            .creator_state()
            .started()
            is False
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_selection_requires_successful_model_check(
    tmp_path,
):
    backend = FakeCreatorSynthesisBackend()

    server = (
        chooser.create_companion_chooser_server(
            [
                make_profile(
                    tmp_path,
                    "rowan",
                    "Rowan",
                ),
            ],
            synthesis_backend=backend,
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint="/v1/chat/completions",
                    requested_model="test-model",
                )
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/select",
                {
                    "companion_id": "rowan",
                },
            )

        error = exc_info.value

        try:

            assert error.code == 503

        finally:

            error.close()

        post_json(
            server,
            "/api/model/check",
            {},
        )

        payload = post_json(
            server,
            "/api/select",
            {
                "companion_id": "rowan",
            },
        )

        assert payload[
            "selected"
        ][
            "id"
        ] == "rowan"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_chooser_page_contains_model_status_panel(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/",
        ),
        timeout=2,
    ) as response:
        html = (
            response
            .read()
            .decode("utf-8")
        )

    assert "Model status" in html
    assert "model-status-requested" in html
    assert "model-status-loaded" in html
    assert "model-check-button" in html


def test_chooser_javascript_checks_model_before_actions(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/chooser.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert "/api/model/status" in javascript
    assert "/api/model/check" in javascript
    assert "modelReady" in javascript
    assert "updateChooserButtons" in javascript
    assert "initializeModelStatus" in javascript


def test_creator_continue_returns_while_synthesis_is_running(
    tmp_path,
):
    gate = Event()

    backend = FakeCreatorSynthesisBackend(
        synthesis_gate=gate
    )

    server = (
        chooser.create_companion_chooser_server(
            [
                make_profile(
                    tmp_path,
                    "rowan",
                    "Rowan",
                ),
            ],
            synthesis_backend=backend,
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint="/v1/chat/completions",
                    requested_model="test-model",
                )
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        post_json(
            server,
            "/api/creator/start",
            {},
        )

        resolve_current_creator_section(
            server
        )

        payload = post_json(
            server,
            "/api/creator/continue",
            {},
        )

        assert backend.synthesis_started.wait(
            timeout=1
        )

        assert payload[
            "creator"
        ][
            "stage"
        ][
            "id"
        ] == "personality"

        assert payload[
            "creator"
        ][
            "synthesis"
        ][
            "identity"
        ][
            "status"
        ] == "synthesizing"

        gate.set()

        creator_state = (
            server
            .chooser_state
            .creator_state()
        )

        for _ in range(100):
            generation = (
                creator_state
                .synthesis_state()
                .generation(
                    "identity"
                )
            )

            if generation.status.value == "ready":
                break

            Event().wait(
                0.01
            )
        else:
            raise AssertionError(
                "identity synthesis did not finish"
            )

        assert generation.text == (
            "Generated identity section."
        )
    finally:
        gate.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_failed_section_synthesis_does_not_reverse_navigation(
    tmp_path,
):
    backend = FakeCreatorSynthesisBackend(
        synthesis_error="model generation failed"
    )

    server = (
        chooser.create_companion_chooser_server(
            [
                make_profile(
                    tmp_path,
                    "rowan",
                    "Rowan",
                ),
            ],
            synthesis_backend=backend,
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint="/v1/chat/completions",
                    requested_model="test-model",
                )
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        post_json(
            server,
            "/api/creator/start",
            {},
        )

        resolve_current_creator_section(
            server
        )

        payload = post_json(
            server,
            "/api/creator/continue",
            {},
        )

        assert payload[
            "creator"
        ][
            "stage"
        ][
            "id"
        ] == "personality"

        creator_state = (
            server
            .chooser_state
            .creator_state()
        )

        for _ in range(100):
            generation = (
                creator_state
                .synthesis_state()
                .generation(
                    "identity"
                )
            )

            if generation.status.value == "failed":
                break

            Event().wait(
                0.01
            )
        else:
            raise AssertionError(
                "identity synthesis failure "
                "was not recorded"
            )

        assert generation.error_message == (
            "model generation failed"
        )

        current = (
            creator_state
            .serialized_state()
        )

        assert current[
            "stage"
        ][
            "id"
        ] == "personality"

        assert current[
            "synthesis"
        ][
            "identity"
        ] == {
            "status": "failed",
            "attempt_number": 1,
            "error_message": (
                "model generation failed"
            ),
        }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def wait_for_synthesis_status(
    creator_state,
    output,
    status,
    *,
    attempt_number=None,
):
    for _ in range(200):
        generation = (
            creator_state
            .synthesis_state()
            .generation(
                output
            )
        )

        if (
            generation.status.value
            == status
            and (
                attempt_number is None
                or generation.attempt_number
                == attempt_number
            )
        ):
            return generation

        Event().wait(
            0.01
        )

    raise AssertionError(
        f"{output} did not reach "
        f"{status!r}"
    )


def test_successful_retry_clears_synthesis_failure_streak(
    tmp_path,
):
    backend = FakeCreatorSynthesisBackend(
        synthesis_error="model generation failed"
    )

    server = (
        chooser.create_companion_chooser_server(
            [
                make_profile(
                    tmp_path,
                    "rowan",
                    "Rowan",
                ),
            ],
            synthesis_backend=backend,
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint="/v1/chat/completions",
                    requested_model="test-model",
                )
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        post_json(
            server,
            "/api/creator/start",
            {},
        )

        resolve_current_creator_section(
            server
        )

        post_json(
            server,
            "/api/creator/continue",
            {},
        )

        creator_state = (
            server
            .chooser_state
            .creator_state()
        )

        wait_for_synthesis_status(
            creator_state,
            "identity",
            "failed",
            attempt_number=1,
        )

        state = creator_state.serialized_state()

        assert state[
            "synthesis_health"
        ][
            "consecutive_failures"
        ] == 1

        backend.synthesis_error = None

        post_json(
            server,
            "/api/creator/retry",
            {
                "output": "identity",
            },
        )

        wait_for_synthesis_status(
            creator_state,
            "identity",
            "ready",
            attempt_number=2,
        )

        state = creator_state.serialized_state()

        assert state[
            "synthesis_health"
        ] == {
            "consecutive_failures": 0,
            "failure_limit": 3,
            "progression_blocked": False,
        }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_three_consecutive_synthesis_failures_block_progression(
    tmp_path,
):
    backend = FakeCreatorSynthesisBackend(
        synthesis_error="model generation failed"
    )

    server = (
        chooser.create_companion_chooser_server(
            [
                make_profile(
                    tmp_path,
                    "rowan",
                    "Rowan",
                ),
            ],
            synthesis_backend=backend,
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint="/v1/chat/completions",
                    requested_model="test-model",
                )
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        post_json(
            server,
            "/api/creator/start",
            {},
        )

        resolve_current_creator_section(
            server
        )

        post_json(
            server,
            "/api/creator/continue",
            {},
        )

        creator_state = (
            server
            .chooser_state
            .creator_state()
        )

        wait_for_synthesis_status(
            creator_state,
            "identity",
            "failed",
            attempt_number=1,
        )

        for attempt in (
            2,
            3,
        ):
            post_json(
                server,
                "/api/creator/retry",
                {
                    "output": "identity",
                },
            )

            wait_for_synthesis_status(
                creator_state,
                "identity",
                "failed",
                attempt_number=attempt,
            )

        state = creator_state.serialized_state()

        assert state[
            "synthesis_health"
        ] == {
            "consecutive_failures": 3,
            "failure_limit": 3,
            "progression_blocked": True,
        }

        resolve_current_creator_section(
            server
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/creator/continue",
                {},
            )

        error = exc_info.value

        assert error.code == 409

        try:
            payload = json.loads(
                error.read()
            )
        finally:
            error.close()

        assert payload[
            "creator"
        ][
            "stage"
        ][
            "id"
        ] == "personality"

        assert payload[
            "creator"
        ][
            "synthesis_health"
        ][
            "progression_blocked"
        ] is True

        backend.synthesis_error = None

        post_json(
            server,
            "/api/creator/retry",
            {
                "output": "identity",
            },
        )

        wait_for_synthesis_status(
            creator_state,
            "identity",
            "ready",
            attempt_number=4,
        )

        payload = post_json(
            server,
            "/api/creator/continue",
            {},
        )

        assert payload[
            "creator"
        ][
            "stage"
        ][
            "id"
        ] == "conversation"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_creator_page_exposes_synthesis_status_and_alert(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    with urlopen(
        server_url(
            chooser_server,
            "/creator",
        ),
        timeout=2,
    ) as response:
        html = (
            response
            .read()
            .decode("utf-8")
        )

    assert "creator-synthesis-status" in html
    assert "creator-synthesis-alert" in html


def test_creator_javascript_supports_synthesis_retry_and_polling(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert "/api/creator/retry" in javascript
    assert "/api/model/check" in javascript
    assert "scheduleSynthesisPoll" in javascript
    assert "progression_blocked" in javascript
    assert "Retry failed" in javascript


def wait_for_creator_review(
    creator_state,
):
    for _ in range(300):
        state = (
            creator_state
            .serialized_state()
        )

        if (
            state["review"]["status"]
            == "ready"
        ):
            return state

        failed = [
            output
            for output, generation
            in state["synthesis"].items()
            if generation["status"]
            == "failed"
        ]

        if failed:
            raise AssertionError(
                "unexpected synthesis failure "
                f"while preparing review: {failed}"
            )

        Event().wait(
            0.01
        )

    raise AssertionError(
        "creator review did not become ready"
    )


def test_browser_creator_builds_review_from_isolated_sections(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    while (
        creator_state
        .session()
        .current_stage
        .id
        in chooser.QUESTIONNAIRE_STAGE_IDS
    ):
        resolve_current_creator_section(
            chooser_server
        )

        post_json(
            chooser_server,
            "/api/creator/continue",
            {},
        )

    state = wait_for_creator_review(
        creator_state
    )

    assert state[
        "stage"
    ][
        "id"
    ] == "review"

    assert state[
        "review"
    ][
        "status"
    ] == "ready"

    review = creator_state.review()

    assert review is not None
    assert review.display_name == "Rowan Vale"

    assert (
        review.synthesis.identity
        == "Generated identity section."
    )

    assert (
        review.synthesis.presentation
        == "Generated presentation section."
    )


def test_browser_creator_waits_for_running_synthesis_before_review(
    tmp_path,
):
    backend = FakeCreatorSynthesisBackend()

    server = (
        chooser.create_companion_chooser_server(
            [
                make_profile(
                    tmp_path,
                    "rowan",
                    "Rowan",
                ),
            ],
            synthesis_backend=backend,
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint="/v1/chat/completions",
                    requested_model="test-model",
                )
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    gate = Event()

    try:
        post_json(
            server,
            "/api/creator/start",
            {},
        )

        creator_state = (
            server
            .chooser_state
            .creator_state()
        )

        while (
            creator_state
            .session()
            .current_stage
            .id
            != "voice_presentation"
        ):
            resolve_current_creator_section(
                server
            )

            post_json(
                server,
                "/api/creator/continue",
                {},
            )

        backend.synthesis_gate = gate

        resolve_current_creator_section(
            server
        )

        post_json(
            server,
            "/api/creator/continue",
            {},
        )

        assert (
            creator_state
            .session()
            .current_stage
            .id
            == "starting_context"
        )

        resolve_current_creator_section(
            server
        )

        payload = post_json(
            server,
            "/api/creator/continue",
            {},
        )

        assert payload[
            "creator"
        ][
            "stage"
        ][
            "id"
        ] == "persona_synthesis"

        assert payload[
            "creator"
        ][
            "review"
        ] == {
            "status": "preparing",
        }

        assert creator_state.review() is None

        gate.set()

        state = wait_for_creator_review(
            creator_state
        )

        assert state[
            "stage"
        ][
            "id"
        ] == "review"

        assert (
            creator_state.review()
            is not None
        )
    finally:
        gate.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def complete_browser_creator_to_review(
    server,
):
    post_json(
        server,
        "/api/creator/start",
        {},
    )

    creator_state = (
        server
        .chooser_state
        .creator_state()
    )

    while (
        creator_state
        .session()
        .current_stage
        .id
        in chooser.QUESTIONNAIRE_STAGE_IDS
    ):
        resolve_current_creator_section(
            server
        )

        post_json(
            server,
            "/api/creator/continue",
            {},
        )

    return (
        creator_state,
        wait_for_creator_review(
            creator_state
        ),
    )


def test_ready_creator_review_serializes_editable_synthesis(
    chooser_server,
):
    creator_state, state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    assert state[
        "review"
    ][
        "display_name"
    ] == "Rowan Vale"

    assert state[
        "review"
    ][
        "synthesis"
    ][
        "identity"
    ] == "Generated identity section."

    assert state[
        "review"
    ][
        "synthesis"
    ][
        "presentation"
    ] == "Generated presentation section."

    assert state[
        "review"
    ][
        "synthesis_edited"
    ] is False

    assert creator_state.review() is not None


def test_creator_review_endpoint_applies_partial_synthesis_edits(
    chooser_server,
):
    creator_state, before = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    original_personality = before[
        "review"
    ][
        "synthesis"
    ][
        "personality"
    ]

    payload = post_json(
        chooser_server,
        "/api/creator/review",
        {
            "changes": {
                "identity": (
                    "Rowan is calm, observant, "
                    "and unmistakably herself."
                ),
            },
        },
    )

    assert payload[
        "creator"
    ][
        "review"
    ][
        "synthesis"
    ][
        "identity"
    ] == (
        "Rowan is calm, observant, "
        "and unmistakably herself."
    )

    assert payload[
        "creator"
    ][
        "review"
    ][
        "synthesis"
    ][
        "personality"
    ] == original_personality

    assert payload[
        "creator"
    ][
        "review"
    ][
        "synthesis_edited"
    ] is True

    assert (
        creator_state
        .review()
        .synthesis
        .identity
        == (
            "Rowan is calm, observant, "
            "and unmistakably herself."
        )
    )


def test_creator_review_endpoint_rejects_clearing_inner_life(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    original = (
        creator_state
        .review()
        .synthesis
        .inner_life
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/review",
            {
                "changes": {
                    "inner_life": None,
                },
            },
        )

    error = exc_info.value

    try:
        assert error.code == 400
    finally:
        error.close()

    assert (
        creator_state
        .review()
        .synthesis
        .inner_life
        == original
    )


def test_creator_review_endpoint_rejects_unknown_synthesis_field(
    chooser_server,
):
    complete_browser_creator_to_review(
        chooser_server
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/review",
            {
                "changes": {
                    "starting_context": (
                        "must stay structured"
                    ),
                },
            },
        )

    error = exc_info.value

    try:
        assert error.code == 400
    finally:
        error.close()


def test_creator_review_endpoint_requires_ready_review(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/review",
            {
                "changes": {
                    "identity": "Too early",
                },
            },
        )

    error = exc_info.value

    try:
        assert error.code == 409
    finally:
        error.close()


def test_creator_javascript_renders_and_edits_final_review(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert "/api/creator/review" in javascript
    assert "renderFinalReview" in javascript
    assert "saveReviewChanges" in javascript
    assert "Save review changes" in javascript
    assert "reviewFieldOrder" in javascript


def test_browser_creator_start_creates_durable_draft(
    chooser_server,
):
    payload = post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    creator = payload[
        "creator"
    ]

    assert creator[
        "draft"
    ][
        "saved"
    ] is True

    draft_id = creator[
        "draft"
    ][
        "id"
    ]

    assert draft_id

    draft = (
        chooser_server
        .creator_draft_store
        .load(
            draft_id
        )
    )

    assert (
        draft.draft_id
        == draft_id
    )

    assert (
        draft.session.current_stage_id
        == "basics"
    )

    assert draft.display_name is None


def test_browser_creator_answer_autosaves_draft(
    chooser_server,
):
    payload = post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    question = (
        creator_state
        .session()
        .current_question()
    )

    answer = creator_answer_for(
        question
    )

    updated = post_json(
        chooser_server,
        "/api/creator/answer",
        {
            "question_id": question.id,
            "answer": answer,
        },
    )

    draft_id = updated[
        "creator"
    ][
        "draft"
    ][
        "id"
    ]

    draft = (
        chooser_server
        .creator_draft_store
        .load(
            draft_id
        )
    )

    assert (
        draft
        .session
        .answer_mapping()[
            question.id
        ]
        == answer
    )


def test_confirmed_creator_section_autosaves_generation_checkpoint(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    resolve_current_creator_section(
        chooser_server
    )

    payload = post_json(
        chooser_server,
        "/api/creator/continue",
        {},
    )

    draft_id = payload[
        "creator"
    ][
        "draft"
    ][
        "id"
    ]

    draft = (
        chooser_server
        .creator_draft_store
        .load(
            draft_id
        )
    )

    assert (
        "basics"
        in {
            revision.stage_id
            for revision
            in draft.revisions
        }
    )

    identity = (
        draft
        .synthesis_state
        .generation(
            "identity"
        )
    )

    assert (
        identity.status.value
        in {
            "stale",
            "ready",
        }
    )


def test_browser_creator_review_edit_autosaves(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    draft_id = (
        creator_state
        .draft_id()
    )

    post_json(
        chooser_server,
        "/api/creator/review",
        {
            "changes": {
                "identity": (
                    "A manually refined identity."
                ),
            },
        },
    )

    draft = (
        chooser_server
        .creator_draft_store
        .load(
            draft_id
        )
    )

    assert (
        draft.review_synthesis
        is not None
    )

    assert (
        draft
        .review_synthesis
        .identity
        == "A manually refined identity."
    )

    assert (
        draft.review_synthesis_edited
        is True
    )


def test_browser_creator_surfaces_later_autosave_failure(
    chooser_server,
    monkeypatch,
):
    payload = post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    assert payload[
        "creator"
    ][
        "draft"
    ][
        "saved"
    ] is True

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    question = (
        creator_state
        .session()
        .current_question()
    )

    def fail_save(
        _draft,
    ):
        raise OSError(
            "simulated autosave failure"
        )

    monkeypatch.setattr(
        chooser_server
        .creator_draft_store,
        "save_existing",
        fail_save,
    )

    updated = post_json(
        chooser_server,
        "/api/creator/answer",
        {
            "question_id": question.id,
            "answer": creator_answer_for(
                question
            ),
        },
    )

    draft_state = updated[
        "creator"
    ][
        "draft"
    ]

    assert draft_state[
        "saved"
    ] is False

    assert (
        draft_state[
            "error_message"
        ]
        == "simulated autosave failure"
    )


def test_creator_javascript_warns_when_autosave_failed(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert (
        "could not be autosaved"
        in javascript
    )

    assert (
        "creator.draft.saved === false"
        in javascript
    )


def test_creator_state_resumes_saved_questionnaire_draft(
    tmp_path,
):
    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    original = chooser.CompanionCreatorWebState(
        FakeCreatorSynthesisBackend(),
        draft_store=store,
    )

    session = original.start()

    question = session.current_question()

    original.answer_current(
        question.id,
        creator_answer_for(
            question
        ),
    )

    draft_id = original.draft_id()

    saved = store.load(
        draft_id
    )

    resumed = chooser.CompanionCreatorWebState(
        FakeCreatorSynthesisBackend(),
        draft_store=store,
    )

    restored_session = resumed.resume(
        draft_id
    )

    snapshot = restored_session.snapshot()

    assert (
        snapshot.answers
        == saved.session.answer_mapping()
    )

    assert (
        snapshot.skipped_question_ids
        == saved.session.skipped_question_ids
    )

    assert (
        snapshot.completed_stage_ids
        == saved.session.completed_stage_ids
    )

    assert (
        snapshot.current_stage_id
        == saved.session.current_stage_id
    )

    assert (
        snapshot.current_question_id
        == saved.session.current_question_id
    )

    assert (
        snapshot
        .creation_progress
        .overall_fraction
        == saved.session.overall_floor
    )

    serialized = resumed.serialized_state()

    assert (
        serialized[
            "draft"
        ][
            "id"
        ]
        == draft_id
    )

    assert (
        serialized[
            "draft"
        ][
            "saved"
        ]
        is True
    )

    assert (
        serialized[
            "draft"
        ][
            "last_saved_at"
        ]
        == saved.updated_at.isoformat()
    )


def test_creator_state_resume_rejects_invalid_current_question(
    tmp_path,
):
    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    original = chooser.CompanionCreatorWebState(
        FakeCreatorSynthesisBackend(),
        draft_store=store,
    )

    original.start()

    draft_id = original.draft_id()

    draft_path = (
        store.root
        / draft_id
        / "creation.json"
    )

    payload = json.loads(
        draft_path.read_text(
            encoding="utf-8"
        )
    )

    payload[
        "session"
    ][
        "current_question_id"
    ] = "not_a_real_question"

    draft_path.write_text(
        json.dumps(
            payload,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    resumed = chooser.CompanionCreatorWebState(
        FakeCreatorSynthesisBackend(),
        draft_store=store,
    )

    with pytest.raises(
        ValueError,
        match="current question",
    ):
        resumed.resume(
            draft_id
        )


def test_creator_state_restores_edited_review(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    draft_id = (
        creator_state
        .draft_id()
    )

    post_json(
        chooser_server,
        "/api/creator/review",
        {
            "changes": {
                "identity": (
                    "A restored manually edited identity."
                ),
            },
        },
    )

    resumed = chooser.CompanionCreatorWebState(
        FakeCreatorSynthesisBackend(),
        draft_store=(
            chooser_server
            .creator_draft_store
        ),
    )

    session = resumed.resume(
        draft_id
    )

    assert (
        session.current_stage.id
        == "review"
    )

    review = resumed.review()

    assert review is not None

    assert (
        review.synthesis.identity
        == "A restored manually edited identity."
    )

    assert (
        review.synthesis_edited
        is True
    )


def test_resumed_stale_synthesis_can_be_retried(
    tmp_path,
    monkeypatch,
):
    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    original = chooser.CompanionCreatorWebState(
        FakeCreatorSynthesisBackend(),
        draft_store=store,
    )

    session = original.start()

    while not session.section_progress().complete:
        question = session.current_question()

        assert question is not None

        original.answer_current(
            question.id,
            creator_answer_for(
                question
            ),
        )

    monkeypatch.setattr(
        original,
        "_launch_synthesis_tasks",
        lambda tasks, session_token: None,
    )

    original.confirm_current_section()

    draft_id = original.draft_id()

    saved = store.load(
        draft_id
    )

    stale_generation = next(
        generation
        for generation
        in saved.synthesis_state.generations
        if generation.status.value
        == "stale"
    )

    resumed = chooser.CompanionCreatorWebState(
        FakeCreatorSynthesisBackend(),
        draft_store=store,
    )

    resumed.resume(
        draft_id
    )

    launched = []

    monkeypatch.setattr(
        resumed,
        "_launch_synthesis_tasks",
        lambda tasks, session_token: (
            launched.extend(
                tasks
            )
        ),
    )

    resumed.retry_synthesis_output(
        stale_generation.output
    )

    assert len(
        launched
    ) == 1

    generation = (
        resumed
        .synthesis_state()
        .generation(
            stale_generation.output
        )
    )

    assert (
        generation.status.value
        == "synthesizing"
    )

    assert (
        generation.attempt_number
        == stale_generation.attempt_number
        + 1
    )


def test_creator_drafts_api_exposes_only_resume_metadata(
    chooser_server,
):
    started = post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    question = (
        creator_state
        .session()
        .current_question()
    )

    assert question.id == "display_name"

    post_json(
        chooser_server,
        "/api/creator/answer",
        {
            "question_id": question.id,
            "answer": "Rowan Vale",
        },
    )

    payload = read_json(
        chooser_server,
        "/api/creator/drafts",
    )

    assert len(
        payload[
            "drafts"
        ]
    ) == 1

    draft = payload[
        "drafts"
    ][0]

    assert set(
        draft
    ) == {
        "draft_id",
        "display_name",
        "stage_id",
        "stage_title",
        "progress",
        "updated_at",
    }

    assert (
        draft[
            "draft_id"
        ]
        == started[
            "creator"
        ][
            "draft"
        ][
            "id"
        ]
    )

    assert (
        draft[
            "display_name"
        ]
        == "Rowan Vale"
    )

    assert (
        draft[
            "stage_id"
        ]
        == "basics"
    )

    assert (
        draft[
            "stage_title"
        ]
        == "The basics"
    )

    assert (
        0.0
        < draft[
            "progress"
        ]
        <= 1.0
    )

    assert isinstance(
        draft[
            "updated_at"
        ],
        str,
    )

    encoded = json.dumps(
        payload
    )

    for private_key in (
        '"answers"',
        '"synthesis"',
        '"context"',
        '"revisions"',
        '"provenance"',
    ):
        assert private_key not in encoded


def test_creator_drafts_api_supports_unnamed_draft(
    chooser_server,
):
    started = post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    payload = read_json(
        chooser_server,
        "/api/creator/drafts",
    )

    draft = payload[
        "drafts"
    ][0]

    assert (
        draft[
            "draft_id"
        ]
        == started[
            "creator"
        ][
            "draft"
        ][
            "id"
        ]
    )

    assert draft[
        "display_name"
    ] is None


def test_creator_resume_api_restores_saved_draft(
    chooser_server,
):
    first = post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    first_id = first[
        "creator"
    ][
        "draft"
    ][
        "id"
    ]

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    question = (
        creator_state
        .session()
        .current_question()
    )

    answered = post_json(
        chooser_server,
        "/api/creator/answer",
        {
            "question_id": question.id,
            "answer": "Rowan Vale",
        },
    )

    expected_question_id = answered[
        "creator"
    ][
        "current_question_id"
    ]

    second = post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    assert (
        second[
            "creator"
        ][
            "draft"
        ][
            "id"
        ]
        != first_id
    )

    resumed = post_json(
        chooser_server,
        "/api/creator/resume",
        {
            "draft_id": first_id,
        },
    )

    creator = resumed[
        "creator"
    ]

    assert (
        creator[
            "draft"
        ][
            "id"
        ]
        == first_id
    )

    assert (
        creator[
            "current_question_id"
        ]
        == expected_question_id
    )

    assert (
        chooser_server
        .chooser_state
        .creator_state()
        .session()
        .answers[
            "display_name"
        ]
        == "Rowan Vale"
    )

    assert (
        chooser_server
        .chooser_state
        .selected_companion()
        is None
    )


def test_creator_resume_api_rejects_missing_draft(
    chooser_server,
):
    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/resume",
            {
                "draft_id": (
                    "00000000-0000-0000-"
                    "0000-000000000000"
                ),
            },
        )

    error = exc_info.value

    try:
        assert error.code == 404

        payload = json.loads(
            error.read()
        )

        assert (
            payload[
                "error"
            ]
            == "Creator draft not found"
        )

    finally:
        error.close()


def test_chooser_javascript_exposes_resumable_drafts(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/chooser.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert (
        "/api/creator/drafts"
        in javascript
    )

    assert (
        "/api/creator/resume"
        in javascript
    )

    assert (
        "Continue creating"
        in javascript
    )

    assert (
        "Unnamed companion"
        in javascript
    )


def test_creator_javascript_can_regenerate_stale_synthesis(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert (
        'generation.status === "stale"'
        in javascript
    )

    assert (
        '"Regenerate"'
        in javascript
    )

    assert (
        "/api/creator/retry"
        in javascript
    )


def test_creator_page_has_stop_for_now_action(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    with urlopen(
        server_url(
            chooser_server,
            "/creator",
        ),
        timeout=2,
    ) as response:
        html = (
            response
            .read()
            .decode("utf-8")
        )

    assert "Stop for now" in html
    assert 'id="creator-stop-button"' in html
    assert "Your progress is saved automatically." in html
    assert "Back to companions" not in html


def test_creator_stop_for_now_requires_durable_save(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert (
        "creator.draft.saved === true"
        in javascript
    )

    assert (
        "stopForNowButton.disabled"
        in javascript
    )

    assert (
        'window.location.assign('
        in javascript
    )

    assert (
        '"Stay on this page until your progress "'
        in javascript
    )


def test_creator_draft_delete_api_removes_draft(
    chooser_server,
):
    started = post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    draft_id = (
        started[
            "creator"
        ][
            "draft"
        ][
            "id"
        ]
    )

    deleted = post_json(
        chooser_server,
        "/api/creator/drafts/delete",
        {
            "draft_id": draft_id,
        },
    )

    assert deleted == {
        "deleted": {
            "draft_id": draft_id,
        }
    }

    assert read_json(
        chooser_server,
        "/api/creator/drafts",
    ) == {
        "drafts": [],
    }

    assert (
        chooser_server
        .chooser_state
        .creator_state()
        .started()
        is False
    )


def test_creator_draft_delete_api_rejects_missing_draft(
    chooser_server,
):
    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/drafts/delete",
            {
                "draft_id": (
                    "00000000-0000-0000-"
                    "0000-000000000000"
                ),
            },
        )

    error = exc_info.value

    try:
        assert error.code == 404

        payload = json.loads(
            error.read()
        )

        assert (
            payload[
                "error"
            ]
            == "Creator draft not found"
        )

    finally:
        error.close()


def test_external_draft_deletion_cannot_be_resurrected_by_autosave(
    chooser_server,
):
    started = post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    draft_id = (
        started[
            "creator"
        ][
            "draft"
        ][
            "id"
        ]
    )

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    session = creator_state.session()

    question = session.current_question()

    assert question is not None

    chooser_server.creator_draft_store.delete(
        draft_id
    )

    creator_state.answer_current(
        question.id,
        creator_answer_for(
            question
        ),
    )

    assert not (
        chooser_server
        .creator_draft_store
        .root
        / draft_id
    ).exists()

    serialized = (
        creator_state
        .serialized_state()
    )

    assert (
        serialized[
            "draft"
        ][
            "saved"
        ]
        is False
    )


def test_chooser_has_confirmed_creator_draft_deletion_ui(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/",
        ),
        timeout=2,
    ) as response:
        html = (
            response
            .read()
            .decode("utf-8")
        )

    assert (
        "No longer interested in meeting this person?"
        in html
    )

    assert "Keep draft" in html
    assert "Delete draft" in html

    with urlopen(
        server_url(
            chooser_server,
            "/chooser.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert (
        "/api/creator/drafts/delete"
        in javascript
    )

    assert (
        "Deleting permanently removes the unfinished "
        in javascript
    )

    assert (
        "You won’t be able to continue from where "
        in javascript
    )


def test_creator_voice_setup_state_autosaves_and_restores(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    with pytest.raises(
        RuntimeError,
        match="voice setup",
    ):
        creator_state.set_voice_setup_flow(
            "clone"
        )

    creator_state.accept_review()

    workspace = (
        creator_state
        .set_voice_setup_flow(
            "clone"
        )
    )

    resolution = (
        chooser
        .CreatorVoiceSetupResolution
        .deferred()
    )

    creator_state.resolve_voice_setup(
        resolution
    )

    draft_id = (
        creator_state.draft_id()
    )

    saved = (
        chooser_server
        .creator_draft_store
        .load(
            draft_id
        )
    )

    assert (
        saved.voice_setup_workspace
        == workspace
    )

    assert (
        saved.voice_setup_resolution
        == resolution
    )

    assert (
        saved.review_voice_selection
        is None
    )

    resumed = chooser.CompanionCreatorWebState(
        FakeCreatorSynthesisBackend(),
        draft_store=(
            chooser_server
            .creator_draft_store
        ),
    )

    session = resumed.resume(
        draft_id
    )

    assert (
        session.current_stage.id
        == "voice_setup"
    )

    assert (
        resumed.voice_setup_workspace()
        == workspace
    )

    assert (
        resumed.voice_setup_resolution()
        == resolution
    )

    review = resumed.review()

    assert review is not None

    assert (
        review.voice_selection
        is None
    )

    serialized = (
        resumed.serialized_state()
    )

    assert (
        serialized[
            "voice_setup"
        ][
            "workspace"
        ][
            "active_flow"
        ]
        == "clone"
    )

    assert (
        serialized[
            "voice_setup"
        ][
            "resolution"
        ]
        == {
            "resolved": True,
            "has_voice": False,
            "disposition": "deferred",
        }
    )



def test_creator_ready_greeting_restores_serializes_and_survives_autosave(
    chooser_server,
):
    from dataclasses import replace

    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    creator_state.set_voice_setup_flow(
        "clone"
    )

    draft_id = (
        creator_state.draft_id()
    )

    store = (
        chooser_server
        .creator_draft_store
    )

    greeting = (
        "Hey — I’m Rowan. "
        "I’m glad you’re here."
    )

    saved = store.load(
        draft_id
    )

    store.save_existing(
        replace(
            saved,
            ready_greeting_state=(
                chooser
                .CreatorReadyGreetingState
                .succeeded(
                    attempt_number=1
                )
            ),
            ready_greeting=greeting,
        )
    )

    resumed = (
        chooser.CompanionCreatorWebState(
            FakeCreatorSynthesisBackend(),
            draft_store=store,
        )
    )

    session = resumed.resume(
        draft_id
    )

    assert (
        session.current_stage.id
        == "voice_setup"
    )

    assert (
        resumed.ready_greeting()
        == greeting
    )

    assert (
        resumed
        .ready_greeting_state()
        .ready
        is True
    )

    serialized = (
        resumed.serialized_state()
    )

    assert (
        serialized[
            "ready_greeting_generation"
        ][
            "status"
        ]
        == "ready"
    )

    assert (
        serialized[
            "ready_greeting"
        ]
        == greeting
    )

    resumed.set_voice_setup_flow(
        None
    )

    reloaded = store.load(
        draft_id
    )

    assert (
        reloaded.ready_greeting
        == greeting
    )

    resumed.delete_draft(
        draft_id
    )

    assert (
        resumed.ready_greeting()
        is None
    )

    resumed.start()

    assert (
        resumed.ready_greeting()
        is None
    )

    assert (
        resumed.serialized_state()[
            "ready_greeting"
        ]
        is None
    )


def test_creator_ready_greeting_generation_start_is_live_but_durable_checkpoint_is_interrupted(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    creator_state.resolve_voice_setup(
        chooser
        .CreatorVoiceSetupResolution
        .no_voice()
    )

    attempt = (
        creator_state
        .begin_ready_greeting_generation()
    )

    assert isinstance(
        attempt,
        chooser.CreatorReadyGreetingAttempt,
    )

    live = (
        creator_state
        .ready_greeting_state()
    )

    assert (
        live.status
        is chooser
        .CreatorReadyGreetingStatus
        .GENERATING
    )

    assert live.attempt_number == 1

    saved = (
        chooser_server
        .creator_draft_store
        .load(
            creator_state.draft_id()
        )
    )

    assert (
        saved.ready_greeting_state.status
        is chooser
        .CreatorReadyGreetingStatus
        .INTERRUPTED
    )

    assert (
        saved
        .ready_greeting_state
        .attempt_number
        == 1
    )

    assert saved.ready_greeting is None


def test_creator_ready_greeting_completion_is_exact_and_durable(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    creator_state.resolve_voice_setup(
        chooser
        .CreatorVoiceSetupResolution
        .deferred()
    )

    attempt = (
        creator_state
        .begin_ready_greeting_generation()
    )

    greeting = (
        creator_state
        .complete_ready_greeting_generation(
            attempt,
            (
                "  Hey — I’m Rowan. "
                "I’m glad you’re here.  "
            ),
        )
    )

    assert (
        greeting
        == (
            "Hey — I’m Rowan. "
            "I’m glad you’re here."
        )
    )

    assert (
        creator_state
        .ready_greeting()
        == greeting
    )

    assert (
        creator_state
        .ready_greeting_state()
        .ready
        is True
    )

    saved = (
        chooser_server
        .creator_draft_store
        .load(
            creator_state.draft_id()
        )
    )

    assert (
        saved.ready_greeting
        == greeting
    )

    assert (
        saved
        .ready_greeting_state
        .ready
        is True
    )


def test_creator_ready_greeting_failure_retry_rejects_stale_attempt(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    creator_state.resolve_voice_setup(
        chooser
        .CreatorVoiceSetupResolution
        .no_voice()
    )

    first = (
        creator_state
        .begin_ready_greeting_generation()
    )

    failed = (
        creator_state
        .fail_ready_greeting_generation(
            first,
            "Creator Model unavailable.",
        )
    )

    assert failed.retryable is True
    assert failed.attempt_number == 1

    second = (
        creator_state
        .begin_ready_greeting_generation()
    )

    assert second.attempt_number == 2

    with pytest.raises(
        RuntimeError,
        match="superseded",
    ):
        creator_state.complete_ready_greeting_generation(
            first,
            "Stale greeting.",
        )

    creator_state.complete_ready_greeting_generation(
        second,
        "Current greeting.",
    )

    assert (
        creator_state.ready_greeting()
        == "Current greeting."
    )


def test_creator_ready_greeting_waits_for_accepted_voice_delivery(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    canonical = (
        chooser.CanonicalVoiceIdentity(
            canonical_voice_id=(
                "Rowan Vale"
            ),
            source_provider_id="qwen",
            source_candidate_id=(
                "design-run-42-option-2"
            ),
            source_kind="designed",
        )
    )

    creator_state.resolve_voice_setup(
        chooser
        .CreatorVoiceSetupResolution
        .accepted(
            canonical
        )
    )

    with pytest.raises(
        RuntimeError,
        match="Voice delivery must be ready",
    ):
        creator_state.begin_ready_greeting_generation()

    delivery_attempt = (
        creator_state.begin_voice_delivery(
            "qwen"
        )
    )

    operation_id = (
        creator_state
        .voice_delivery_state()
        .operation_id
    )

    creator_state.complete_voice_delivery(
        delivery_attempt,
        "runtime-rowan-001",
        expected_operation_id=(
            operation_id
        ),
    )

    greeting_attempt = (
        creator_state
        .begin_ready_greeting_generation()
    )

    assert greeting_attempt.attempt_number == 1



@pytest.mark.parametrize(
    (
        "action_name",
        "expected_disposition",
    ),
    (
        (
            "defer_creator_voice",
            "deferred",
        ),
        (
            "choose_no_creator_voice",
            "no_voice",
        ),
    ),
)
def test_creator_ready_greeting_worker_starts_after_non_voice_resolution(
    chooser_server,
    action_name,
    expected_disposition,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    review = creator_state.review()

    requests = []
    called = Event()

    class FakeReadyGreetingGenerator:
        def generate_ready_greeting(
            self,
            request,
        ):
            requests.append(
                request
            )

            called.set()

            return chooser.ReadyGreetingResult(
                greeting=(
                    "Hey — I’m Rowan."
                )
            )

    chooser_state = (
        chooser_server
        .chooser_state
    )

    chooser_state._creator_ready_greeting_generator = (
        FakeReadyGreetingGenerator()
    )

    resolution = getattr(
        chooser_state,
        action_name,
    )()

    assert (
        resolution
        .disposition
        .value
        == expected_disposition
    )

    assert called.wait(
        timeout=2
    )

    for _ in range(
        200
    ):
        if (
            creator_state
            .ready_greeting_state()
            .ready
        ):
            break

        Event().wait(
            0.01
        )

    state = (
        creator_state
        .ready_greeting_state()
    )

    assert state.ready is True

    assert (
        creator_state.ready_greeting()
        == "Hey — I’m Rowan."
    )

    assert len(
        requests
    ) == 1

    request = requests[
        0
    ]

    assert isinstance(
        request,
        chooser.ReadyGreetingRequest,
    )

    assert (
        request.display_name
        == review.display_name
    )

    assert (
        request.synthesis
        == review.synthesis
    )

    assert (
        request.starting_context
        == review.context
    )


def test_creator_ready_greeting_worker_failure_is_durable(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    called = Event()

    class FailingReadyGreetingGenerator:
        def generate_ready_greeting(
            self,
            request,
        ):
            called.set()

            raise RuntimeError(
                "provider internals must not leak"
            )

    chooser_state = (
        chooser_server
        .chooser_state
    )

    chooser_state._creator_ready_greeting_generator = (
        FailingReadyGreetingGenerator()
    )

    chooser_state.choose_no_creator_voice()

    assert called.wait(
        timeout=2
    )

    for _ in range(
        200
    ):
        state = (
            creator_state
            .ready_greeting_state()
        )

        if (
            state.status
            is chooser
            .CreatorReadyGreetingStatus
            .FAILED
        ):
            break

        Event().wait(
            0.01
        )

    state = (
        creator_state
        .ready_greeting_state()
    )

    assert (
        state.status
        is chooser
        .CreatorReadyGreetingStatus
        .FAILED
    )

    assert (
        state.error_message
        == (
            "Ready greeting generation "
            "failed"
        )
    )

    assert (
        "provider internals"
        not in state.error_message
    )

    saved = (
        chooser_server
        .creator_draft_store
        .load(
            creator_state.draft_id()
        )
    )

    assert (
        saved
        .ready_greeting_state
        .status
        is chooser
        .CreatorReadyGreetingStatus
        .FAILED
    )

    assert saved.ready_greeting is None


def test_creator_voice_delivery_completion_triggers_ready_greeting(
    chooser_server,
    tmp_path,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    canonical = (
        chooser.CanonicalVoiceIdentity(
            canonical_voice_id=(
                "Rowan Vale"
            ),
            source_provider_id="qwen",
            source_candidate_id=(
                "design-run-42-option-2"
            ),
            source_kind="designed",
        )
    )

    creator_state.resolve_voice_setup(
        chooser
        .CreatorVoiceSetupResolution
        .accepted(
            canonical
        )
    )

    delivery_attempt = (
        creator_state.begin_voice_delivery(
            "qwen"
        )
    )

    operation_id = (
        creator_state
        .voice_delivery_state()
        .operation_id
    )

    audio_path = (
        tmp_path
        / "canonical.wav"
    )

    audio_path.write_bytes(
        b"RIFF"
        b"\x04\x00\x00\x00"
        b"WAVE"
    )

    asset = CanonicalVoiceAsset(
        identity=canonical,
        audio_path=audio_path,
        reference_text=(
            DEFAULT_CREATOR_VOICE_AUDITION_TEXT
        ),
        language="English",
        media_type="audio/wav",
    )

    class FakeCanonicalSource:
        def load(
            self,
            identity,
        ):
            assert identity == canonical
            return asset

    class FakeProvisioner:
        provider_id = "qwen"

        def provision(
            self,
            request,
        ):
            assert (
                request.operation_id
                == operation_id
            )

            return (
                CreatorVoiceDeliveryProvisioningResult(
                    provider_id="qwen",
                    voice_id=(
                        "runtime-rowan-001"
                    ),
                )
            )

    greeting_started = Event()

    chooser_state = (
        chooser_server
        .chooser_state
    )

    chooser_state.start_creator_ready_greeting_generation = (
        lambda: greeting_started.set()
    )

    chooser_state._run_creator_voice_delivery(
        attempt=delivery_attempt,
        canonical_voice=canonical,
        operation_id=operation_id,
        source=FakeCanonicalSource(),
        provisioner=FakeProvisioner(),
    )

    assert (
        creator_state
        .voice_delivery_state()
        .ready
        is True
    )

    assert greeting_started.is_set()


def test_creator_ready_greeting_missing_generator_records_failure(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    chooser_state = (
        chooser_server
        .chooser_state
    )

    chooser_state._creator_ready_greeting_generator = None

    chooser_state.defer_creator_voice()

    state = (
        creator_state
        .ready_greeting_state()
    )

    assert (
        state.status
        is chooser
        .CreatorReadyGreetingStatus
        .FAILED
    )

    assert (
        state.error_message
        == (
            "Ready greeting generation "
            "is not configured"
        )
    )

    assert creator_state.ready_greeting() is None



def test_creator_voice_delivery_state_starts_not_started(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    state = (
        creator_state
        .voice_delivery_state()
    )

    assert (
        state
        == CreatorVoiceDeliveryState()
    )

    serialized = (
        creator_state.serialized_state()
    )

    assert (
        serialized[
            "voice_setup"
        ][
            "delivery"
        ]
        == {
            "status": "not_started",
            "attempt_number": 0,
            "provider_id": None,
            "voice_id": None,
            "error_message": None,
            "stage": None,
        }
    )


def test_creator_voice_delivery_start_is_live_but_durable_checkpoint_is_interrupted(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    canonical = CanonicalVoiceIdentity(
        canonical_voice_id="Rowan Vale",
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    creator_state.resolve_voice_setup(
        chooser.CreatorVoiceSetupResolution
        .accepted(
            canonical
        )
    )

    attempt = (
        creator_state
        .begin_voice_delivery(
            "qwen"
        )
    )

    assert isinstance(
        attempt,
        CreatorVoiceDeliveryAttempt,
    )

    assert attempt.attempt_number == 1
    assert attempt.provider_id == "qwen"

    live = (
        creator_state
        .voice_delivery_state()
    )

    assert (
        live.status
        is CreatorVoiceDeliveryStatus
        .PROVISIONING
    )

    assert live.attempt_number == 1
    assert live.provider_id == "qwen"
    assert live.operation_id

    operation_id = live.operation_id

    saved = (
        chooser_server
        .creator_draft_store
        .load(
            creator_state.draft_id()
        )
    )

    assert (
        saved
        .voice_setup_resolution
        .canonical_voice
        == canonical
    )

    assert (
        saved
        .voice_delivery_state
        .status
        is CreatorVoiceDeliveryStatus
        .INTERRUPTED
    )

    assert (
        saved
        .voice_delivery_state
        .attempt_number
        == 1
    )

    assert (
        saved
        .voice_delivery_state
        .provider_id
        == "qwen"
    )

    assert (
        saved
        .voice_delivery_state
        .operation_id
        == operation_id
    )


def test_creator_voice_delivery_resume_and_retry_preserve_canonical_voice(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    canonical = CanonicalVoiceIdentity(
        canonical_voice_id="Rowan Vale",
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    creator_state.resolve_voice_setup(
        chooser.CreatorVoiceSetupResolution
        .accepted(
            canonical
        )
    )

    creator_state.begin_voice_delivery(
        "qwen"
    )

    draft_id = (
        creator_state.draft_id()
    )

    resumed = chooser.CompanionCreatorWebState(
        FakeCreatorSynthesisBackend(),
        draft_store=(
            chooser_server
            .creator_draft_store
        ),
    )

    session = resumed.resume(
        draft_id
    )

    assert (
        session.current_stage.id
        == "voice_setup"
    )

    assert (
        resumed
        .voice_setup_resolution()
        .canonical_voice
        == canonical
    )

    interrupted = (
        resumed.voice_delivery_state()
    )

    assert (
        interrupted.status
        is CreatorVoiceDeliveryStatus
        .INTERRUPTED
    )

    assert interrupted.retryable is True
    assert interrupted.attempt_number == 1
    assert interrupted.operation_id

    operation_id = (
        interrupted.operation_id
    )

    retried = (
        resumed.begin_voice_delivery(
            "qwen"
        )
    )

    assert isinstance(
        retried,
        CreatorVoiceDeliveryAttempt,
    )

    assert retried.attempt_number == 2
    assert retried.provider_id == "qwen"

    live = resumed.voice_delivery_state()

    assert (
        live.status
        is CreatorVoiceDeliveryStatus
        .PROVISIONING
    )

    assert live.attempt_number == 2

    assert (
        live.operation_id
        == operation_id
    )

    saved = (
        chooser_server
        .creator_draft_store
        .load(
            draft_id
        )
    )

    assert (
        saved
        .voice_setup_resolution
        .canonical_voice
        == canonical
    )

    assert (
        saved
        .voice_delivery_state
        .status
        is CreatorVoiceDeliveryStatus
        .INTERRUPTED
    )

    assert (
        saved
        .voice_delivery_state
        .attempt_number
        == 2
    )

    assert (
        saved
        .voice_delivery_state
        .operation_id
        == operation_id
    )


def test_creator_voice_delivery_failure_is_retryable_and_durable(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    canonical = CanonicalVoiceIdentity(
        canonical_voice_id="Rowan Vale",
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    creator_state.resolve_voice_setup(
        chooser.CreatorVoiceSetupResolution
        .accepted(
            canonical
        )
    )

    attempt = (
        creator_state.begin_voice_delivery(
            "qwen"
        )
    )

    failed = (
        creator_state
        .fail_voice_delivery(
            attempt,
            "Provider unavailable.",
        )
    )

    assert (
        failed.status
        is CreatorVoiceDeliveryStatus
        .FAILED
    )

    assert failed.retryable is True
    assert (
        failed.error_message
        == "Provider unavailable."
    )

    saved = (
        chooser_server
        .creator_draft_store
        .load(
            creator_state.draft_id()
        )
    )

    assert (
        saved.voice_delivery_state
        == failed
    )

    assert (
        saved
        .voice_setup_resolution
        .canonical_voice
        == canonical
    )


def test_creator_voice_delivery_stage_tracks_provisioning(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    canonical = CanonicalVoiceIdentity(
        canonical_voice_id="Rowan Vale",
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    creator_state.resolve_voice_setup(
        chooser.CreatorVoiceSetupResolution
        .accepted(
            canonical
        )
    )

    # Before provisioning starts, no stage is exposed.
    assert (
        creator_state.serialized_state()[
            "voice_setup"
        ][
            "delivery"
        ][
            "stage"
        ]
        is None
    )

    attempt = (
        creator_state.begin_voice_delivery(
            "qwen"
        )
    )

    creator_state.record_voice_delivery_stage(
        "extracting",
    )

    delivery = (
        creator_state.serialized_state()[
            "voice_setup"
        ][
            "delivery"
        ]
    )

    assert delivery["status"] == "provisioning"
    assert delivery["stage"] == "extracting"

    # Invalid stage values are ignored.
    creator_state.record_voice_delivery_stage("")
    creator_state.record_voice_delivery_stage(None)

    assert (
        creator_state.serialized_state()[
            "voice_setup"
        ][
            "delivery"
        ][
            "stage"
        ]
        == "extracting"
    )

    # Settling the attempt clears the stage.
    creator_state.complete_voice_delivery(
        attempt,
        "rowan-runtime-001",
    )

    delivery = (
        creator_state.serialized_state()[
            "voice_setup"
        ][
            "delivery"
        ]
    )

    assert delivery["status"] == "ready"
    assert delivery["stage"] is None

    # Stages recorded outside provisioning are ignored.
    creator_state.record_voice_delivery_stage(
        "extracting",
    )

    assert (
        creator_state.serialized_state()[
            "voice_setup"
        ][
            "delivery"
        ][
            "stage"
        ]
        is None
    )


def test_creator_voice_delivery_completion_is_durable(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    canonical = CanonicalVoiceIdentity(
        canonical_voice_id="Rowan Vale",
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    creator_state.resolve_voice_setup(
        chooser.CreatorVoiceSetupResolution
        .accepted(
            canonical
        )
    )

    attempt = (
        creator_state.begin_voice_delivery(
            "qwen"
        )
    )

    ready = (
        creator_state
        .complete_voice_delivery(
            attempt,
            "rowan-runtime-001",
        )
    )

    assert ready.ready is True
    assert ready.provider_id == "qwen"
    assert (
        ready.voice_id
        == "rowan-runtime-001"
    )

    saved = (
        chooser_server
        .creator_draft_store
        .load(
            creator_state.draft_id()
        )
    )

    assert (
        saved.voice_delivery_state
        == ready
    )

    serialized = (
        creator_state.serialized_state()
    )

    assert (
        serialized[
            "voice_setup"
        ][
            "delivery"
        ]
        == {
            "status": "ready",
            "attempt_number": 1,
            "provider_id": "qwen",
            "voice_id": (
                "rowan-runtime-001"
            ),
            "error_message": None,
            "stage": None,
        }
    )


def test_creator_voice_delivery_stale_attempt_cannot_settle_retry(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    canonical = CanonicalVoiceIdentity(
        canonical_voice_id="Rowan Vale",
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    creator_state.resolve_voice_setup(
        chooser.CreatorVoiceSetupResolution
        .accepted(
            canonical
        )
    )

    first = (
        creator_state.begin_voice_delivery(
            "qwen"
        )
    )

    creator_state.fail_voice_delivery(
        first,
        "First attempt failed.",
    )

    second = (
        creator_state.begin_voice_delivery(
            "qwen"
        )
    )

    assert second.attempt_number == 2

    with pytest.raises(
        RuntimeError,
        match="superseded",
    ):
        creator_state.complete_voice_delivery(
            first,
            "stale-runtime-voice",
        )

    with pytest.raises(
        RuntimeError,
        match="superseded",
    ):
        creator_state.fail_voice_delivery(
            first,
            "Late stale failure.",
        )

    current = (
        creator_state
        .voice_delivery_state()
    )

    assert (
        current.status
        is CreatorVoiceDeliveryStatus
        .PROVISIONING
    )

    assert current.attempt_number == 2
    assert current.provider_id == "qwen"
    assert current.voice_id is None
    assert current.error_message is None


def test_creator_ready_greeting_retry_route_starts_generation(
    chooser_server,
    monkeypatch,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    creator_state.resolve_voice_setup(
        chooser
        .CreatorVoiceSetupResolution
        .no_voice()
    )

    first = (
        creator_state
        .begin_ready_greeting_generation()
    )

    creator_state.fail_ready_greeting_generation(
        first,
        "Generation failed.",
    )

    called = []

    original = (
        chooser_server
        .chooser_state
        .start_creator_ready_greeting_generation
    )

    def start():
        called.append(
            True
        )

        return original()

    monkeypatch.setattr(
        chooser_server
        .chooser_state,
        "start_creator_ready_greeting_generation",
        start,
    )

    response = post_json(
        chooser_server,
        "/api/creator/ready-greeting/retry",
        {},
    )

    assert called == [
        True,
    ]

    assert (
        response[
            "creator"
        ][
            "ready_greeting_generation"
        ][
            "status"
        ]
        in {
            "generating",
            "failed",
            "ready",
        }
    )

    assert (
        creator_state
        .ready_greeting_state()
        .attempt_number
        == 2
    )


def test_creator_ready_greeting_retry_route_rejects_fields(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    creator_state.resolve_voice_setup(
        chooser
        .CreatorVoiceSetupResolution
        .no_voice()
    )

    with pytest.raises(
        HTTPError,
    ) as error:
        post_json(
            chooser_server,
            "/api/creator/ready-greeting/retry",
            {
                "attempt_number": 99,
            },
        )

    assert (
        error.value.code
        == 400
    )


def test_creator_voice_delivery_retry_route_starts_hidden_delivery(
    chooser_server,
    monkeypatch,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    canonical = CanonicalVoiceIdentity(
        canonical_voice_id="Rowan Vale",
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    creator_state.resolve_voice_setup(
        chooser.CreatorVoiceSetupResolution
        .accepted(
            canonical
        )
    )

    calls = []

    def start_delivery():
        calls.append(
            True
        )

        return (
            creator_state
            .begin_voice_delivery(
                "qwen"
            )
        )

    monkeypatch.setattr(
        chooser_server
        .chooser_state,
        "start_creator_voice_delivery",
        start_delivery,
    )

    response = post_json(
        chooser_server,
        "/api/creator/voice-delivery/retry",
        {},
    )

    assert calls == [
        True,
    ]

    delivery = (
        response[
            "creator"
        ][
            "voice_setup"
        ][
            "delivery"
        ]
    )

    assert delivery == {
        "status": "provisioning",
        "attempt_number": 1,
        "provider_id": "qwen",
        "voice_id": None,
        "error_message": None,
        "stage": None,
    }

    assert (
        "operation_id"
        not in json.dumps(
            response
        )
    )

    live = (
        creator_state
        .voice_delivery_state()
    )

    assert (
        live.status
        is CreatorVoiceDeliveryStatus
        .PROVISIONING
    )

    assert live.operation_id


def test_creator_voice_delivery_worker_runs_async_and_records_runtime_identity(
    tmp_path,
):
    gate = Event()
    started = Event()
    calls = []

    canonical = CanonicalVoiceIdentity(
        canonical_voice_id="Rowan Vale",
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    audio_path = (
        tmp_path
        / "canonical.wav"
    )

    audio_path.write_bytes(
        b"RIFF"
        b"\x04\x00\x00\x00"
        b"WAVE"
    )

    asset = CanonicalVoiceAsset(
        identity=canonical,
        audio_path=audio_path,
        reference_text=(
            DEFAULT_CREATOR_VOICE_AUDITION_TEXT
        ),
        language="English",
        media_type="audio/wav",
    )

    class FakeCanonicalSource:
        def load(
            self,
            identity,
        ):
            assert identity == canonical
            return asset

    class FakeProvisioner:
        provider_id = "qwen"

        def provision(
            self,
            request,
        ):
            calls.append(
                request
            )

            started.set()

            if not gate.wait(
                timeout=2
            ):
                raise RuntimeError(
                    "test delivery gate timed out"
                )

            return (
                CreatorVoiceDeliveryProvisioningResult(
                    provider_id="qwen",
                    voice_id="runtime-rowan-001",
                )
            )

    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model="test-model",
                )
            ),
            draft_store=store,
            creator_voice_canonical_asset_source=(
                FakeCanonicalSource()
            ),
            creator_voice_delivery_provisioner=(
                FakeProvisioner()
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.creator_draft_store = store
    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        creator_state.accept_review()

        creator_state.resolve_voice_setup(
            chooser
            .CreatorVoiceSetupResolution
            .accepted(
                canonical
            )
        )

        attempt = (
            server
            .chooser_state
            .start_creator_voice_delivery()
        )

        assert isinstance(
            attempt,
            CreatorVoiceDeliveryAttempt,
        )

        assert started.wait(
            timeout=1
        )

        live = (
            creator_state
            .voice_delivery_state()
        )

        assert (
            live.status
            is CreatorVoiceDeliveryStatus
            .PROVISIONING
        )

        assert live.operation_id

        assert len(calls) == 1

        assert (
            calls[0].canonical_asset
            is asset
        )

        assert (
            calls[0].operation_id
            == live.operation_id
        )

        gate.set()

        for _ in range(200):
            current = (
                creator_state
                .voice_delivery_state()
            )

            if current.ready:
                break

            Event().wait(
                0.01
            )
        else:
            raise AssertionError(
                "voice delivery did not become ready"
            )

        assert (
            current.provider_id
            == "qwen"
        )

        assert (
            current.voice_id
            == "runtime-rowan-001"
        )

        saved = store.load(
            creator_state.draft_id()
        )

        assert (
            saved
            .voice_setup_resolution
            .canonical_voice
            == canonical
        )

        assert (
            saved.voice_delivery_state
            == current
        )

    finally:
        gate.set()
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


def test_creator_voice_delivery_worker_failure_preserves_canonical_voice(
    tmp_path,
):
    canonical = CanonicalVoiceIdentity(
        canonical_voice_id="Rowan Vale",
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    audio_path = (
        tmp_path
        / "canonical.wav"
    )

    audio_path.write_bytes(
        b"RIFF"
        b"\x04\x00\x00\x00"
        b"WAVE"
    )

    asset = CanonicalVoiceAsset(
        identity=canonical,
        audio_path=audio_path,
        reference_text=(
            DEFAULT_CREATOR_VOICE_AUDITION_TEXT
        ),
        language="English",
        media_type="audio/wav",
    )

    class FakeCanonicalSource:
        def load(
            self,
            identity,
        ):
            assert identity == canonical
            return asset

    class FailingProvisioner:
        provider_id = "qwen"

        def provision(
            self,
            request,
        ):
            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    "Provisioning service unavailable."
                )
            )

    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model="test-model",
                )
            ),
            draft_store=store,
            creator_voice_canonical_asset_source=(
                FakeCanonicalSource()
            ),
            creator_voice_delivery_provisioner=(
                FailingProvisioner()
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.creator_draft_store = store
    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        creator_state.accept_review()

        creator_state.resolve_voice_setup(
            chooser
            .CreatorVoiceSetupResolution
            .accepted(
                canonical
            )
        )

        (
            server
            .chooser_state
            .start_creator_voice_delivery()
        )

        for _ in range(200):
            current = (
                creator_state
                .voice_delivery_state()
            )

            if (
                current.status
                is CreatorVoiceDeliveryStatus
                .FAILED
            ):
                break

            Event().wait(
                0.01
            )
        else:
            raise AssertionError(
                "voice delivery failure "
                "was not recorded"
            )

        assert current.retryable is True

        assert (
            current.error_message
            == "Provisioning service unavailable."
        )

        assert (
            creator_state
            .voice_setup_resolution()
            .canonical_voice
            == canonical
        )

        saved = store.load(
            creator_state.draft_id()
        )

        assert (
            saved
            .voice_setup_resolution
            .canonical_voice
            == canonical
        )

        assert (
            saved.voice_delivery_state
            == current
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


def test_creator_voice_delivery_operation_guard_rejects_stale_worker(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    canonical = CanonicalVoiceIdentity(
        canonical_voice_id="Rowan Vale",
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    creator_state.resolve_voice_setup(
        chooser.CreatorVoiceSetupResolution
        .accepted(
            canonical
        )
    )

    attempt = (
        creator_state.begin_voice_delivery(
            "qwen"
        )
    )

    current = (
        creator_state.voice_delivery_state()
    )

    assert current.operation_id

    with pytest.raises(
        RuntimeError,
        match="superseded",
    ):
        creator_state.complete_voice_delivery(
            attempt,
            "stale-runtime-voice",
            expected_operation_id=(
                "different-operation-id"
            ),
        )

    with pytest.raises(
        RuntimeError,
        match="superseded",
    ):
        creator_state.fail_voice_delivery(
            attempt,
            "Late stale failure.",
            expected_operation_id=(
                "different-operation-id"
            ),
        )

    after = (
        creator_state.voice_delivery_state()
    )

    assert after == current

    assert (
        after.status
        is CreatorVoiceDeliveryStatus
        .PROVISIONING
    )


def test_creator_voice_delivery_provider_change_starts_new_operation(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    canonical = CanonicalVoiceIdentity(
        canonical_voice_id="Rowan Vale",
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    creator_state.resolve_voice_setup(
        chooser.CreatorVoiceSetupResolution
        .accepted(
            canonical
        )
    )

    first = (
        creator_state.begin_voice_delivery(
            "qwen"
        )
    )

    first_operation_id = (
        creator_state
        .voice_delivery_state()
        .operation_id
    )

    creator_state.fail_voice_delivery(
        first,
        "Qwen unavailable.",
    )

    second = (
        creator_state.begin_voice_delivery(
            "future-provider"
        )
    )

    current = (
        creator_state
        .voice_delivery_state()
    )

    assert (
        second.provider_id
        == "future-provider"
    )

    assert (
        current.provider_id
        == "future-provider"
    )

    assert current.attempt_number == 2
    assert current.operation_id

    assert (
        current.operation_id
        != first_operation_id
    )


def test_creator_voice_delivery_start_requires_canonical_voice(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    creator_state.resolve_voice_setup(
        chooser.CreatorVoiceSetupResolution
        .deferred()
    )

    with pytest.raises(
        RuntimeError,
        match="accepted canonical voice",
    ):
        creator_state.begin_voice_delivery(
            "qwen"
        )


def test_creator_voice_delivery_start_rolls_back_on_autosave_failure(
    chooser_server,
    monkeypatch,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    canonical = CanonicalVoiceIdentity(
        canonical_voice_id="Rowan Vale",
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    creator_state.resolve_voice_setup(
        chooser.CreatorVoiceSetupResolution
        .accepted(
            canonical
        )
    )

    before = (
        creator_state
        .voice_delivery_state()
    )

    def fail_save(
        _draft,
    ):
        raise OSError(
            "simulated delivery autosave failure"
        )

    monkeypatch.setattr(
        chooser_server
        .creator_draft_store,
        "save_existing",
        fail_save,
    )

    with pytest.raises(
        chooser.CompanionCreatorPersistenceError,
        match=(
            "durably start voice delivery"
        ),
    ):
        creator_state.begin_voice_delivery(
            "qwen"
        )

    assert (
        creator_state
        .voice_delivery_state()
        == before
    )


def test_creator_voice_resolution_cannot_change_after_delivery_starts(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    original = CanonicalVoiceIdentity(
        canonical_voice_id="Rowan Vale",
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-42-option-2"
        ),
        source_kind="designed",
    )

    replacement = CanonicalVoiceIdentity(
        canonical_voice_id="Rowan Vale",
        source_provider_id="qwen",
        source_candidate_id=(
            "design-run-99-option-1"
        ),
        source_kind="designed",
    )

    creator_state.resolve_voice_setup(
        chooser.CreatorVoiceSetupResolution
        .accepted(
            original
        )
    )

    creator_state.begin_voice_delivery(
        "qwen"
    )

    with pytest.raises(
        RuntimeError,
        match=(
            "cannot change after delivery "
            "provisioning has started"
        ),
    ):
        creator_state.resolve_voice_setup(
            chooser.CreatorVoiceSetupResolution
            .accepted(
                replacement
            )
        )

    assert (
        creator_state
        .voice_setup_resolution()
        .canonical_voice
        == original
    )

    assert (
        creator_state
        .voice_delivery_state()
        .status
        is CreatorVoiceDeliveryStatus
        .PROVISIONING
    )

    saved = (
        chooser_server
        .creator_draft_store
        .load(
            creator_state.draft_id()
        )
    )

    assert (
        saved
        .voice_setup_resolution
        .canonical_voice
        == original
    )

    assert (
        saved
        .voice_delivery_state
        .status
        is CreatorVoiceDeliveryStatus
        .INTERRUPTED
    )


def test_creator_installed_voice_catalog_route_is_not_exposed(
    chooser_server,
):
    with pytest.raises(
        HTTPError,
    ) as exc_info:
        read_json(
            chooser_server,
            "/api/creator/voices",
        )

    error = exc_info.value

    try:
        assert error.code == 404
    finally:
        error.close()




def test_browser_creator_installed_voice_selection_route_is_not_exposed(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    post_json(
        chooser_server,
        "/api/creator/review/accept",
        {},
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/voice",
            {
                "voice_id": "legacy-installed-voice",
            },
        )

    error = exc_info.value

    try:
        assert error.code == 404
    finally:
        error.close()

    assert (
        creator_state
        .voice_setup_resolution()
        == (
            chooser
            .CreatorVoiceSetupResolution()
        )
    )

    assert (
        creator_state
        .review()
        .voice_selection
        is None
    )




def test_browser_creator_generated_voice_candidates_are_read_only_and_opaque(
    tmp_path,
):
    class FakeCandidateSource:
        def __init__(
            self,
        ):
            self.calls = 0

        def list_candidates(
            self,
        ):
            self.calls += 1

            return (
                CreatorVoiceCandidateListing(
                    candidate=(
                        CreatorVoiceCandidate(
                            provider_id="qwen",
                            candidate_id=(
                                "design-run-42-option-2"
                            ),
                            kind="designed",
                        )
                    ),
                    label="Warm designed voice",
                ),
                CreatorVoiceCandidateListing(
                    candidate=(
                        CreatorVoiceCandidate(
                            provider_id=(
                                "future-provider"
                            ),
                            candidate_id=(
                                "clone-preview-7"
                            ),
                            kind="cloned",
                        )
                    ),
                    label="Bright clone",
                ),
            )

    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    source = FakeCandidateSource()

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=store,
            creator_voice_candidate_source=(
                source
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.creator_draft_store = store
    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            read_json(
                server,
                "/api/creator/voice-candidates",
            )

        error = exc_info.value

        try:
            assert error.code == 409
        finally:
            error.close()

        assert source.calls == 0

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        draft_id = (
            creator_state.draft_id()
        )

        before = store.load(
            draft_id
        )

        assert (
            before.review_voice_selection
            is None
        )

        payload = read_json(
            server,
            "/api/creator/voice-candidates",
        )

        assert source.calls == 1

        # The chooser preserves the source's ordering; it no longer
        # re-sorts alphabetically (newest-first comes from the store).
        assert [
            candidate["label"]
            for candidate
            in payload["candidates"]
        ] == [
            "Warm designed voice",
            "Bright clone",
        ]

        assert [
            candidate["kind"]
            for candidate
            in payload["candidates"]
        ] == [
            "designed",
            "cloned",
        ]

        for candidate in (
            payload["candidates"]
        ):
            assert (
                candidate["id"]
                .startswith(
                    "candidate-"
                )
            )

        encoded = json.dumps(
            payload
        )

        assert "qwen" not in encoded

        assert (
            "future-provider"
            not in encoded
        )

        assert (
            "design-run-42-option-2"
            not in encoded
        )

        assert (
            "clone-preview-7"
            not in encoded
        )

        after = store.load(
            draft_id
        )

        assert (
            after.review_voice_selection
            is None
        )

        assert (
            after.updated_at
            == before.updated_at
        )

        assert (
            creator_state
            .review()
            .voice_selection
            is None
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_browser_creator_generated_voice_candidates_fail_closed_without_source(
    tmp_path,
):
    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=(
                chooser.CreatorDraftStore(
                    tmp_path
                    / "creator-drafts"
                )
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        complete_browser_creator_to_review(
            server
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            read_json(
                server,
                "/api/creator/voice-candidates",
            )

        error = exc_info.value

        try:
            assert error.code == 503
        finally:
            error.close()

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_browser_creator_generated_voice_candidate_audition_is_read_only(
    tmp_path,
):
    candidate = (
        CreatorVoiceCandidate(
            provider_id="qwen",
            candidate_id=(
                "design-run-42-option-2"
            ),
            kind="designed",
        )
    )

    class FakeCandidateSource:
        def list_candidates(
            self,
        ):
            return (
                CreatorVoiceCandidateListing(
                    candidate=candidate,
                    label="Designed option 2",
                ),
            )

    class FakeVoiceAuditioner:
        def __init__(
            self,
        ):
            self.calls = []

        def audition(
            self,
            request,
        ):
            self.calls.append(
                request
            )

            return CreatorVoiceAuditionResult(
                audio=(
                    b"RIFF"
                    b"\x04\x00\x00\x00"
                    b"WAVE"
                ),
                media_type="audio/wav",
            )

    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    auditioner = (
        FakeVoiceAuditioner()
    )

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=store,
            creator_voice_candidate_source=(
                FakeCandidateSource()
            ),
            creator_voice_auditioner=(
                auditioner
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.creator_draft_store = store
    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        draft_id = (
            creator_state.draft_id()
        )

        before = store.load(
            draft_id
        )

        assert (
            before.review_voice_selection
            is None
        )

        catalog = read_json(
            server,
            "/api/creator/voice-candidates",
        )

        choice = (
            catalog[
                "candidates"
            ][0]
        )

        assert (
            choice["id"]
            != candidate.candidate_id
        )

        request = Request(
            server_url(
                server,
                (
                    "/api/creator/"
                    "voice-candidates/audition"
                ),
            ),
            data=json.dumps(
                {
                    "candidate_id": (
                        choice[
                            "id"
                        ]
                    ),
                }
            ).encode(
                "utf-8"
            ),
            headers={
                "Content-Type": (
                    "application/json"
                ),
            },
            method="POST",
        )

        with urlopen(
            request,
            timeout=2,
        ) as response:
            assert (
                response.headers
                .get_content_type()
                == "audio/wav"
            )

            assert (
                response.headers[
                    "Cache-Control"
                ]
                == "no-store"
            )

            audio = response.read()

        assert audio == (
            b"RIFF"
            b"\x04\x00\x00\x00"
            b"WAVE"
        )

        assert len(
            auditioner.calls
        ) == 1

        audition = (
            auditioner.calls[0]
        )

        assert (
            audition.target
            == candidate
        )

        assert audition.text == (
            DEFAULT_CREATOR_VOICE_AUDITION_TEXT
        )

        assert (
            creator_state
            .review()
            .voice_selection
            is None
        )

        after = store.load(
            draft_id
        )

        assert (
            after.review_voice_selection
            is None
        )

        assert (
            after.updated_at
            == before.updated_at
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                (
                    "/api/creator/"
                    "voice-candidates/audition"
                ),
                {
                    "candidate_id": (
                        "candidate-does-not-exist"
                    ),
                },
            )

        error = exc_info.value

        try:
            assert error.code == 404
        finally:
            error.close()

        assert len(
            auditioner.calls
        ) == 1

        assert (
            creator_state
            .review()
            .voice_selection
            is None
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_browser_creator_generated_voice_candidate_audition_fails_closed_without_capability(
    tmp_path,
):
    class FakeCandidateSource:
        def list_candidates(
            self,
        ):
            return (
                CreatorVoiceCandidateListing(
                    candidate=(
                        CreatorVoiceCandidate(
                            provider_id="qwen",
                            candidate_id=(
                                "candidate-001"
                            ),
                            kind="designed",
                        )
                    ),
                    label="Designed option",
                ),
            )

    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=store,
            creator_voice_candidate_source=(
                FakeCandidateSource()
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.creator_draft_store = store
    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        catalog = read_json(
            server,
            "/api/creator/voice-candidates",
        )

        candidate_id = (
            catalog[
                "candidates"
            ][0][
                "id"
            ]
        )

        before = store.load(
            creator_state.draft_id()
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                (
                    "/api/creator/"
                    "voice-candidates/audition"
                ),
                {
                    "candidate_id": (
                        candidate_id
                    ),
                },
            )

        error = exc_info.value

        try:
            assert error.code == 503
        finally:
            error.close()

        after = store.load(
            creator_state.draft_id()
        )

        assert (
            creator_state
            .review()
            .voice_selection
            is None
        )

        assert (
            after.review_voice_selection
            is None
        )

        assert (
            after.updated_at
            == before.updated_at
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_browser_creator_installed_voice_audition_route_is_not_exposed(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    post_json(
        chooser_server,
        "/api/creator/review/accept",
        {},
    )

    before = (
        chooser_server
        .creator_draft_store
        .load(
            creator_state.draft_id()
        )
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/voices/audition",
            {
                "voice_id": "legacy-installed-voice",
            },
        )

    error = exc_info.value

    try:
        assert error.code == 404
    finally:
        error.close()

    after = (
        chooser_server
        .creator_draft_store
        .load(
            creator_state.draft_id()
        )
    )

    assert (
        after.voice_setup_workspace
        == before.voice_setup_workspace
    )

    assert (
        after.voice_setup_resolution
        == before.voice_setup_resolution
    )

    assert (
        creator_state
        .review()
        .voice_selection
        is None
    )







def test_creator_javascript_offers_voice_setup_hub(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode(
                "utf-8"
            )
        )

    assert (
        "Create a voice"
        in javascript
    )

    assert (
        "Clone from a voice clip"
        in javascript
    )

    assert (
        "Not now — add a voice later"
        in javascript
    )

    assert (
        "No voice"
        in javascript
    )

    assert (
        "/api/creator/voice-setup/flow"
        in javascript
    )

    assert (
        "/api/creator/voice/no-voice"
        in javascript
    )

    assert (
        "/api/creator/voices"
        not in javascript
    )

    assert (
        "Choose their voice"
        not in javascript
    )

    assert (
        "Use this voice"
        in javascript
    )





def test_creator_javascript_wires_real_voice_design_candidate_flow(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode(
                "utf-8"
            )
        )

    for expected in (
        "Describe the voice",
        "Generate voice preview",
        "Audition",
        "Use this voice",
        "/api/creator/voice-design",
        "/api/creator/voice-candidates",
        "/api/creator/voice-candidates/audition",
        "/api/creator/voice-candidates/accept",
        "/api/creator/voice-candidates/keep",
        "Shaping their voice",
        "response.blob()",
        "new Audio(",
    ):
        assert expected in javascript

    assert (
        "Voice Design generation is not available in this "
        "build yet."
        not in javascript
    )


def test_creator_javascript_separates_review_and_voice_setup(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    review_start = javascript.index(
        "function renderFinalReview"
    )

    voice_start = javascript.index(
        "function renderVoiceSetup"
    )

    continue_start = javascript.index(
        "async function continueSection",
        voice_start,
    )

    review_block = javascript[
        review_start:voice_start
    ]

    voice_block = javascript[
        voice_start:continue_start
    ]

    assert (
        "buildVoiceSetupHub"
        not in review_block
    )

    assert (
        "buildVoiceSetupHub"
        in voice_block
    )

    assert (
        "buildVoiceSetupSubflow"
        in voice_block
    )

    assert (
        "Continue to Voice Setup"
        in review_block
    )

    assert (
        "/api/creator/review/accept"
        in javascript
    )



def redirect_browser_creation_storage(
    monkeypatch,
    tmp_path,
):
    definitions_dir = (
        tmp_path
        / "created-definitions"
    )

    data_home = (
        tmp_path
        / "created-data"
    )

    monkeypatch.setenv(
        "COMPANION_DEFINITIONS_DIR",
        str(definitions_dir),
    )

    monkeypatch.setenv(
        "COMPANION_DATA_HOME",
        str(data_home),
    )

    return (
        definitions_dir,
        data_home,
    )


def complete_creator_ready_greeting_for_creation(
    creator_state,
):
    """
    Cross the final Ready-greeting boundary for creation-mechanics tests.

    These tests are not testing model generation, so they use deterministic
    greeting text while still exercising the production lifecycle contract.
    """

    state = (
        creator_state
        .ready_greeting_state()
    )

    if state.ready:
        greeting = (
            creator_state
            .ready_greeting()
        )

        assert greeting is not None

        return greeting

    if (
        state.status
        is chooser
        .CreatorReadyGreetingStatus
        .GENERATING
    ):
        attempt = (
            chooser
            .CreatorReadyGreetingAttempt(
                attempt_number=(
                    state.attempt_number
                )
            )
        )
    else:
        attempt = (
            creator_state
            .begin_ready_greeting_generation()
        )

    return (
        creator_state
        .complete_ready_greeting_generation(
            attempt,
            (
                "Hey — I’m Rowan. "
                "I’m glad you’re here."
            ),
        )
    )


def complete_browser_creator_with_voice(
    server,
):
    """
    Complete the creator through a fully Ready deferred-voice state.

    Generic creation-mechanics tests use deferred Voice Setup because they
    are not testing canonical voice acceptance or runtime provisioning.
    """

    creator_state, _state = (
        complete_browser_creator_to_review(
            server
        )
    )

    creator_state.accept_review()

    assert (
        creator_state
        .session()
        .current_stage
        .id
        == "voice_setup"
    )

    creator_state.resolve_voice_setup(
        chooser
        .CreatorVoiceSetupResolution
        .deferred()
    )

    complete_creator_ready_greeting_for_creation(
        creator_state
    )

    return (
        creator_state,
        creator_state.serialized_state(),
    )

def test_browser_creator_create_requires_final_review(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    draft_id = creator_state.draft_id()

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/create",
            {},
        )

    error = exc_info.value

    try:
        assert error.code == 409
    finally:
        error.close()

    assert (
        chooser_server
        .chooser_state
        .created_companion()
        is None
    )

    assert (
        creator_state
        .session()
        .current_stage
        .id
        != "creation"
    )

    assert (
        chooser_server
        .creator_draft_store
        .root
        / draft_id
    ).is_dir()


def test_browser_creator_create_requires_voice_setup(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/create",
            {},
        )

    error = exc_info.value

    try:
        assert error.code == 409
    finally:
        error.close()

    assert (
        creator_state
        .session()
        .current_stage
        .id
        == "review"
    )

    assert (
        chooser_server
        .chooser_state
        .created_companion()
        is None
    )


def test_browser_creator_create_requires_voice_setup_decision(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    draft_id = creator_state.draft_id()

    creator_state.accept_review()

    assert (
        creator_state
        .session()
        .current_stage
        .id
        == "voice_setup"
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/create",
            {},
        )

    error = exc_info.value

    try:
        assert error.code == 400
    finally:
        error.close()

    assert (
        creator_state
        .session()
        .current_stage
        .id
        == "voice_setup"
    )

    assert creator_state.review() is not None

    assert (
        chooser_server
        .chooser_state
        .created_companion()
        is None
    )

    assert (
        chooser_server
        .creator_draft_store
        .root
        / draft_id
    ).is_dir()


def test_browser_creator_create_requires_ready_greeting(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    draft_id = (
        creator_state.draft_id()
    )

    creator_state.accept_review()

    creator_state.resolve_voice_setup(
        chooser
        .CreatorVoiceSetupResolution
        .deferred()
    )

    assert (
        creator_state
        .ready_greeting_state()
        .ready
        is False
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/create",
            {},
        )

    error = exc_info.value

    try:
        assert error.code == 409
    finally:
        error.close()

    assert (
        chooser_server
        .chooser_state
        .created_companion()
        is None
    )

    assert (
        chooser_server
        .creator_draft_store
        .root
        / draft_id
    ).is_dir()

@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        "",
        0,
        False,
        {
            "unexpected": True,
        },
    ],
)
def test_browser_creator_create_rejects_nonempty_or_nonobject_payload(
    chooser_server,
    payload,
):
    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/create",
            payload,
        )

    error = exc_info.value

    try:
        assert error.code == 400
    finally:
        error.close()

    assert (
        chooser_server
        .chooser_state
        .created_companion()
        is None
    )


def test_browser_creator_create_rejects_malformed_json(
    chooser_server,
):
    request = Request(
        server_url(
            chooser_server,
            "/api/creator/create",
        ),
        data=b"{",
        headers={
            "Content-Type": "application/json",
        },
        method="POST",
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        urlopen(
            request,
            timeout=2,
        )

    error = exc_info.value

    try:
        assert error.code == 400
    finally:
        error.close()

    assert (
        chooser_server
        .chooser_state
        .created_companion()
        is None
    )


def test_browser_creator_create_persists_and_registers_profile(
    chooser_server,
    tmp_path,
    monkeypatch,
):
    definitions_dir, data_home = (
        redirect_browser_creation_storage(
            monkeypatch,
            tmp_path,
        )
    )

    creator_state, _state = (
        complete_browser_creator_with_voice(
            chooser_server
        )
    )

    draft_id = creator_state.draft_id()

    before_ids = {
        companion.id
        for companion
        in (
            chooser_server
            .chooser_state
            .companions()
        )
    }

    assert "rowan-vale" not in before_ids

    payload = post_json(
        chooser_server,
        "/api/creator/create",
        {},
    )

    assert payload == {
        "created": {
            "id": "rowan-vale",
            "display_name": "Rowan Vale",
        },
    }

    created = (
        chooser_server
        .chooser_state
        .created_companion()
    )

    assert created is not None
    assert created.id == "rowan-vale"
    assert created.display_name == "Rowan Vale"

    assert (
        created.definition_dir
        == definitions_dir
        / "rowan-vale"
    )

    assert (
        created.data_dir
        == data_home
        / "companions"
        / "rowan-vale"
    )

    assert created.definition_dir.is_dir()
    assert created.data_dir.is_dir()
    assert created.prompt_file.is_file()
    assert created.memory_db_path.is_file()

    assert (
        chooser_server
        .chooser_state
        .companion(
            "rowan-vale"
        )
        is created
    )

    ids = [
        companion.id
        for companion
        in (
            chooser_server
            .chooser_state
            .companions()
        )
    ]

    assert ids.count(
        "rowan-vale"
    ) == 1

    serialized = read_json(
        chooser_server,
        "/api/companions",
    )

    serialized_ids = [
        companion[
            "id"
        ]
        for companion
        in serialized[
            "companions"
        ]
    ]

    assert serialized_ids.count(
        "rowan-vale"
    ) == 1

    assert (
        chooser_server
        .chooser_state
        .selected_companion()
        is None
    )

    assert not (
        chooser_server
        .creator_draft_store
        .root
        / draft_id
    ).exists()

    repeated = post_json(
        chooser_server,
        "/api/creator/create",
        {},
    )

    assert repeated == payload

    repeated_ids = [
        companion.id
        for companion
        in (
            chooser_server
            .chooser_state
            .companions()
        )
    ]

    assert repeated_ids.count(
        "rowan-vale"
    ) == 1


def test_browser_creator_completion_survives_successful_draft_cleanup(
    chooser_server,
    tmp_path,
    monkeypatch,
):
    redirect_browser_creation_storage(
        monkeypatch,
        tmp_path,
    )

    creator_state, _state = (
        complete_browser_creator_with_voice(
            chooser_server
        )
    )

    expected_greeting = (
        creator_state
        .ready_greeting()
    )

    assert expected_greeting is not None

    post_json(
        chooser_server,
        "/api/creator/create",
        {},
    )

    assert creator_state.session() is None
    assert creator_state.ready_greeting() is None

    completion = read_json(
        chooser_server,
        "/api/creator/completion",
    )[
        "completion"
    ]

    assert completion == {
        "created": {
            "id": "rowan-vale",
            "display_name": "Rowan Vale",
        },
        "ready_greeting": expected_greeting,
        "audio_available": False,
        "draft_cleanup_warning": None,
    }

    assert (
        chooser_server
        .chooser_state
        .selected_companion()
        is None
    )

    with urlopen(
        server_url(
            chooser_server,
            "/creator",
        ),
        timeout=2,
    ) as response:
        assert response.status == 200


def test_browser_creator_ready_audio_uses_finalized_runtime_voice_and_caches(
    chooser_server,
    tmp_path,
    monkeypatch,
):
    from types import SimpleNamespace

    redirect_browser_creation_storage(
        monkeypatch,
        tmp_path,
    )

    creator_state, _state = (
        complete_browser_creator_with_voice(
            chooser_server
        )
    )

    expected_greeting = (
        creator_state
        .ready_greeting()
    )

    assert expected_greeting is not None

    post_json(
        chooser_server,
        "/api/creator/create",
        {},
    )

    state = (
        chooser_server
        .chooser_state
    )

    created = (
        state.created_companion()
    )

    assert created is not None

    # Final runtime delivery persistence is already covered by the
    # canonical-voice creation tests. This test isolates the Creator
    # completion audio seam using exactly that finalized provider-owned
    # delivery shape.
    finalized = SimpleNamespace(
        id=created.id,
        display_name=(
            created.display_name
        ),
        voice_provider="qwen",
        voice_name=(
            "runtime-rowan-test"
        ),
    )

    with state._lock:
        state._created_companion = (
            finalized
        )

        state._created_ready_audio_path = (
            None
        )

    completion = read_json(
        chooser_server,
        "/api/creator/completion",
    )[
        "completion"
    ]

    assert (
        completion[
            "audio_available"
        ]
        is True
    )

    audio_path = (
        tmp_path
        / "creator-ready.wav"
    )

    audio_bytes = (
        b"RIFF"
        + (b"\x00" * 4)
        + b"WAVE"
        + b"creator-ready"
    )

    audio_path.write_bytes(
        audio_bytes
    )

    resolved = []
    generated = []

    class FakeProvider:
        def synthesize(
            self,
            request,
        ):
            generated.append(
                request
            )

            return str(
                audio_path
            )

    configured_selection = object()

    def fake_resolve(
        provider_id,
        selection,
    ):
        resolved.append(
            (
                provider_id,
                selection,
            )
        )

        return FakeProvider()

    monkeypatch.setattr(
        chooser,
        "resolve_runtime_speech_provider",
        fake_resolve,
    )

    chooser_server.application_settings = (
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                speech_provider=(
                    configured_selection
                ),
            )
        )
    )

    def fetch_audio():
        request = Request(
            server_url(
                chooser_server,
                "/api/creator/ready-audio",
            ),
            data=b"{}",
            headers={
                "Content-Type": (
                    "application/json"
                ),
            },
            method="POST",
        )

        with urlopen(
            request,
            timeout=2,
        ) as response:
            return response.read()

    assert fetch_audio() == audio_bytes
    assert fetch_audio() == audio_bytes

    assert resolved == [
        (
            "qwen",
            configured_selection,
        ),
    ]

    assert len(generated) == 1

    request = generated[0]

    assert request.text == (
        chooser.prepare_text_for_speech(
            expected_greeting
        )
    )

    assert (
        request.companion_id
        == "rowan-vale"
    )

    assert (
        request.voice_id
        == "runtime-rowan-test"
    )

    assert (
        state.selected_companion()
        is None
    )


def test_browser_creator_collision_preserves_review_and_draft(
    chooser_server,
    tmp_path,
    monkeypatch,
):
    definitions_dir, data_home = (
        redirect_browser_creation_storage(
            monkeypatch,
            tmp_path,
        )
    )

    creator_state, _state = (
        complete_browser_creator_with_voice(
            chooser_server
        )
    )

    draft_id = creator_state.draft_id()

    collision_dir = (
        definitions_dir
        / "rowan-vale"
    )

    collision_dir.mkdir(
        parents=True
    )

    marker = (
        collision_dir
        / "existing.txt"
    )

    marker.write_text(
        "must survive",
        encoding="utf-8",
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/create",
            {},
        )

    error = exc_info.value

    try:
        assert error.code == 409
    finally:
        error.close()

    assert marker.read_text(
        encoding="utf-8"
    ) == "must survive"

    assert (
        creator_state
        .session()
        .current_stage
        .id
        == "voice_setup"
    )

    assert creator_state.review() is not None

    assert (
        chooser_server
        .chooser_state
        .created_companion()
        is None
    )

    assert (
        chooser_server
        .creator_draft_store
        .root
        / draft_id
    ).is_dir()

    assert not (
        data_home
        / "companions"
        / "rowan-vale"
    ).exists()


def test_browser_creator_persistence_failure_preserves_review_and_draft(
    chooser_server,
    tmp_path,
    monkeypatch,
):
    redirect_browser_creation_storage(
        monkeypatch,
        tmp_path,
    )

    creator_state, _state = (
        complete_browser_creator_with_voice(
            chooser_server
        )
    )

    draft_id = creator_state.draft_id()

    def fail_creation(
        _seed,
        **_kwargs,
    ):
        raise OSError(
            "simulated persistence failure"
        )

    monkeypatch.setattr(
        chooser,
        "create_companion",
        fail_creation,
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/create",
            {},
        )

    error = exc_info.value

    try:
        assert error.code == 500
    finally:
        error.close()

    assert (
        creator_state
        .session()
        .current_stage
        .id
        == "voice_setup"
    )

    assert creator_state.review() is not None

    assert (
        chooser_server
        .chooser_state
        .created_companion()
        is None
    )

    assert (
        chooser_server
        .creator_draft_store
        .root
        / draft_id
    ).is_dir()

    assert (
        chooser_server
        .chooser_state
        .selected_companion()
        is None
    )


def test_browser_creator_cleanup_failure_retries_without_recreating(
    chooser_server,
    tmp_path,
    monkeypatch,
):
    redirect_browser_creation_storage(
        monkeypatch,
        tmp_path,
    )

    creator_state, _state = (
        complete_browser_creator_with_voice(
            chooser_server
        )
    )

    draft_id = creator_state.draft_id()

    real_create = chooser.create_companion
    create_calls = []

    def counting_create(
        seed,
        **kwargs,
    ):
        create_calls.append(
            seed.id
        )

        return real_create(
            seed,
            **kwargs,
        )

    monkeypatch.setattr(
        chooser,
        "create_companion",
        counting_create,
    )

    store = (
        chooser_server
        .creator_draft_store
    )

    real_delete = store.delete
    delete_calls = []

    def flaky_delete(
        target_draft_id,
    ):
        delete_calls.append(
            target_draft_id
        )

        if len(delete_calls) == 1:
            raise chooser.CreatorDraftStorageError(
                "simulated cleanup failure"
            )

        return real_delete(
            target_draft_id
        )

    monkeypatch.setattr(
        store,
        "delete",
        flaky_delete,
    )

    first = post_json(
        chooser_server,
        "/api/creator/create",
        {},
    )

    assert first[
        "created"
    ] == {
        "id": "rowan-vale",
        "display_name": "Rowan Vale",
    }

    assert (
        "draft_cleanup_warning"
        in first
    )

    assert create_calls == [
        "rowan-vale"
    ]

    assert (
        chooser_server
        .chooser_state
        .selected_companion()
        is None
    )

    assert (
        store.root
        / draft_id
    ).is_dir()

    saved = store.load(
        draft_id
    )

    assert (
        saved
        .session
        .current_stage_id
        == "creation"
    )

    assert "review" in (
        saved
        .session
        .completed_stage_ids
    )

    assert "creation" in (
        saved
        .session
        .completed_stage_ids
    )

    assert (
        creator_state
        .session()
        .current_stage
        .id
        == "creation"
    )

    second = post_json(
        chooser_server,
        "/api/creator/create",
        {},
    )

    assert second == {
        "created": {
            "id": "rowan-vale",
            "display_name": "Rowan Vale",
        },
    }

    assert create_calls == [
        "rowan-vale"
    ]

    assert len(
        delete_calls
    ) == 2

    assert not (
        store.root
        / draft_id
    ).exists()

    assert (
        creator_state.session()
        is None
    )

    ids = [
        companion.id
        for companion
        in (
            chooser_server
            .chooser_state
            .companions()
        )
    ]

    assert ids.count(
        "rowan-vale"
    ) == 1


def test_browser_creator_concurrent_create_requests_persist_once(
    chooser_server,
    tmp_path,
    monkeypatch,
):
    redirect_browser_creation_storage(
        monkeypatch,
        tmp_path,
    )

    complete_browser_creator_with_voice(
        chooser_server
    )

    real_create = chooser.create_companion

    creation_started = Event()
    release_creation = Event()

    create_calls = []

    def slow_create(
        seed,
        **kwargs,
    ):
        create_calls.append(
            seed.id
        )

        creation_started.set()

        if not release_creation.wait(
            timeout=2
        ):
            raise RuntimeError(
                "test creation gate timed out"
            )

        return real_create(
            seed,
            **kwargs,
        )

    monkeypatch.setattr(
        chooser,
        "create_companion",
        slow_create,
    )

    state = (
        chooser_server
        .chooser_state
    )

    results = []
    errors = []

    def run_create():
        try:
            results.append(
                state
                .create_creator_companion()
            )
        except Exception as exc:
            errors.append(
                exc
            )

    first = Thread(
        target=run_create,
    )

    second = Thread(
        target=run_create,
    )

    first.start()

    assert creation_started.wait(
        timeout=2
    )

    second.start()

    release_creation.set()

    first.join(
        timeout=2
    )

    second.join(
        timeout=2
    )

    assert not first.is_alive()
    assert not second.is_alive()

    assert errors == []

    assert create_calls == [
        "rowan-vale"
    ]

    assert len(
        results
    ) == 2

    assert (
        results[0][0].id
        == "rowan-vale"
    )

    assert (
        results[1][0].id
        == "rowan-vale"
    )

    ids = [
        companion.id
        for companion
        in state.companions()
    ]

    assert ids.count(
        "rowan-vale"
    ) == 1

    assert (
        state.selected_companion()
        is None
    )



def test_creator_javascript_finishes_on_ready_screen_before_chooser(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    start = javascript.index(
        "async function "
        "createCompanionFromVoiceSetup"
    )

    end = javascript.index(
        "async function resolveCreatorVoiceSetup",
        start,
    )

    creation_flow = javascript[
        start:end
    ]

    assert (
        '"/api/creator/create"'
        in creation_flow
    )

    assert (
        "loadCreatorCompletion"
        in creation_flow
    )

    assert (
        "window.location.assign("
        not in creation_flow
    )

    assert (
        '"/api/creator/completion"'
        in javascript
    )

    assert (
        '"/api/creator/ready-audio"'
        in javascript
    )

    assert (
        "renderCreatorCompletion"
        in javascript
    )

    assert (
        "playCreatorReadyGreetingAudio"
        in javascript
    )

    assert (
        "new Audio("
        in javascript
    )

    assert (
        '"Back to companions"'
        in javascript
    )

    assert (
        "initializeCreatorPage"
        in javascript
    )

    completion_lookup = javascript.index(
        '"/api/creator/completion"'
    )

    creator_state_lookup = javascript.rindex(
        '"/api/creator/state"'
    )

    assert (
        completion_lookup
        < creator_state_lookup
    )


def test_created_browser_companion_can_be_selected_for_runtime_handoff(
    chooser_server,
    tmp_path,
    monkeypatch,
):
    redirect_browser_creation_storage(
        monkeypatch,
        tmp_path,
    )

    complete_browser_creator_with_voice(
        chooser_server
    )

    created_payload = post_json(
        chooser_server,
        "/api/creator/create",
        {},
    )

    assert created_payload == {
        "created": {
            "id": "rowan-vale",
            "display_name": "Rowan Vale",
        },
    }

    state = (
        chooser_server
        .chooser_state
    )

    created = (
        state
        .created_companion()
    )

    assert created is not None

    assert (
        state.selected_companion()
        is None
    )

    assert (
        state.wait_for_selection(
            timeout=0
        )
        is None
    )

    selected_payload = post_json(
        chooser_server,
        "/api/select",
        {
            "companion_id": (
                created.id
            ),
        },
    )

    assert selected_payload == {
        "selected": {
            "id": "rowan-vale",
            "display_name": "Rowan Vale",
        },
    }

    selected = (
        state
        .selected_companion()
    )

    assert selected is created

    handed_off = (
        state
        .wait_for_selection(
            timeout=0
        )
    )

    assert handed_off is created

    assert (
        handed_off.definition_dir
        == created.definition_dir
    )

    assert (
        handed_off.data_dir
        == created.data_dir
    )

def test_creator_back_endpoint_moves_to_previous_answered_question(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    session = (
        creator_state
        .session()
    )

    session.answer_question(
        "display_name",
        "Rowan Vale",
    )

    session.go_to_question(
        "identity_concept"
    )

    payload = post_json(
        chooser_server,
        "/api/creator/back",
        {},
    )

    assert (
        payload[
            "creator"
        ][
            "current_question_id"
        ]
        == "display_name"
    )


def test_creator_revisited_answer_advances_to_next_visible_question(
    chooser_server,
):
    post_json(
        chooser_server,
        "/api/creator/start",
        {},
    )

    creator_state = (
        chooser_server
        .chooser_state
        .creator_state()
    )

    session = (
        creator_state
        .session()
    )

    session.answer_question(
        "display_name",
        "Rowan Vale",
    )

    session.answer_question(
        "identity_concept",
        (
            "A thoughtful independent person "
            "with a strong curiosity about the world."
        ),
    )

    session.go_to_question(
        "display_name"
    )

    creator_state.answer_current(
        "display_name",
        "Ember Vale",
    )

    assert (
        session.current_question().id
        == "identity_concept"
    )


def test_creator_javascript_uses_single_question_navigation(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    with urlopen(
        server_url(
            chooser_server,
            "/styles.css",
        ),
        timeout=2,
    ) as response:
        stylesheet = (
            response
            .read()
            .decode("utf-8")
        )

    assert (
        '"/api/creator/back"'
        in javascript
    )

    assert (
        "transitionCreatorState"
        in javascript
    )

    assert (
        "creator.questions.find("
        in javascript
    )

    assert (
        "creator-question-card"
        in javascript
    )

    assert (
        "creator-question-card"
        in stylesheet
    )

    assert (
        "creator-choice-grid"
        in stylesheet
    )

    assert (
        ":has(input:checked)"
        in stylesheet
    )

def test_creator_javascript_handles_skipped_blank_and_motion_override(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    with open(
        "web/creator.html",
        encoding="utf-8",
    ) as handle:
        html = handle.read()

    assert "formHasAnswer" in javascript
    assert "advanceAfterQuestion" in javascript

    assert (
        'question.skipped'
        in javascript
    )

    assert (
        '"/api/creator/skip"'
        in javascript
    )

    assert (
        '"/api/creator/continue"'
        in javascript
    )

    assert (
        "CREATOR_MOTION_STORAGE_KEY"
        in javascript
    )

    assert (
        "prefers-reduced-motion: reduce"
        in javascript
    )

    assert (
        "creator-motion-toggle"
        in html
    )

    assert (
        "response.text()"
        in javascript
    )

def test_creator_frontend_keeps_revisited_sections_sequential(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert (
        "async function advanceAfterQuestion("
        in javascript
    )

    assert (
        "creator.current_question_id"
        in javascript
    )

    assert (
        "=== questionId"
        in javascript
    )

    assert (
        "reachedEnd"
        in javascript
    )

    assert (
        "advanceAfterQuestion(\n"
        "      creator,\n"
        "      question.id\n"
        "    )"
        in javascript
    )


def test_creator_frontend_preserves_active_form_during_synthesis_poll(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert (
        "const preserveQuestionForm = ("
        in javascript
    )

    assert (
        'document.body.dataset.creatorStage'
        in javascript
    )

    assert (
        '!== "voice_setup"'
        in javascript
    )

    assert (
        "preserveQuestionForm,"
        in javascript
    )

    assert (
        "browserStillAtPollOrigin"
        in javascript
    )

    assert (
        "serverStillAtPollOrigin"
        in javascript
    )

    assert (
        "renderSynthesisStatus("
        in javascript
    )

    assert (
        "renderSynthesisAlert("
        in javascript
    )


def test_creator_frontend_uses_five_stop_scale_slider(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    with urlopen(
        server_url(
            chooser_server,
            "/styles.css",
        ),
        timeout=2,
    ) as response:
        stylesheet = (
            response
            .read()
            .decode("utf-8")
        )

    assert 'input.type = "range"' in javascript
    assert 'input.min = "1"' in javascript
    assert 'input.max = "5"' in javascript
    assert 'input.step = "1"' in javascript

    assert (
        "creator-scale-dot"
        in javascript
    )

    assert (
        ".creator-scale-input"
        in stylesheet
    )

    assert (
        ".creator-scale-dot"
        in stylesheet
    )

    assert (
        "creator-scale-option"
        not in javascript
    )


def test_creator_layout_places_generation_beside_questions_then_below(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/styles.css",
        ),
        timeout=2,
    ) as response:
        stylesheet = (
            response
            .read()
            .decode("utf-8")
        )

    assert (
        "Creator questionnaire workspace layout"
        in stylesheet
    )

    assert (
        '"questions status"'
        in stylesheet
    )

    assert (
        "@media (max-width: 980px)"
        in stylesheet
    )

    assert (
        '"questions"\n'
        '      "status"'
        in stylesheet
    )



def test_creator_resources_are_external_by_default(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    resources = (
        creator_state
        .serialized_state()[
            "resources"
        ]
    )

    assert resources == {
        "management": "external",
        "release_state": "external",
        "release_error": None,
    }


def test_managed_creator_resources_wait_for_explicit_handoff_in_voice_setup(
    tmp_path,
):
    lifecycle = (
        FakeCreatorResourceLifecycle()
    )

    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=store,
            creator_resource_lifecycle=(
                lifecycle
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.creator_draft_store = store

    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        assert lifecycle.release_policy_calls == 0
        assert lifecycle.release_calls == 0

        creator_state.accept_review()

        assert (
            creator_state
            .session()
            .current_stage
            .id
            == "voice_setup"
        )

        # Entering Voice Setup is not itself a concrete voice workload.
        assert lifecycle.release_policy_calls == 0
        assert lifecycle.release_calls == 0

        creator_state.release_creator_resources()

        assert lifecycle.release_policy_calls == 1
        assert lifecycle.release_calls == 1

        resources = (
            creator_state
            .serialized_state()[
                "resources"
            ]
        )

        assert resources == {
            "management": "managed",
            "release_state": "released",
            "release_error": None,
        }

        # Navigating inside Voice Setup does not request another handoff.
        creator_state.set_voice_setup_flow(
            "design"
        )

        creator_state.set_voice_setup_flow(
            None
        )

        # Resolving Voice Setup also remains state-only. A concrete speech
        # workload will request resources when it actually needs them.
        creator_state.resolve_voice_setup(
            chooser
            .CreatorVoiceSetupResolution
            .deferred()
        )

        assert lifecycle.release_policy_calls == 1
        assert lifecycle.release_calls == 1

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)



def test_explicit_creator_resource_release_failure_is_non_destructive(
    tmp_path,
):
    lifecycle = (
        FakeCreatorResourceLifecycle(
            release_error=RuntimeError(
                "simulated release failure"
            )
        )
    )

    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=store,
            creator_resource_lifecycle=(
                lifecycle
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.creator_draft_store = store

    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        creator_state.accept_review()

        assert (
            creator_state
            .session()
            .current_stage
            .id
            == "voice_setup"
        )

        assert lifecycle.release_policy_calls == 0
        assert lifecycle.release_calls == 0

        # Simulate a future concrete voice workload explicitly
        # requesting handoff.
        creator_state.release_creator_resources()

        assert lifecycle.release_policy_calls == 1
        assert lifecycle.release_calls == 1

        resources = (
            creator_state
            .serialized_state()[
                "resources"
            ]
        )

        assert resources == {
            "management": "managed",
            "release_state": "failed",
            "release_error": (
                "Creator model resources "
                "could not be released."
            ),
        }

        # Persona review and Voice Setup state remain usable even when the
        # explicit resource handoff fails.
        assert (
            creator_state.review()
            is not None
        )

        workspace = (
            creator_state
            .set_voice_setup_flow(
                "clone"
            )
        )

        assert (
            workspace.active_flow.value
            == "clone"
        )

        resolution = (
            creator_state
            .resolve_voice_setup(
                chooser
                .CreatorVoiceSetupResolution
                .deferred()
            )
        )

        assert (
            resolution
            == (
                chooser
                .CreatorVoiceSetupResolution
                .deferred()
            )
        )

        # Saving navigation/resolution does not retry resource handoff.
        assert lifecycle.release_policy_calls == 1
        assert lifecycle.release_calls == 1

        assert (
            creator_state
            .serialized_state()[
                "resources"
            ]
            == resources
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)



def test_start_creator_ensures_managed_resources(
    tmp_path,
):
    backend = (
        FakeCreatorSynthesisBackend()
    )

    lifecycle = (
        FakeCreatorResourceLifecycle()
    )

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=backend,
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=(
                chooser.CreatorDraftStore(
                    tmp_path
                    / "creator-drafts"
                )
            ),
            creator_resource_lifecycle=(
                lifecycle
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    try:
        server.chooser_state.start_creator()

        assert lifecycle.ensure_calls == 1
        assert lifecycle.release_calls == 0
        assert backend.readiness_calls == 1

    finally:
        server.server_close()


def test_voice_setup_resume_waits_for_explicit_resource_handoff(
    tmp_path,
):
    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    first_server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=store,
            host="127.0.0.1",
            port=0,
        )
    )

    first_server.creator_draft_store = store
    first_server.chooser_state.refresh_model_readiness()

    first_thread = Thread(
        target=first_server.serve_forever,
        daemon=True,
    )

    first_thread.start()

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                first_server
            )
        )

        creator_state.accept_review()

        draft_id = creator_state.draft_id()

    finally:
        first_server.shutdown()
        first_server.server_close()
        first_thread.join(timeout=2)

    lifecycle = (
        FakeCreatorResourceLifecycle()
    )

    second_server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=store,
            creator_resource_lifecycle=(
                lifecycle
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    try:
        session = (
            second_server
            .chooser_state
            .resume_creator(
                draft_id
            )
        )

        assert (
            session.current_stage.id
            == "voice_setup"
        )

        # Resuming Voice Setup should not load the Creator model only
        # to unload it, and should not request release either.
        assert lifecycle.ensure_calls == 0
        assert lifecycle.release_policy_calls == 0
        assert lifecycle.release_calls == 0

        creator_state = (
            second_server
            .chooser_state
            .creator_state()
        )

        creator_state.release_creator_resources()

        assert lifecycle.release_policy_calls == 1
        assert lifecycle.release_calls == 1

        resources = (
            creator_state
            .serialized_state()[
                "resources"
            ]
        )

        assert (
            resources[
                "release_state"
            ]
            == "released"
        )

    finally:
        second_server.server_close()


def test_creator_javascript_surfaces_resource_release_failure(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/creator.js",
        ),
        timeout=2,
    ) as response:
        javascript = (
            response
            .read()
            .decode("utf-8")
        )

    assert "creator.resources" in javascript
    assert "resources.release_error" in javascript

    assert (
        "Creator model resources could not "
        in javascript
    )

    assert (
        "be released."
        in javascript
    )



def test_explicit_creator_resource_handoff_can_retain_resources(
    tmp_path,
):
    lifecycle = (
        FakeCreatorResourceLifecycle(
            release_required=False
        )
    )

    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=store,
            creator_resource_lifecycle=(
                lifecycle
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.creator_draft_store = store
    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        creator_state.accept_review()

        assert (
            creator_state
            .session()
            .current_stage
            .id
            == "voice_setup"
        )

        assert lifecycle.release_policy_calls == 0
        assert lifecycle.release_calls == 0

        creator_state.release_creator_resources()

        assert lifecycle.release_policy_calls == 1
        assert lifecycle.release_calls == 0

        resources = (
            creator_state
            .serialized_state()[
                "resources"
            ]
        )

        assert resources == {
            "management": "managed",
            "release_state": "retained",
            "release_error": None,
        }

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)



def test_browser_creator_deferred_voice_creates_without_voice_configuration(
    chooser_server,
    tmp_path,
    monkeypatch,
):
    import tomllib

    definitions_dir, data_home = (
        redirect_browser_creation_storage(
            monkeypatch,
            tmp_path,
        )
    )

    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    draft_id = creator_state.draft_id()

    accepted = post_json(
        chooser_server,
        "/api/creator/review/accept",
        {},
    )

    assert accepted[
        "creator"
    ][
        "stage"
    ][
        "id"
    ] == "voice_setup"

    assert (
        creator_state
        .voice_setup_resolution()
        == (
            chooser
            .CreatorVoiceSetupResolution()
        )
    )

    deferred = post_json(
        chooser_server,
        "/api/creator/voice/defer",
        {},
    )

    assert deferred[
        "creator"
    ][
        "draft"
    ][
        "saved"
    ] is True

    assert (
        creator_state
        .review()
        .voice_selection
        is None
    )

    assert (
        creator_state
        .voice_setup_resolution()
        == (
            chooser
            .CreatorVoiceSetupResolution
            .deferred()
        )
    )

    saved = (
        chooser_server
        .creator_draft_store
        .load(
            draft_id
        )
    )

    assert (
        saved.review_voice_selection
        is None
    )

    assert (
        saved.voice_setup_resolution
        == (
            chooser
            .CreatorVoiceSetupResolution
            .deferred()
        )
    )

    complete_creator_ready_greeting_for_creation(
        creator_state
    )

    payload = post_json(
        chooser_server,
        "/api/creator/create",
        {},
    )

    assert payload == {
        "created": {
            "id": "rowan-vale",
            "display_name": "Rowan Vale",
        },
    }

    created = (
        chooser_server
        .chooser_state
        .created_companion()
    )

    assert created is not None

    assert created.canonical_voice is None
    assert created.voice_disposition == "deferred"
    assert created.voice_provider is None
    assert created.voice_name is None

    assert (
        created.definition_dir
        == definitions_dir
        / "rowan-vale"
    )

    assert (
        created.data_dir
        == data_home
        / "companions"
        / "rowan-vale"
    )

    manifest_path = (
        created.definition_dir
        / "companion.toml"
    )

    with manifest_path.open(
        "rb"
    ) as handle:
        manifest = tomllib.load(
            handle
        )

    assert manifest[
        "voice"
    ] == {
        "disposition": "deferred",
    }

    assert not (
        chooser_server
        .creator_draft_store
        .root
        / draft_id
    ).exists()



def test_creator_no_voice_resolution_autosaves_and_creates(
    chooser_server,
    tmp_path,
    monkeypatch,
):
    import tomllib

    redirect_browser_creation_storage(
        monkeypatch,
        tmp_path,
    )

    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    creator_state.accept_review()

    response = post_json(
        chooser_server,
        "/api/creator/voice/no-voice",
        {},
    )

    assert (
        response[
            "creator"
        ][
            "voice_setup"
        ][
            "resolution"
        ]
        == {
            "resolved": True,
            "has_voice": False,
            "disposition": "no_voice",
        }
    )

    resolution = (
        creator_state
        .voice_setup_resolution()
    )

    assert (
        resolution
        == (
            chooser
            .CreatorVoiceSetupResolution
            .no_voice()
        )
    )

    saved = (
        chooser_server
        .creator_draft_store
        .load(
            creator_state.draft_id()
        )
    )

    assert (
        saved.voice_setup_resolution
        == resolution
    )

    complete_creator_ready_greeting_for_creation(
        creator_state
    )

    payload = post_json(
        chooser_server,
        "/api/creator/create",
        {},
    )

    assert payload[
        "created"
    ] == {
        "id": "rowan-vale",
        "display_name": "Rowan Vale",
    }

    created = (
        chooser_server
        .chooser_state
        .created_companion()
    )

    assert created is not None
    assert created.canonical_voice is None
    assert created.voice_disposition == "no_voice"
    assert created.voice_provider is None
    assert created.voice_name is None

    manifest_path = (
        created.definition_dir
        / "companion.toml"
    )

    with manifest_path.open(
        "rb"
    ) as handle:
        manifest = tomllib.load(
            handle
        )

    assert manifest[
        "voice"
    ] == {
        "disposition": "no_voice",
    }

def test_browser_creator_voice_setup_flow_endpoint_autosaves(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    post_json(
        chooser_server,
        "/api/creator/review/accept",
        {},
    )

    opened = post_json(
        chooser_server,
        "/api/creator/voice-setup/flow",
        {
            "flow": "clone",
        },
    )

    assert (
        opened[
            "creator"
        ][
            "voice_setup"
        ][
            "workspace"
        ][
            "active_flow"
        ]
        == "clone"
    )

    saved = (
        chooser_server
        .creator_draft_store
        .load(
            creator_state.draft_id()
        )
    )

    assert (
        saved
        .voice_setup_workspace
        .active_flow
        .value
        == "clone"
    )

    returned = post_json(
        chooser_server,
        "/api/creator/voice-setup/flow",
        {
            "flow": None,
        },
    )

    assert (
        returned[
            "creator"
        ][
            "voice_setup"
        ][
            "workspace"
        ][
            "active_flow"
        ]
        is None
    )

    assert (
        creator_state
        .voice_setup_workspace()
        .active_flow
        is None
    )

def test_browser_creator_deferred_voice_endpoint_rejects_fields(
    chooser_server,
):
    creator_state, _state = (
        complete_browser_creator_to_review(
            chooser_server
        )
    )

    post_json(
        chooser_server,
        "/api/creator/review/accept",
        {},
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/voice/defer",
            {
                "unexpected": True,
            },
        )

    error = exc_info.value

    try:
        assert error.code == 400
    finally:
        error.close()

    assert (
        creator_state
        .review()
        .voice_selection
        is None
    )


def test_chooser_main_page_exposes_system_setup(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/",
        ),
        timeout=2,
    ) as response:
        html = (
            response
            .read()
            .decode("utf-8")
        )

    assert "System Setup" in html
    assert 'href="/settings"' in html


def test_chooser_system_setup_exposes_preflight_only_controls(
    chooser_server,
):
    with urlopen(
        server_url(
            chooser_server,
            "/settings",
        ),
        timeout=2,
    ) as response:
        html = (
            response
            .read()
            .decode("utf-8")
        )

    assert "System Setup" in html
    assert "Model server" in html
    assert "Creator model" in html
    assert "Chat model" in html
    assert "Speech provider" in html

    assert "Memory review" not in html
    assert "Proposed memory" not in html


def test_chooser_preflight_settings_api_exposes_only_infrastructure(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/settings",
        )

        assert payload["settings"] == {
            "model_provider": None,
            "creator_model": None,
            "creator_compute_resource_id": None,
            "chat_model": None,
            "speech_provider": None,
        }

        saved = post_json(
            server,
            "/api/settings",
            {
                "model_provider": {
                    "provider_id": (
                        "lmstudio"
                    ),
                    "endpoint_url": (
                        "http://models.test:4321"
                    ),
                },
            },
        )

        assert (
            saved["settings"]
            ["model_provider"]
            ["endpoint_url"]
            == "http://models.test:4321"
        )

        request = Request(
            server_url(
                server,
                "/api/settings",
            ),
            data=json.dumps(
                {
                    "microphone_mode": (
                        "push_to_talk"
                    ),
                }
            ).encode("utf-8"),
            headers={
                "Content-Type": (
                    "application/json"
                ),
            },
            method="POST",
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            urlopen(
                request,
                timeout=2,
            )

        error = exc_info.value

        try:
            assert error.code == 409

            body = json.loads(
                error.read()
            )

            assert (
                "Runtime-only"
                in body["error"]
            )
        finally:
            error.close()

        assert (
            store
            .state()
            .microphone_mode
            == "manual"
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_chooser_model_discovery_rebuilds_from_saved_server(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )
    from app.model_catalog import (
        AvailableModel,
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    seen = []

    class FakeCatalog:
        def __init__(
            self,
            endpoint_url,
        ):
            self.endpoint_url = (
                endpoint_url
            )

        def list_models(
            self,
        ):
            return (
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        self.endpoint_url
                    ),
                    model_key="model-a",
                    display_name="Model A",
                    loaded=False,
                    loaded_instance_count=0,
                ),
            )

    def catalog_factory():
        selection = (
            store
            .state()
            .model_provider
        )

        endpoint_url = (
            selection.endpoint_url
            if selection is not None
            else "http://default.test:1234"
        )

        seen.append(
            endpoint_url
        )

        return FakeCatalog(
            endpoint_url
        )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            model_catalog_factory=(
                catalog_factory
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        first = read_json(
            server,
            "/api/models",
        )

        assert (
            first["models"][0]
            ["endpoint_url"]
            == "http://default.test:1234"
        )

        post_json(
            server,
            "/api/settings",
            {
                "model_provider": {
                    "provider_id": (
                        "lmstudio"
                    ),
                    "endpoint_url": (
                        "http://saved.test:5678"
                    ),
                },
            },
        )

        second = read_json(
            server,
            "/api/models",
        )

        assert (
            second["models"][0]
            ["endpoint_url"]
            == "http://saved.test:5678"
        )

        assert seen == [
            "http://default.test:1234",
            "http://saved.test:5678",
        ]

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_chooser_exposes_speech_provider_discovery_without_memory_routes(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )
    from app.speech_provider_catalog import (
        AvailableSpeechProvider,
    )
    from app.speech_provider_selection import (
        SpeechProviderSelection,
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    class FakeSpeechCatalog:
        def list_providers(
            self,
        ):
            return (
                AvailableSpeechProvider(
                    provider_id="alltalk",
                    display_name="AllTalk",
                    description=(
                        "Local speech server."
                    ),
                    endpoint_required=True,
                    default_selection=(
                        SpeechProviderSelection(
                            provider_id=(
                                "alltalk"
                            ),
                            endpoint_url=(
                                "http://speech.test/"
                                "api/tts-generate"
                            ),
                            config={
                                "host_output_dir": (
                                    "/srv/alltalk/"
                                    "outputs"
                                ),
                            },
                        )
                    ),
                ),
            )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            speech_provider_catalog=(
                FakeSpeechCatalog()
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        providers = read_json(
            server,
            "/api/speech/providers",
        )

        assert (
            providers["providers"][0]
            ["provider_id"]
            == "alltalk"
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            urlopen(
                server_url(
                    server,
                    "/api/memory/pending",
                ),
                timeout=2,
            )

        error = exc_info.value

        try:
            assert error.code == 404
        finally:
            error.close()

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_system_setup_exposes_deployment_and_hardware_controls(
    tmp_path,
):
    server = (
        chooser
        .create_companion_chooser_server(
            [],
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        with urlopen(
            server_url(
                server,
                "/settings",
            ),
            timeout=2,
        ) as response:
            html = (
                response
                .read()
                .decode("utf-8")
            )

        assert 'id="model-deployment"' in html
        assert 'id="speech-deployment"' in html
        assert "This machine" in html
        assert "Another machine" in html
        assert "Local hardware" in html
        assert 'id="refresh-hardware"' in html

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


def test_chooser_preflight_hardware_api_uses_injected_local_snapshot(
    tmp_path,
):
    from app.compute_resources import (
        ComputeResourceSnapshot,
        DetectedAccelerator,
        SystemMemorySnapshot,
    )
    from app.resource_fitment import (
        LocalHardwareSnapshot,
    )

    calls = []

    def hardware_snapshot():
        calls.append(
            True
        )

        return LocalHardwareSnapshot(
            system_memory=(
                SystemMemorySnapshot(
                    total_ram_bytes=(
                        32
                        * 1024
                        * 1024
                        * 1024
                    ),
                    available_ram_bytes=(
                        24
                        * 1024
                        * 1024
                        * 1024
                    ),
                )
            ),
            detected_accelerators=(
                DetectedAccelerator(
                    backend="nvidia",
                    pci_address=(
                        "0000:01:00.0"
                    ),
                    display_name=(
                        "NVIDIA GPU 0x28b8"
                    ),
                    vendor_id="0x10de",
                    device_id="0x28b8",
                    driver="nvidia",
                ),
            ),
            accelerators=(
                ComputeResourceSnapshot(
                    resource_id=(
                        "nvidia:GPU-test"
                    ),
                    display_name=(
                        "Example GPU"
                    ),
                    total_vram_bytes=(
                        8
                        * 1024
                        * 1024
                        * 1024
                    ),
                    used_vram_bytes=(
                        3
                        * 1024
                        * 1024
                        * 1024
                    ),
                    free_vram_bytes=(
                        5
                        * 1024
                        * 1024
                        * 1024
                    ),
                ),
            ),
        )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            hardware_snapshot_factory=(
                hardware_snapshot
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/system/hardware",
        )

        assert calls == [
            True
        ]

        assert payload == {
            "hardware": {
                "system_memory": {
                    "total_ram_bytes": (
                        32
                        * 1024
                        * 1024
                        * 1024
                    ),
                    "available_ram_bytes": (
                        24
                        * 1024
                        * 1024
                        * 1024
                    ),
                },
                "detected_accelerators": [
                    {
                        "backend": "nvidia",
                        "pci_address": (
                            "0000:01:00.0"
                        ),
                        "display_name": (
                            "NVIDIA GPU 0x28b8"
                        ),
                        "vendor_id": "0x10de",
                        "device_id": "0x28b8",
                        "driver": "nvidia",
                    },
                ],
                "accelerators": [
                    {
                        "backend": "nvidia",
                        "resource_id": (
                            "nvidia:GPU-test"
                        ),
                        "display_name": (
                            "Example GPU"
                        ),
                        "total_vram_bytes": (
                            8
                            * 1024
                            * 1024
                            * 1024
                        ),
                        "used_vram_bytes": (
                            3
                            * 1024
                            * 1024
                            * 1024
                        ),
                        "free_vram_bytes": (
                            5
                            * 1024
                            * 1024
                            * 1024
                        ),
                    },
                ],
            },
        }

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


def test_chooser_preflight_hardware_api_fails_closed_without_factory(
    tmp_path,
):
    server = (
        chooser
        .create_companion_chooser_server(
            [],
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        with pytest.raises(
            HTTPError,
        ) as exc_info:
            urlopen(
                server_url(
                    server,
                    "/api/system/hardware",
                ),
                timeout=2,
            )

        error = exc_info.value

        try:
            assert error.code == 503

            body = json.loads(
                error.read()
                .decode("utf-8")
            )

            assert (
                "telemetry"
                in body["error"].lower()
            )

        finally:
            error.close()

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


def test_system_setup_recommendations_use_declared_topology_and_hardware(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )
    from app.builtin_speech_provider_catalog import (
        BuiltinSpeechProviderCatalog,
    )
    from app.compute_resources import (
        ComputeResourceSnapshot,
        SystemMemorySnapshot,
    )
    from app.resource_fitment import (
        LocalHardwareSnapshot,
    )
    from app.speech_workload_state import (
        NOT_RESIDENT,
        SpeechWorkloadState,
    )

    gib = (
        1024
        * 1024
        * 1024
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    store.update(
        model_provider={
            "provider_id": "lmstudio",
            "deployment": "local",
            "endpoint_url": (
                "http://127.0.0.1:1234"
            ),
        },
        speech_provider={
            "provider_id": "qwen",
            "deployment": "local",
            "endpoint_url": (
                "http://127.0.0.1:9000/"
                "api/synthesize"
            ),
        },
    )

    def hardware_snapshot():
        return LocalHardwareSnapshot(
            system_memory=(
                SystemMemorySnapshot(
                    total_ram_bytes=(
                        32 * gib
                    ),
                    available_ram_bytes=(
                        24 * gib
                    ),
                )
            ),
            accelerators=(
                ComputeResourceSnapshot(
                    resource_id=(
                        "nvidia:GPU-test"
                    ),
                    display_name=(
                        "Example GPU"
                    ),
                    total_vram_bytes=(
                        8 * gib
                    ),
                    used_vram_bytes=(
                        4 * gib
                    ),
                    free_vram_bytes=(
                        4 * gib
                    ),
                ),
            ),
        )

    resolver_calls = []

    class FakeSpeechStateResolver:
        def inspect(
            self,
            selection,
            descriptor,
        ):
            assert (
                selection.provider_id
                == "qwen"
            )

            return SpeechWorkloadState(
                workload_id=(
                    descriptor
                    .runtime_fitment
                    .workload_id
                ),
                residency=NOT_RESIDENT,
            )

    def speech_state_resolver(
        provider_id,
    ):
        resolver_calls.append(
            provider_id
        )

        return (
            FakeSpeechStateResolver()
        )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            speech_provider_catalog=(
                BuiltinSpeechProviderCatalog()
            ),
            speech_workload_state_resolver=(
                speech_state_resolver
            ),
            hardware_snapshot_factory=(
                hardware_snapshot
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/system/recommendations",
        )

        values = {
            item["component_id"]: item
            for item
            in payload[
                "recommendations"
            ]
        }

        model = values[
            "model_provider"
        ]

        assert (
            model[
                "status"
            ]
            == "fitment_available"
        )

        assert (
            model[
                "fitment_results"
            ]
            == []
        )

        assert (
            "no Creator or Chat"
            in model[
                "message"
            ]
        )

        speech = values[
            "speech_provider"
        ]

        assert (
            speech["status"]
            == "fitment_available"
        )

        assert (
            speech[
                "fitment_results"
            ][0][
                "classification"
            ]
            == (
                "capacity_fit_headroom_low"
            )
        )

        assert (
            speech[
                "fitment_results"
            ][0][
                "available_memory_bytes"
            ]
            == 4 * gib
        )

        assert any(
            "CPU"
            in note
            for note
            in speech["notes"]
        )

        runtime = values[
            "companion_runtime"
        ]

        assert (
            runtime["status"]
            == "fitment_available"
        )

        assert (
            runtime[
                "fitment_results"
            ][0][
                "classification"
            ]
            == (
                "capacity_fit_headroom_low"
            )
        )

        assert (
            runtime[
                "fitment_results"
            ][0][
                "workload_id"
            ]
            == (
                "phase:companion_runtime"
            )
        )

        assert resolver_calls == [
            "qwen",
        ]

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


def test_system_setup_contains_performance_suggestions_panel(
    tmp_path,
):
    server = (
        chooser
        .create_companion_chooser_server(
            [],
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        with urlopen(
            server_url(
                server,
                "/settings",
            ),
            timeout=2,
        ) as response:
            html = (
                response
                .read()
                .decode("utf-8")
            )

        assert (
            "Performance suggestions"
            in html
        )

        assert (
            'id="performance-recommendations"'
            in html
        )

        assert (
            'id="refresh-recommendations"'
            in html
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


def test_system_setup_recommendations_estimate_unloaded_local_model(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )
    from app.compute_resources import (
        ComputeResourceSnapshot,
    )
    from app.model_catalog import (
        AvailableModel,
    )
    from app.model_workload_estimator import (
        ModelWorkloadEstimate,
    )
    from app.resource_fitment import (
        LocalHardwareSnapshot,
    )

    gib = 1024 * 1024 * 1024

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    store.update(
        model_provider={
            "provider_id": "lmstudio",
            "deployment": "local",
            "endpoint_url": (
                "http://models.test:1234"
            ),
        },
        creator_model={
            "provider_id": "lmstudio",
            "endpoint_url": (
                "http://models.test:1234"
            ),
            "model_key": "model-a",
        },
    )

    catalog_calls = []
    resolver_calls = []
    estimate_calls = []

    class FakeCatalog:
        def list_models(
            self,
        ):
            return (
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:1234"
                    ),
                    model_key="model-a",
                    display_name="Model A",
                    loaded=False,
                    loaded_instance_count=0,
                ),
            )

    def catalog_factory():
        catalog_calls.append(
            True
        )

        return FakeCatalog()

    class FakeEstimator:
        def estimate(
            self,
            selection,
        ):
            estimate_calls.append(
                selection.model_key
            )

            return ModelWorkloadEstimate(
                provider_id="lmstudio",
                endpoint_url=(
                    "http://models.test:1234"
                ),
                model_key="model-a",
                provider_resource_id=(
                    "provider/model-a"
                ),
                estimated_accelerator_memory_bytes=(
                    2 * gib
                ),
                estimated_total_memory_bytes=(
                    3 * gib
                ),
                source="fake-provider",
            )

    def resolver(
        provider_id,
    ):
        resolver_calls.append(
            provider_id
        )

        return FakeEstimator()

    def hardware_snapshot():
        return LocalHardwareSnapshot(
            accelerators=(
                ComputeResourceSnapshot(
                    resource_id=(
                        "nvidia:GPU-test"
                    ),
                    display_name="Example GPU",
                    total_vram_bytes=(
                        8 * gib
                    ),
                    used_vram_bytes=(
                        3 * gib
                    ),
                    free_vram_bytes=(
                        5 * gib
                    ),
                ),
            ),
        )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            model_catalog_factory=(
                catalog_factory
            ),
            model_workload_estimator_resolver=(
                resolver
            ),
            hardware_snapshot_factory=(
                hardware_snapshot
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/system/recommendations",
        )

        model = next(
            item
            for item
            in payload[
                "recommendations"
            ]
            if (
                item[
                    "component_id"
                ]
                == "model_provider"
            )
        )

        assert (
            model["status"]
            == "fitment_available"
        )

        assert (
            model[
                "fitment_results"
            ][0][
                "classification"
            ]
            == "fits_now"
        )

        assert (
            model[
                "fitment_results"
            ][0][
                "required_memory_bytes"
            ]
            == 2 * gib
        )

        assert (
            model[
                "fitment_results"
            ][0][
                "safety_margin_bytes"
            ]
            == 0
        )

        assert catalog_calls == [
            True,
        ]

        assert resolver_calls == [
            "lmstudio",
        ]

        assert estimate_calls == [
            "model-a",
        ]

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


def test_remote_model_recommendations_do_not_invoke_local_estimator_dependencies(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )
    from app.resource_fitment import (
        LocalHardwareSnapshot,
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    store.update(
        model_provider={
            "provider_id": "lmstudio",
            "deployment": "remote",
            "endpoint_url": (
                "http://models.test:1234"
            ),
        },
        creator_model={
            "provider_id": "lmstudio",
            "endpoint_url": (
                "http://models.test:1234"
            ),
            "model_key": "model-a",
        },
    )

    def forbidden_catalog():
        raise AssertionError(
            "remote recommendation must not "
            "query local model discovery"
        )

    def forbidden_resolver(
        _provider_id,
    ):
        raise AssertionError(
            "remote recommendation must not "
            "resolve a local estimator"
        )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            model_catalog_factory=(
                forbidden_catalog
            ),
            model_workload_estimator_resolver=(
                forbidden_resolver
            ),
            hardware_snapshot_factory=(
                lambda: LocalHardwareSnapshot()
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/system/recommendations",
        )

        model = next(
            item
            for item
            in payload[
                "recommendations"
            ]
            if (
                item[
                    "component_id"
                ]
                == "model_provider"
            )
        )

        assert (
            model["status"]
            == "remote_not_evaluated"
        )

        assert (
            model[
                "fitment_results"
            ]
            == []
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


def test_model_recommendation_dependency_failure_degrades_to_profile_unavailable(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )
    from app.model_catalog import (
        ModelCatalogUnavailable,
    )
    from app.resource_fitment import (
        LocalHardwareSnapshot,
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    store.update(
        model_provider={
            "provider_id": "lmstudio",
            "deployment": "local",
            "endpoint_url": (
                "http://models.test:1234"
            ),
        },
        creator_model={
            "provider_id": "lmstudio",
            "endpoint_url": (
                "http://models.test:1234"
            ),
            "model_key": "model-a",
        },
    )

    class FailedCatalog:
        def list_models(
            self,
        ):
            raise ModelCatalogUnavailable(
                "provider discovery offline"
            )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            model_catalog_factory=(
                lambda: FailedCatalog()
            ),
            model_workload_estimator_resolver=(
                lambda _provider_id: (
                    object()
                )
            ),
            hardware_snapshot_factory=(
                lambda: LocalHardwareSnapshot()
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/system/recommendations",
        )

        model = next(
            item
            for item
            in payload[
                "recommendations"
            ]
            if (
                item[
                    "component_id"
                ]
                == "model_provider"
            )
        )

        assert (
            model["status"]
            == "local_profile_unavailable"
        )

        assert (
            "will not guess"
            in model["message"]
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


class FakeBrowserVoiceDesignCapability:
    variants_per_generation = 1

    def __init__(
        self,
        *,
        error=None,
        publish=True,
    ):
        self.error = error
        self.publish = publish
        self.calls = []
        self.candidates = ()
        self.keep_calls = []

    def generate_candidates(
        self,
        request,
    ):
        self.calls.append(
            request
        )

        if self.error is not None:
            raise self.error

        listing = (
            CreatorVoiceCandidateListing(
                candidate=(
                    CreatorVoiceCandidate(
                        provider_id="qwen",
                        candidate_id=(
                            "design-preview-provider-id"
                        ),
                        kind="designed",
                    )
                ),
                label="Designed voice preview",
            )
        )

        if self.publish:
            self.candidates = (
                listing,
            )

        return chooser.CreatorVoiceDesignResult(
            candidates=(
                listing,
            )
        )

    def list_candidates(
        self,
    ):
        return self.candidates

    def set_keep(
        self,
        candidate_id,
        keep,
    ):
        self.keep_calls.append(
            (candidate_id, keep)
        )
        self.candidates = tuple(
            dataclasses.replace(
                listing,
                keep=keep,
            )
            if listing.candidate.candidate_id
            == candidate_id
            else listing
            for listing
            in self.candidates
        )


def create_voice_design_route_server(
    tmp_path,
    *,
    generator=None,
    candidate_source=None,
):
    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=store,
            creator_voice_design_generator=(
                generator
            ),
            creator_voice_candidate_source=(
                candidate_source
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.creator_draft_store = store
    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    return (
        server,
        thread,
        store,
    )


def test_browser_creator_voice_design_generates_opaque_temporary_candidate(
    tmp_path,
):
    capability = (
        FakeBrowserVoiceDesignCapability()
    )

    server, thread, store = (
        create_voice_design_route_server(
            tmp_path,
            generator=capability,
            candidate_source=capability,
        )
    )

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        post_json(
            server,
            "/api/creator/voice-setup/flow",
            {
                "flow": "design",
            },
        )

        draft_id = (
            creator_state.draft_id()
        )

        assert draft_id is not None

        before = store.load(
            draft_id
        )

        response = post_json(
            server,
            "/api/creator/voice-design",
            {
                "description": (
                    "  Warm, natural adult voice "
                    "with calm delivery.  "
                ),
            },
        )

        # The POST starts an async batch and returns its initial state.
        assert response["generation"]["status"] == "generating"

        assert (
            wait_for_voice_design_generation(
                server
            )
            is None
        )

        assert len(
            capability.calls
        ) == 1

        request = (
            capability.calls[0]
        )

        assert (
            request.description
            == (
                "Warm, natural adult voice "
                "with calm delivery."
            )
        )

        assert request.preview_text == (
            chooser
            .DEFAULT_CREATOR_VOICE_DESIGN_TEXT
        )

        assert request.language == "English"

        listing_payload = read_json(
            server,
            "/api/creator/voice-candidates",
        )

        assert len(
            listing_payload["candidates"]
        ) == 1

        candidate = (
            listing_payload["candidates"][0]
        )

        assert candidate["label"] == (
            "Designed voice preview"
        )
        assert candidate["kind"] == "designed"

        browser_id = candidate["id"]

        assert browser_id.startswith(
            "candidate-"
        )

        encoded = json.dumps(
            listing_payload
        )

        assert "qwen" not in encoded

        assert (
            "design-preview-provider-id"
            not in encoded
        )

        assert (
            creator_state
            .voice_setup_resolution()
            == (
                chooser
                .CreatorVoiceSetupResolution()
            )
        )

        assert (
            creator_state
            .review()
            .voice_selection
            is None
        )

        after = store.load(
            draft_id
        )

        assert (
            after.voice_setup_resolution
            == before.voice_setup_resolution
        )

        assert (
            after.updated_at
            == before.updated_at
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)



def test_browser_creator_accepts_generated_candidate_as_named_canonical_voice(
    tmp_path,
    monkeypatch,
):
    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    candidate_store = (
        CreatorVoiceCandidateStore(
            store
        )
    )

    server_holder = {}

    def active_draft_id():
        return (
            server_holder[
                "server"
            ]
            .chooser_state
            .creator_state()
            .draft_id()
        )

    candidate_access = (
        StoredCreatorVoiceCandidateAccess(
            candidate_store=(
                candidate_store
            ),
            draft_id_provider=(
                active_draft_id
            ),
        )
    )

    canonical_stager = (
        StoredCreatorVoiceCanonicalAssetStager(
            candidate_store=(
                candidate_store
            ),
            draft_store=store,
            draft_id_provider=(
                active_draft_id
            ),
        )
    )

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=store,
            creator_voice_auditioner=(
                candidate_access
            ),
            creator_voice_candidate_source=(
                candidate_access
            ),
            creator_voice_canonical_asset_stager=(
                canonical_stager
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server_holder[
        "server"
    ] = server

    server.creator_draft_store = store
    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        review = (
            creator_state.review()
        )

        assert review is not None

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        draft_id = (
            creator_state.draft_id()
        )

        assert draft_id is not None

        output = BytesIO()

        with wave.open(
            output,
            "wb",
        ) as wav:
            wav.setnchannels(
                1
            )
            wav.setsampwidth(
                2
            )
            wav.setframerate(
                24000
            )
            wav.writeframes(
                b"\\x00\\x00"
                * 240
            )

        stored_candidate = (
            candidate_store.save_wav(
                draft_id,
                provider_id="qwen",
                kind="designed",
                label="Designed voice",
                content=(
                    output.getvalue()
                ),
                reference_text=(
                    DEFAULT_CREATOR_VOICE_AUDITION_TEXT
                ),
                language="English",
            )
        )

        candidate = (
            stored_candidate
            .listing
            .candidate
        )

        catalog = read_json(
            server,
            "/api/creator/voice-candidates",
        )

        browser_id = (
            catalog[
                "candidates"
            ][0][
                "id"
            ]
        )

        assert (
            browser_id
            != candidate.candidate_id
        )

        response = post_json(
            server,
            (
                "/api/creator/"
                "voice-candidates/accept"
            ),
            {
                "candidate_id": (
                    browser_id
                ),
            },
        )

        resolution = (
            creator_state
            .voice_setup_resolution()
        )

        canonical = (
            resolution.canonical_voice
        )

        assert resolution.resolved is True
        assert resolution.has_voice is True

        assert canonical is not None

        assert (
            canonical.canonical_voice_id
            == review.display_name
        )

        assert (
            canonical.source_provider_id
            == "qwen"
        )

        assert (
            canonical.source_candidate_id
            == candidate.candidate_id
        )

        assert (
            canonical.source_kind.value
            == "designed"
        )

        assert (
            canonical.canonical_voice_id
            != canonical.source_candidate_id
        )

        assert (
            response[
                "creator"
            ][
                "voice_setup"
            ][
                "resolution"
            ][
                "resolved"
            ]
            is True
        )

        saved = store.load(
            draft_id
        )

        assert (
            saved
            .voice_setup_resolution
            .canonical_voice
            == canonical
        )

        canonical_asset = (
            CanonicalVoiceAssetStore
            .for_creator_draft(
                store,
                draft_id,
            )
            .load()
        )

        assert (
            canonical_asset.identity
            == canonical
        )

        assert (
            canonical_asset.reference_text
            == DEFAULT_CREATOR_VOICE_AUDITION_TEXT
        )

        assert (
            canonical_asset.language
            == "English"
        )

        assert (
            canonical_asset.audio_path
            .read_bytes()
            == output.getvalue()
        )

        definitions_dir, data_home = (
            redirect_browser_creation_storage(
                monkeypatch,
                tmp_path,
            )
        )

        delivery_attempt = (
            creator_state
            .begin_voice_delivery(
                "qwen"
            )
        )

        operation_id = (
            creator_state
            .voice_delivery_state()
            .operation_id
        )

        creator_state.complete_voice_delivery(
            delivery_attempt,
            "runtime-rowan-test",
            expected_operation_id=(
                operation_id
            ),
        )

        complete_creator_ready_greeting_for_creation(
            creator_state
        )

        original_publish = (
            canonical_stager.publish
        )

        def fail_publish(
            identity,
            companion_data_dir,
        ):
            assert identity == canonical

            assert companion_data_dir == (
                data_home
                / "companions"
                / "rowan-vale"
            )

            raise (
                chooser
                .CreatorVoiceCanonicalizationUnavailable(
                    "simulated canonical publication failure"
                )
            )

        monkeypatch.setattr(
            canonical_stager,
            "publish",
            fail_publish,
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/creator/create",
                {},
            )

        error = exc_info.value

        try:
            assert error.code == 500
        finally:
            error.close()

        assert (
            server
            .chooser_state
            .created_companion()
            is None
        )

        assert (
            creator_state
            .voice_setup_resolution()
            .canonical_voice
            == canonical
        )

        assert (
            store.root
            / draft_id
        ).is_dir()

        preserved_asset = (
            CanonicalVoiceAssetStore
            .for_creator_draft(
                store,
                draft_id,
            )
            .load()
        )

        assert (
            preserved_asset.identity
            == canonical
        )

        assert (
            preserved_asset.audio_path
            .read_bytes()
            == output.getvalue()
        )

        assert not (
            definitions_dir
            / "rowan-vale"
        ).exists()

        assert not (
            data_home
            / "companions"
            / "rowan-vale"
        ).exists()

        monkeypatch.setattr(
            canonical_stager,
            "publish",
            original_publish,
        )

        created_payload = post_json(
            server,
            "/api/creator/create",
            {},
        )

        assert created_payload[
            "created"
        ] == {
            "id": "rowan-vale",
            "display_name": "Rowan Vale",
        }

        created = (
            server
            .chooser_state
            .created_companion()
        )

        assert created is not None

        assert created.definition_dir == (
            definitions_dir
            / "rowan-vale"
        )

        assert created.data_dir == (
            data_home
            / "companions"
            / "rowan-vale"
        )

        assert (
            created.canonical_voice
            == canonical
        )

        assert (
            created.voice_provider
            == "qwen"
        )

        assert (
            created.voice_name
            == "runtime-rowan-test"
        )

        assert (
            created.voice_name
            != canonical.canonical_voice_id
        )

        finished_asset = (
            CanonicalVoiceAssetStore(
                created.data_dir
            )
            .load()
        )

        assert (
            finished_asset.identity
            == canonical
        )

        assert (
            finished_asset.reference_text
            == DEFAULT_CREATOR_VOICE_AUDITION_TEXT
        )

        assert (
            finished_asset.language
            == "English"
        )

        assert (
            finished_asset.audio_path
            .read_bytes()
            == output.getvalue()
        )

        assert not (
            store.root
            / draft_id
        ).exists()

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )

def test_browser_creator_candidate_accept_starts_async_delivery_and_reaches_ready(
    tmp_path,
):
    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    candidate_store = (
        CreatorVoiceCandidateStore(
            store
        )
    )

    server_holder = {}

    def active_draft_id():
        return (
            server_holder[
                "server"
            ]
            .chooser_state
            .creator_state()
            .draft_id()
        )

    candidate_access = (
        StoredCreatorVoiceCandidateAccess(
            candidate_store=(
                candidate_store
            ),
            draft_id_provider=(
                active_draft_id
            ),
        )
    )

    canonical_stager = (
        StoredCreatorVoiceCanonicalAssetStager(
            candidate_store=(
                candidate_store
            ),
            draft_store=store,
            draft_id_provider=(
                active_draft_id
            ),
        )
    )

    provision_started = Event()
    provision_gate = Event()
    provision_calls = []

    class FakeDeliveryProvisioner:
        provider_id = "qwen"

        def provision(
            self,
            request,
        ):
            provision_calls.append(
                request
            )

            provision_started.set()

            if not provision_gate.wait(
                timeout=2
            ):
                raise RuntimeError(
                    "test provisioning gate "
                    "timed out"
                )

            return (
                CreatorVoiceDeliveryProvisioningResult(
                    provider_id="qwen",
                    voice_id=(
                        "rowan-runtime-browser-001"
                    ),
                )
            )

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=store,
            creator_voice_auditioner=(
                candidate_access
            ),
            creator_voice_candidate_source=(
                candidate_access
            ),
            creator_voice_canonical_asset_stager=(
                canonical_stager
            ),
            creator_voice_canonical_asset_source=(
                canonical_stager
            ),
            creator_voice_delivery_provisioner=(
                FakeDeliveryProvisioner()
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server_holder[
        "server"
    ] = server

    server.creator_draft_store = store
    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        review = creator_state.review()

        assert review is not None

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        draft_id = (
            creator_state.draft_id()
        )

        assert draft_id is not None

        output = BytesIO()

        with wave.open(
            output,
            "wb",
        ) as wav:
            wav.setnchannels(
                1
            )
            wav.setsampwidth(
                2
            )
            wav.setframerate(
                24000
            )
            wav.writeframes(
                b"\x00\x00"
                * 240
            )

        stored_candidate = (
            candidate_store.save_wav(
                draft_id,
                provider_id="qwen",
                kind="designed",
                label="Designed voice",
                content=(
                    output.getvalue()
                ),
                reference_text=(
                    DEFAULT_CREATOR_VOICE_AUDITION_TEXT
                ),
                language="English",
            )
        )

        provider_candidate = (
            stored_candidate
            .listing
            .candidate
        )

        catalog = read_json(
            server,
            "/api/creator/voice-candidates",
        )

        browser_id = (
            catalog[
                "candidates"
            ][0][
                "id"
            ]
        )

        response = post_json(
            server,
            (
                "/api/creator/"
                "voice-candidates/accept"
            ),
            {
                "candidate_id": (
                    browser_id
                ),
            },
        )

        assert provision_started.wait(
            timeout=1
        )

        delivery = (
            response[
                "creator"
            ][
                "voice_setup"
            ][
                "delivery"
            ]
        )

        assert delivery == {
            "status": "provisioning",
            "attempt_number": 1,
            "provider_id": "qwen",
            "voice_id": None,
            "error_message": None,
            "stage": None,
        }

        assert (
            "operation_id"
            not in json.dumps(
                response
            )
        )

        canonical = (
            creator_state
            .voice_setup_resolution()
            .canonical_voice
        )

        assert canonical is not None

        assert (
            canonical.canonical_voice_id
            == review.display_name
        )

        assert (
            canonical.source_candidate_id
            == provider_candidate.candidate_id
        )

        assert len(
            provision_calls
        ) == 1

        request = provision_calls[0]

        assert (
            request
            .canonical_asset
            .identity
            == canonical
        )

        assert request.operation_id

        assert (
            request
            .canonical_asset
            .audio_path
            .read_bytes()
            == output.getvalue()
        )

        assert (
            request
            .canonical_asset
            .reference_text
            == DEFAULT_CREATOR_VOICE_AUDITION_TEXT
        )

        assert (
            request
            .canonical_asset
            .language
            == "English"
        )

        provision_gate.set()

        for _ in range(200):
            current = (
                creator_state
                .voice_delivery_state()
            )

            if current.ready:
                break

            Event().wait(
                0.01
            )
        else:
            raise AssertionError(
                "browser-triggered voice delivery "
                "did not become ready"
            )

        assert (
            current.provider_id
            == "qwen"
        )

        assert (
            current.voice_id
            == "rowan-runtime-browser-001"
        )

        assert (
            current.operation_id
            == request.operation_id
        )

        saved = store.load(
            draft_id
        )

        assert (
            saved
            .voice_setup_resolution
            .canonical_voice
            == canonical
        )

        assert (
            saved.voice_delivery_state
            == current
        )

    finally:
        provision_gate.set()
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


def test_browser_creator_candidate_accept_autosave_failure_rolls_back_canon(
    tmp_path,
    monkeypatch,
):
    store = chooser.CreatorDraftStore(
        tmp_path
        / "creator-drafts"
    )

    candidate_store = (
        CreatorVoiceCandidateStore(
            store
        )
    )

    server_holder = {}

    def active_draft_id():
        return (
            server_holder[
                "server"
            ]
            .chooser_state
            .creator_state()
            .draft_id()
        )

    candidate_access = (
        StoredCreatorVoiceCandidateAccess(
            candidate_store=(
                candidate_store
            ),
            draft_id_provider=(
                active_draft_id
            ),
        )
    )

    canonical_stager = (
        StoredCreatorVoiceCanonicalAssetStager(
            candidate_store=(
                candidate_store
            ),
            draft_store=store,
            draft_id_provider=(
                active_draft_id
            ),
        )
    )

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=store,
            creator_voice_auditioner=(
                candidate_access
            ),
            creator_voice_candidate_source=(
                candidate_access
            ),
            creator_voice_canonical_asset_stager=(
                canonical_stager
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server_holder[
        "server"
    ] = server

    server.creator_draft_store = store
    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        draft_id = (
            creator_state.draft_id()
        )

        assert draft_id is not None

        output = BytesIO()

        with wave.open(
            output,
            "wb",
        ) as wav:
            wav.setnchannels(
                1
            )
            wav.setsampwidth(
                2
            )
            wav.setframerate(
                24000
            )
            wav.writeframes(
                b"\x00\x00"
                * 240
            )

        stored_candidate = (
            candidate_store.save_wav(
                draft_id,
                provider_id="qwen",
                kind="designed",
                label="Designed voice",
                content=(
                    output.getvalue()
                ),
                reference_text=(
                    DEFAULT_CREATOR_VOICE_AUDITION_TEXT
                ),
                language="English",
            )
        )

        candidate = (
            stored_candidate
            .listing
            .candidate
        )

        catalog = read_json(
            server,
            "/api/creator/voice-candidates",
        )

        assert len(
            catalog[
                "candidates"
            ]
        ) == 1

        browser_id = (
            catalog[
                "candidates"
            ][0][
                "id"
            ]
        )

        before = store.load(
            draft_id
        )

        assert (
            before
            .voice_setup_resolution
            .resolved
            is False
        )

        original_save_existing = (
            store.save_existing
        )

        def fail_save(
            _draft,
        ):
            raise OSError(
                "simulated canonical acceptance "
                "autosave failure"
            )

        monkeypatch.setattr(
            store,
            "save_existing",
            fail_save,
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                (
                    "/api/creator/"
                    "voice-candidates/accept"
                ),
                {
                    "candidate_id": (
                        browser_id
                    ),
                },
            )

        error = exc_info.value

        try:
            assert error.code == 500
        finally:
            error.close()

        assert (
            creator_state
            .voice_setup_resolution()
            .resolved
            is False
        )

        after_failure = store.load(
            draft_id
        )

        assert (
            after_failure
            .voice_setup_resolution
            == before
            .voice_setup_resolution
        )

        assert (
            after_failure.updated_at
            == before.updated_at
        )

        staged_store = (
            CanonicalVoiceAssetStore
            .for_creator_draft(
                store,
                draft_id,
            )
        )

        assert not (
            staged_store
            .root
            .exists()
        )

        preserved_candidate = (
            candidate_store.load(
                draft_id,
                candidate.candidate_id,
            )
        )

        assert (
            preserved_candidate
            .listing
            .candidate
            == candidate
        )

        assert (
            preserved_candidate
            .audio_path
            .read_bytes()
            == output.getvalue()
        )

        serialized = (
            creator_state
            .serialized_state()
        )

        assert (
            serialized[
                "draft"
            ][
                "saved"
            ]
            is False
        )

        assert (
            serialized[
                "draft"
            ][
                "error_message"
            ]
            == (
                "simulated canonical acceptance "
                "autosave failure"
            )
        )

        monkeypatch.setattr(
            store,
            "save_existing",
            original_save_existing,
        )

        response = post_json(
            server,
            (
                "/api/creator/"
                "voice-candidates/accept"
            ),
            {
                "candidate_id": (
                    browser_id
                ),
            },
        )

        resolution = (
            creator_state
            .voice_setup_resolution()
        )

        assert resolution.resolved is True
        assert resolution.has_voice is True

        canonical = (
            resolution.canonical_voice
        )

        assert canonical is not None

        assert (
            canonical.source_candidate_id
            == candidate.candidate_id
        )

        assert (
            response[
                "creator"
            ][
                "voice_setup"
            ][
                "resolution"
            ][
                "resolved"
            ]
            is True
        )

        staged = (
            CanonicalVoiceAssetStore
            .for_creator_draft(
                store,
                draft_id,
            )
            .load()
        )

        assert (
            staged.identity
            == canonical
        )

        assert (
            staged.audio_path
            .read_bytes()
            == output.getvalue()
        )

        saved_after_retry = store.load(
            draft_id
        )

        assert (
            saved_after_retry
            .voice_setup_resolution
            .canonical_voice
            == canonical
        )

        serialized_after_retry = (
            creator_state
            .serialized_state()
        )

        assert (
            serialized_after_retry[
                "draft"
            ][
                "saved"
            ]
            is True
        )

        assert (
            serialized_after_retry[
                "draft"
            ][
                "error_message"
            ]
            is None
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


def test_browser_creator_candidate_accept_rejects_unknown_opaque_id(
    tmp_path,
):
    candidate = (
        CreatorVoiceCandidate(
            provider_id="qwen",
            candidate_id="provider-candidate",
            kind="designed",
        )
    )

    class FakeCandidateSource:
        def list_candidates(
            self,
        ):
            return (
                CreatorVoiceCandidateListing(
                    candidate=candidate,
                    label="Designed voice",
                ),
            )

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=(
                chooser.CreatorDraftStore(
                    tmp_path
                    / "creator-drafts"
                )
            ),
            creator_voice_candidate_source=(
                FakeCandidateSource()
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                (
                    "/api/creator/"
                    "voice-candidates/accept"
                ),
                {
                    "candidate_id": (
                        "candidate-does-not-exist"
                    ),
                },
            )

        error = exc_info.value

        try:
            assert error.code == 404
        finally:
            error.close()

        assert (
            creator_state
            .voice_setup_resolution()
            .resolved
            is False
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


def test_browser_creator_candidate_accept_rejects_provider_candidate_id(
    tmp_path,
):
    candidate = (
        CreatorVoiceCandidate(
            provider_id="qwen",
            candidate_id="provider-private-id",
            kind="designed",
        )
    )

    class FakeCandidateSource:
        def list_candidates(
            self,
        ):
            return (
                CreatorVoiceCandidateListing(
                    candidate=candidate,
                    label="Designed voice",
                ),
            )

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=(
                chooser.CreatorDraftStore(
                    tmp_path
                    / "creator-drafts"
                )
            ),
            creator_voice_candidate_source=(
                FakeCandidateSource()
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                (
                    "/api/creator/"
                    "voice-candidates/accept"
                ),
                {
                    "candidate_id": (
                        candidate.candidate_id
                    ),
                },
            )

        error = exc_info.value

        try:
            assert error.code == 404
        finally:
            error.close()

        assert (
            creator_state
            .voice_setup_resolution()
            .resolved
            is False
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


def test_browser_creator_candidate_accept_rejects_already_resolved_setup(
    tmp_path,
):
    candidate = (
        CreatorVoiceCandidate(
            provider_id="qwen",
            candidate_id="provider-candidate",
            kind="designed",
        )
    )

    class FakeCandidateSource:
        def list_candidates(
            self,
        ):
            return (
                CreatorVoiceCandidateListing(
                    candidate=candidate,
                    label="Designed voice",
                ),
            )

    server = (
        chooser.create_companion_chooser_server(
            [],
            synthesis_backend=(
                FakeCreatorSynthesisBackend()
            ),
            model_info=(
                chooser.BootstrapModelInfo(
                    host="127.0.0.1:1234",
                    endpoint=(
                        "/v1/chat/completions"
                    ),
                    requested_model=(
                        "test-model"
                    ),
                )
            ),
            draft_store=(
                chooser.CreatorDraftStore(
                    tmp_path
                    / "creator-drafts"
                )
            ),
            creator_voice_candidate_source=(
                FakeCandidateSource()
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    server.chooser_state.refresh_model_readiness()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        catalog = read_json(
            server,
            "/api/creator/voice-candidates",
        )

        browser_id = (
            catalog[
                "candidates"
            ][0][
                "id"
            ]
        )

        post_json(
            server,
            "/api/creator/voice/defer",
            {},
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                (
                    "/api/creator/"
                    "voice-candidates/accept"
                ),
                {
                    "candidate_id": (
                        browser_id
                    ),
                },
            )

        error = exc_info.value

        try:
            assert error.code == 409
        finally:
            error.close()

        assert (
            creator_state
            .voice_setup_resolution()
            .disposition
            .value
            == "deferred"
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )

def test_browser_creator_voice_design_requires_design_flow(
    tmp_path,
):
    capability = (
        FakeBrowserVoiceDesignCapability()
    )

    server, thread, _store = (
        create_voice_design_route_server(
            tmp_path,
            generator=capability,
            candidate_source=capability,
        )
    )

    try:
        complete_browser_creator_to_review(
            server
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/creator/voice-design",
                {
                    "description": (
                        "Warm conversational voice."
                    ),
                },
            )

        error = exc_info.value

        try:
            assert error.code == 409
        finally:
            error.close()

        post_json(
            server,
            "/api/creator/voice-setup/flow",
            {
                "flow": "clone",
            },
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/creator/voice-design",
                {
                    "description": (
                        "Warm conversational voice."
                    ),
                },
            )

        error = exc_info.value

        try:
            assert error.code == 409
        finally:
            error.close()

        assert capability.calls == []

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_browser_creator_voice_design_rejects_resolved_setup(
    tmp_path,
):
    capability = (
        FakeBrowserVoiceDesignCapability()
    )

    server, thread, _store = (
        create_voice_design_route_server(
            tmp_path,
            generator=capability,
            candidate_source=capability,
        )
    )

    try:
        creator_state, _state = (
            complete_browser_creator_to_review(
                server
            )
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        post_json(
            server,
            "/api/creator/voice-setup/flow",
            {
                "flow": "design",
            },
        )

        creator_state.resolve_voice_setup(
            chooser
            .CreatorVoiceSetupResolution
            .deferred()
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/creator/voice-design",
                {
                    "description": (
                        "Warm conversational voice."
                    ),
                },
            )

        error = exc_info.value

        try:
            assert error.code == 409
        finally:
            error.close()

        assert capability.calls == []

        assert (
            creator_state
            .voice_setup_resolution()
            == (
                chooser
                .CreatorVoiceSetupResolution
                .deferred()
            )
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_browser_creator_voice_design_fails_closed_without_generator(
    tmp_path,
):
    source = (
        FakeBrowserVoiceDesignCapability()
    )

    server, thread, _store = (
        create_voice_design_route_server(
            tmp_path,
            generator=None,
            candidate_source=source,
        )
    )

    try:
        complete_browser_creator_to_review(
            server
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        post_json(
            server,
            "/api/creator/voice-setup/flow",
            {
                "flow": "design",
            },
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/creator/voice-design",
                {
                    "description": (
                        "Warm conversational voice."
                    ),
                },
            )

        error = exc_info.value

        try:
            assert error.code == 503
        finally:
            error.close()

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_browser_creator_voice_design_maps_generator_unavailable_to_503(
    tmp_path,
):
    capability = (
        FakeBrowserVoiceDesignCapability(
            error=(
                chooser
                .CreatorVoiceDesignUnavailable(
                    "Voice Design service offline"
                )
            )
        )
    )

    server, thread, _store = (
        create_voice_design_route_server(
            tmp_path,
            generator=capability,
            candidate_source=capability,
        )
    )

    try:
        complete_browser_creator_to_review(
            server
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        post_json(
            server,
            "/api/creator/voice-setup/flow",
            {
                "flow": "design",
            },
        )

        started = post_json(
            server,
            "/api/creator/voice-design",
            {
                "description": (
                    "Warm conversational voice."
                ),
            },
        )

        assert started["generation"]["status"] == "generating"

        generation = (
            wait_for_voice_design_generation(
                server
            )
        )

        assert generation is not None
        assert generation["status"] == "failed"
        assert "offline" in (generation["error"] or "")

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_browser_creator_voice_design_requires_published_candidate_inventory(
    tmp_path,
):
    capability = (
        FakeBrowserVoiceDesignCapability(
            publish=False
        )
    )

    server, thread, _store = (
        create_voice_design_route_server(
            tmp_path,
            generator=capability,
            candidate_source=capability,
        )
    )

    try:
        complete_browser_creator_to_review(
            server
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        post_json(
            server,
            "/api/creator/voice-setup/flow",
            {
                "flow": "design",
            },
        )

        started = post_json(
            server,
            "/api/creator/voice-design",
            {
                "description": (
                    "Warm conversational voice."
                ),
            },
        )

        assert started["generation"]["status"] == "generating"

        generation = (
            wait_for_voice_design_generation(
                server
            )
        )

        assert generation is not None
        assert generation["status"] == "failed"
        assert (
            "not available for audition"
            in (generation["error"] or "")
        )

        assert len(
            capability.calls
        ) == 1

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_leaving_design_subflow_clears_generation_state(
    tmp_path,
):
    capability = (
        FakeBrowserVoiceDesignCapability()
    )

    server, thread, _store = (
        create_voice_design_route_server(
            tmp_path,
            generator=capability,
            candidate_source=capability,
        )
    )

    try:
        complete_browser_creator_to_review(
            server
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        post_json(
            server,
            "/api/creator/voice-setup/flow",
            {
                "flow": "design",
            },
        )

        creator_state = (
            server
            .chooser_state
            .creator_state()
        )

        # Simulate an in-flight batch, then leave the subflow.
        creator_state.begin_voice_design_generation(4)

        payload = read_json(
            server,
            "/api/creator/state",
        )

        assert (
            payload["creator"]["voice_setup"]["generation"]
            ["status"]
            == "generating"
        )

        post_json(
            server,
            "/api/creator/voice-setup/flow",
            {
                "flow": None,
            },
        )

        payload = read_json(
            server,
            "/api/creator/state",
        )

        assert (
            payload["creator"]["voice_setup"]["generation"]
            is None
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_browser_creator_voice_candidate_keep_route(
    tmp_path,
):
    capability = (
        FakeBrowserVoiceDesignCapability()
    )

    server, thread, _store = (
        create_voice_design_route_server(
            tmp_path,
            generator=capability,
            candidate_source=capability,
        )
    )

    try:
        complete_browser_creator_to_review(
            server
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        post_json(
            server,
            "/api/creator/voice-setup/flow",
            {
                "flow": "design",
            },
        )

        post_json(
            server,
            "/api/creator/voice-design",
            {
                "description": (
                    "Warm conversational voice."
                ),
            },
        )

        assert (
            wait_for_voice_design_generation(
                server
            )
            is None
        )

        listing = read_json(
            server,
            "/api/creator/voice-candidates",
        )

        browser_id = (
            listing["candidates"][0]["id"]
        )

        response = post_json(
            server,
            "/api/creator/voice-candidates/keep",
            {
                "candidate_id": browser_id,
                "keep": True,
            },
        )

        assert len(capability.keep_calls) == 1
        assert capability.keep_calls[0][1] is True

        kept = {
            candidate["id"]: candidate["keep"]
            for candidate
            in response["candidates"]
        }

        assert kept[browser_id] is True

        unkept = post_json(
            server,
            "/api/creator/voice-candidates/keep",
            {
                "candidate_id": browser_id,
                "keep": False,
            },
        )

        unkept_map = {
            candidate["id"]: candidate["keep"]
            for candidate
            in unkept["candidates"]
        }

        assert unkept_map[browser_id] is False

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_browser_creator_voice_candidate_keep_rejects_bad_payloads(
    tmp_path,
):
    capability = (
        FakeBrowserVoiceDesignCapability()
    )

    server, thread, _store = (
        create_voice_design_route_server(
            tmp_path,
            generator=capability,
            candidate_source=capability,
        )
    )

    try:
        complete_browser_creator_to_review(
            server
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        post_json(
            server,
            "/api/creator/voice-setup/flow",
            {
                "flow": "design",
            },
        )

        for payload in (
            {},
            {"candidate_id": "candidate-x"},
            {"candidate_id": "", "keep": True},
            {"candidate_id": "candidate-x", "keep": "yes"},
            {"candidate_id": "candidate-x", "keep": True, "extra": 1},
        ):
            with pytest.raises(
                HTTPError,
            ) as exc_info:
                post_json(
                    server,
                    "/api/creator/voice-candidates/keep",
                    payload,
                )

            error = exc_info.value

            try:
                assert error.code == 400
            finally:
                error.close()

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/creator/voice-candidates/keep",
                {
                    "candidate_id": "candidate-missing",
                    "keep": True,
                },
            )

        error = exc_info.value

        try:
            assert error.code == 404
        finally:
            error.close()

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.parametrize(
    "payload",
    (
        {},
        {
            "description": "",
        },
        {
            "description": "   ",
        },
        {
            "description": 42,
        },
    ),
)
def test_browser_creator_voice_design_requires_description(
    tmp_path,
    payload,
):
    capability = (
        FakeBrowserVoiceDesignCapability()
    )

    server, thread, _store = (
        create_voice_design_route_server(
            tmp_path,
            generator=capability,
            candidate_source=capability,
        )
    )

    try:
        complete_browser_creator_to_review(
            server
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        post_json(
            server,
            "/api/creator/voice-setup/flow",
            {
                "flow": "design",
            },
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/creator/voice-design",
                payload,
            )

        error = exc_info.value

        try:
            assert error.code == 400
        finally:
            error.close()

        assert capability.calls == []

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_browser_creator_voice_design_rejects_description_over_maximum(
    tmp_path,
):
    capability = (
        FakeBrowserVoiceDesignCapability()
    )

    server, thread, _store = (
        create_voice_design_route_server(
            tmp_path,
            generator=capability,
            candidate_source=capability,
        )
    )

    try:
        complete_browser_creator_to_review(
            server
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        post_json(
            server,
            "/api/creator/voice-setup/flow",
            {
                "flow": "design",
            },
        )

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/creator/voice-design",
                {
                    "description": (
                        "x" * 501
                    ),
                },
            )

        error = exc_info.value

        try:
            assert error.code == 400

            payload = json.loads(
                error.read()
            )

            assert (
                payload["error"]
                == (
                    "description must not exceed "
                    "500 characters"
                )
            )

        finally:
            error.close()

        assert capability.calls == []

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.parametrize(
    "field_name",
    (
        "provider_id",
        "model",
        "endpoint_url",
        "preview_text",
        "language",
        "draft_id",
        "candidate_id",
        "generation",
    ),
)
def test_browser_creator_voice_design_rejects_infrastructure_fields(
    tmp_path,
    field_name,
):
    capability = (
        FakeBrowserVoiceDesignCapability()
    )

    server, thread, _store = (
        create_voice_design_route_server(
            tmp_path,
            generator=capability,
            candidate_source=capability,
        )
    )

    try:
        complete_browser_creator_to_review(
            server
        )

        post_json(
            server,
            "/api/creator/review/accept",
            {},
        )

        post_json(
            server,
            "/api/creator/voice-setup/flow",
            {
                "flow": "design",
            },
        )

        payload = {
            "description": (
                "Warm conversational voice."
            ),
            field_name: "browser-owned",
        }

        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/creator/voice-design",
                payload,
            )

        error = exc_info.value

        try:
            assert error.code == 400
        finally:
            error.close()

        assert capability.calls == []

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_chooser_rejects_invalid_voice_design_generator():
    class NotVoiceDesignGenerator:
        pass

    with pytest.raises(
        TypeError,
        match="creator_voice_design_generator",
    ):
        chooser.CompanionChooserState(
            [],
            creator_voice_design_generator=(
                NotVoiceDesignGenerator()
            ),
        )


def test_chooser_rejects_invalid_creator_voice_canonical_asset_source():
    class NotCanonicalAssetSource:
        pass

    with pytest.raises(
        TypeError,
        match=(
            "creator_voice_canonical_asset_source"
        ),
    ):
        chooser.CompanionChooserState(
            [],
            creator_voice_canonical_asset_source=(
                NotCanonicalAssetSource()
            ),
        )


def test_chooser_rejects_invalid_creator_voice_delivery_provisioner():
    class NotDeliveryProvisioner:
        pass

    with pytest.raises(
        TypeError,
        match=(
            "creator_voice_delivery_provisioner"
        ),
    ):
        chooser.CompanionChooserState(
            [],
            creator_voice_delivery_provisioner=(
                NotDeliveryProvisioner()
            ),
        )


def test_speech_status_reports_not_configured(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/speech/status",
        )

        assert (
            payload[
                "speech"
            ][
                "status"
            ]
            == "not_configured"
        )

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


def test_speech_status_checks_remote_qwen_provider(
    tmp_path,
):
    from app.application_settings import (
        ApplicationSettingsStore,
    )
    from app.qwen_speech_workload_state import (
        QwenSpeechProviderStatus,
    )

    store = ApplicationSettingsStore(
        tmp_path
        / "application-settings.json"
    )

    store.update(
        speech_provider={
            "provider_id": "qwen",
            "deployment": "remote",
            "endpoint_url": (
                "http://speech.example:9000/"
                "api/synthesize"
            ),
            "config": {
                "runtime": {
                    "model": "qwen-model",
                    "attention": "sdpa",
                },
            },
        }
    )

    resolver_calls = []

    class FakeResolver:
        def inspect_status(
            self,
            selection,
        ):
            assert (
                selection.deployment
                == "remote"
            )

            return QwenSpeechProviderStatus(
                status="ready",
                endpoint_url=(
                    selection.endpoint_url
                ),
                configured_model=(
                    "qwen-model"
                ),
                reported_model=(
                    "qwen-model"
                ),
                configured_attention=(
                    "sdpa"
                ),
                reported_attention=(
                    "sdpa"
                ),
                resource_id=(
                    "nvidia:GPU-remote"
                ),
                notes=(
                    "Remote Qwen is ready.",
                ),
            )

    def resolver_factory(
        provider_id,
    ):
        resolver_calls.append(
            provider_id
        )

        return FakeResolver()

    server = (
        chooser
        .create_companion_chooser_server(
            [],
            application_settings=store,
            speech_workload_state_resolver=(
                resolver_factory
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        payload = read_json(
            server,
            "/api/speech/status",
        )

        speech = payload[
            "speech"
        ]

        assert (
            speech["status"]
            == "ready"
        )

        assert (
            speech["endpoint_url"]
            == (
                "http://speech.example:9000/"
                "api/synthesize"
            )
        )

        assert (
            speech["resource_id"]
            == "nvidia:GPU-remote"
        )

        assert resolver_calls == [
            "qwen",
        ]

    finally:
        server.shutdown()
        server.server_close()
        thread.join(
            timeout=2
        )


def test_chooser_server_retains_ready_greeting_generator():
    class FakeReadyGreetingGenerator:
        def generate_ready_greeting(
            self,
            request,
        ):
            raise AssertionError(
                "wiring test must not generate a greeting"
            )

    generator = (
        FakeReadyGreetingGenerator()
    )

    server = (
        chooser.create_companion_chooser_server(
            [],
            creator_ready_greeting_generator=(
                generator
            ),
            host="127.0.0.1",
            port=0,
        )
    )

    try:
        assert (
            server
            .chooser_state
            ._creator_ready_greeting_generator
            is generator
        )
    finally:
        server.server_close()


def test_chooser_rejects_invalid_ready_greeting_generator():
    with pytest.raises(
        TypeError,
        match="ReadyGreetingGenerator",
    ):
        chooser.CompanionChooserState(
            [],
            creator_ready_greeting_generator=(
                object()
            ),
        )
