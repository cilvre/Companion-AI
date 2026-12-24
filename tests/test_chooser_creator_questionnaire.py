"""Chooser tests: creator start, questionnaire navigation, synthesis status, drafts.
Split from test_companion_chooser.py on 2026-11-07 (pure motion).
Shared fakes/helpers live in tests/chooser_support.py."""
import pytest
from tests.chooser_support import (
    creator_javascript,
    CREATOR_SCRIPTS,
    CanonicalVoiceIdentity, CreationSession, CreatorVoiceDeliveryStatus,
    DEFAULT_CREATOR_QUESTIONNAIRE, Event, FakeCreatorResourceLifecycle,
    FakeCreatorSynthesisBackend, HTTPError, Request, SectionSynthesisState,
    Thread, chooser, chooser_server, complete_browser_creator_to_review,
    complete_browser_creator_with_voice, confirm_basics,
    creator_answer_for, json,
    make_profile, post_json, read_json, redirect_browser_creation_storage,
    resolve_current_creator_section, server_url, urlopen,
    wait_for_synthesis_status
)

from app import chooser_state_creation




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
    for script in CREATOR_SCRIPTS:
        assert script in html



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
    ] == "overall_presence"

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
    ] == "overall_presence"

    assert first[
        "kind"
    ] == "multi_choice"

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
    javascript = creator_javascript(chooser_server)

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

    post_json(
        chooser_server,
        "/api/creator/answer",
        {
            "question_id": "overall_presence",
            "answer": ["quiet"],
        },
    )

    payload = post_json(
        chooser_server,
        "/api/creator/answer",
        {
            "question_id": "identity_concept",
            "answer": "A thoughtful person.   ",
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
    ] != "identity_concept"

    first = next(
        question
        for question
        in creator["questions"]
        if question["id"]
        == "identity_concept"
    )

    assert first[
        "answered"
    ] is True

    assert first[
        "answer"
    ] == "A thoughtful person."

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
            "question_id": "overall_presence",
            "answer": ["quiet"],
        },
    )

    with pytest.raises(
        HTTPError,
    ) as exc_info:
        post_json(
            chooser_server,
            "/api/creator/answer",
            {
                "question_id": "overall_presence",
                "answer": ["gentle"],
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
                "question_id": "overall_presence",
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
                "question_id": "overall_presence",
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
    javascript = creator_javascript(chooser_server)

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
            "identity_concept"
        ]
        == "A concrete creator answer."
    )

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
        "identity_concept"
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
        "identity_concept"
    )

    creator_state.answer_current(
        "identity_concept",
        "A warm, wry, deliberate person.",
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
            "identity_concept"
        ]
        == "A warm, wry, deliberate person."
    )

    assert payload[
        "confirmed_revision"
    ][
        "number"
    ] == 2



def test_creator_javascript_exposes_automatic_section_continue(
    chooser_server,
):
    javascript = creator_javascript(chooser_server)

    assert "/api/creator/continue" in javascript

    assert (
        "advanceAfterQuestion"
        in javascript
    )



def test_creator_stage_identity_drives_visual_theme(
    chooser_server,
):
    javascript = creator_javascript(chooser_server)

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

        payload = confirm_basics(
            server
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

        payload = confirm_basics(
            server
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

        confirm_basics(
            server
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

        confirm_basics(
            server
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
    javascript = creator_javascript(chooser_server)

    assert "/api/creator/retry" in javascript
    assert "/api/model/check" in javascript
    assert "scheduleSynthesisPoll" in javascript
    assert "progression_blocked" in javascript
    assert "Retry failed" in javascript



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

    payload = confirm_basics(
        chooser_server
    )

    draft_id = payload[
        "creator"
    ][
        "draft"
    ][
        "id"
    ]

    wait_for_synthesis_status(
        chooser_server
        .chooser_state
        .creator_state(),
        "identity",
        "ready",
    )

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
    javascript = creator_javascript(chooser_server)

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

    def resolve_section():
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

    # Confirm every questionnaire section in order so identity has
    # both its basics and naming revisions while launches stay
    # suppressed, leaving stale generations in the draft.
    while (
        session.current_stage.id
        in chooser.QUESTIONNAIRE_STAGE_IDS
    ):
        resolve_section()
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

    assert question.id == "overall_presence"

    post_json(
        chooser_server,
        "/api/creator/answer",
        {
            "question_id": question.id,
            "answer": ["quiet"],
        },
    )

    creator_state.session().go_to_question(
        "display_name"
    )

    post_json(
        chooser_server,
        "/api/creator/answer",
        {
            "question_id": "display_name",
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

    assert question.id == "overall_presence"

    answered = post_json(
        chooser_server,
        "/api/creator/answer",
        {
            "question_id": question.id,
            "answer": ["quiet"],
        },
    )

    expected_question_id = answered[
        "creator"
    ][
        "current_question_id"
    ]

    assert expected_question_id == "identity_concept"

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
            "overall_presence"
        ]
        == ("quiet",)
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
    javascript = creator_javascript(chooser_server)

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

    # Stop button and its autosave blurb live in the header row
    # (UX checklist #7), not at the page bottom.
    header_start = html.index('class="chooser-card-copy creator-header-row"')
    questions_start = html.index('id="creator-questions"')
    header = html[header_start:questions_start]
    assert 'id="creator-stop-button"' in header
    assert 'id="creator-stop-note"' in header



def test_creator_stop_for_now_requires_durable_save(
    chooser_server,
):
    javascript = creator_javascript(chooser_server)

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
        *,
        fast_speech=False,
    ):
        resolved.append(
            (
                provider_id,
                selection,
            )
        )

        return FakeProvider()

    monkeypatch.setattr(
        chooser_state_creation,
        "resolve_runtime_speech_provider",
        fake_resolve,
    )

    chooser_server.application_settings = (
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                speech_provider=(
                    configured_selection
                ),
                fast_speech=False,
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
        "overall_presence",
        ("quiet",),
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
        == "overall_presence"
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
        "overall_presence",
        ("quiet",),
    )

    session.answer_question(
        "identity_concept",
        (
            "A thoughtful independent person "
            "with a strong curiosity about the world."
        ),
    )

    session.go_to_question(
        "overall_presence"
    )

    creator_state.answer_current(
        "overall_presence",
        ("grounded",),
    )

    assert (
        session.current_question().id
        == "identity_concept"
    )



def test_creator_javascript_uses_single_question_navigation(
    chooser_server,
):
    javascript = creator_javascript(chooser_server)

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


def test_creator_question_details_collapse_examples_and_guidance(
    chooser_server,
):
    javascript = creator_javascript(chooser_server)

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

    assert "appendQuestionDetails" in javascript

    assert (
        "creator-question-details"
        in javascript
    )

    assert (
        "creator-question-details"
        in stylesheet
    )

    assert (
        "Guidance & examples"
        in javascript
    )

    assert (
        "creator-choice-grid-two-col"
        in javascript
    )

    assert (
        "creator-choice-grid-two-col"
        in stylesheet
    )

    assert (
        "grid-template-columns: repeat(2, minmax(0, 1fr))"
        in stylesheet
    )


def test_creator_first_page_walkthrough_is_intro_page(
    chooser_server,
):
    javascript = creator_javascript(chooser_server)

    with open(
        "web/creator.html",
        encoding="utf-8",
    ) as handle:
        html = handle.read()

    assert "creator-walkthrough" in html

    assert (
        "data-walkthrough-dismiss"
        in html
    )

    assert (
        "creator-walkthrough-begin"
        in html
    )

    assert (
        "initializeCreatorWalkthrough"
        in javascript
    )

    # The intro page is always shown and simply hides when
    # Begin is pressed; nothing is remembered between visits.
    assert (
        "walkthrough.seen"
        not in javascript
    )

    assert (
        "questionsCard.hidden = true"
        in javascript
    )


def test_creator_javascript_handles_skipped_blank_questions(
    chooser_server,
):
    javascript = creator_javascript(chooser_server)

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

    # The animate-transitions debug toggle is gone (checklist #9);
    # question transitions are always active.
    assert "creator-motion-toggle" not in html
    assert "CREATOR_MOTION_STORAGE_KEY" not in javascript
    assert "reducedMotionPreferred" not in javascript

    assert (
        "response.text()"
        in javascript
    )


def test_creator_frontend_keeps_revisited_sections_sequential(
    chooser_server,
):
    javascript = creator_javascript(chooser_server)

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
    javascript = creator_javascript(chooser_server)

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
    javascript = creator_javascript(chooser_server)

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



def test_creator_javascript_surfaces_resource_release_failure(
    chooser_server,
):
    javascript = creator_javascript(chooser_server)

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
