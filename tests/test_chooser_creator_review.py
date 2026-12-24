"""Chooser tests: section review editing, companion creation, completion, resources.
Split from test_companion_chooser.py on 2026-11-07 (pure motion).
Shared fakes/helpers live in tests/chooser_support.py."""
import pytest
from tests.chooser_support import (
    creator_script,
    creator_javascript,
    Event, FakeCreatorResourceLifecycle, FakeCreatorSynthesisBackend,
    HTTPError, Request, Thread, chooser, chooser_server,
    complete_browser_creator_to_review, complete_browser_creator_with_voice,
    complete_creator_ready_greeting_for_creation, json, make_profile,
    post_json, read_json, redirect_browser_creation_storage,
    resolve_current_creator_section, server_url, urlopen,
    wait_for_creator_review
)

from app import chooser_state_creation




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
    javascript = creator_javascript(chooser_server)

    assert "/api/creator/review" in javascript
    assert "renderFinalReview" in javascript
    assert "saveReviewChanges" in javascript
    assert "Save review changes" in javascript
    assert "reviewFieldOrder" in javascript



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



def test_creator_javascript_separates_review_and_voice_setup(
    chooser_server,
):
    # Originally sliced one concatenated creator.js by character offsets;
    # after the 2026-11-07 five-script split the separation is enforced by
    # file boundaries, so assert per file (stronger than the offset slice).
    review_script = creator_script(
        chooser_server,
        "/creator-review.js",
    )
    voice_script = creator_script(
        chooser_server,
        "/creator-voice.js",
    )

    assert "function renderFinalReview" in review_script
    assert "buildVoiceSetupHub" not in review_script
    assert "Continue to Voice Setup" in review_script
    assert "/api/creator/review/accept" in review_script

    assert "function renderVoiceSetup" in voice_script
    assert "buildVoiceSetupHub" in voice_script
    assert "buildVoiceSetupSubflow" in voice_script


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
        chooser_state_creation,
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
        chooser_state_creation,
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
        chooser_state_creation,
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
    javascript = creator_javascript(chooser_server)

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
        saved.voice_setup_resolution
        == (
            chooser
            .CreatorVoiceSetupResolution
            .deferred()
        )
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
        .voice_setup_resolution()
        .resolved
        is False
    )


def test_voice_delivery_render_offers_retry_for_not_started(
    chooser_server,
):
    # Punch #21: the "Voice accepted / delivery has not started" state
    # used to render no affordance at all, stranding the creator (finish
    # stays disabled and re-entry never re-checks). The retry button is
    # now shared by every startable state (not_started, failed,
    # interrupted) and only suppressed for provisioning and ready.
    javascript = creator_javascript(chooser_server)

    start = javascript.index(
        "function buildVoiceDeliveryStatus("
    )

    end = javascript.index(
        "function renderVoiceSetup(",
        start,
    )

    render = javascript[start:end]

    assert 'delivery.status !== "provisioning"' in render
    assert 'delivery.status !== "ready"' in render

    not_started = render.index(
        "Preparing it for "
    )

    retry_button = render.index(
        '"Retry voice setup"',
        not_started,
    )

    assert retry_button > not_started


def test_voice_delivery_copy_is_plain_language(
    chooser_server,
):
    # Punch #20: the not-started state leaked jargon ("canonical
    # voice", "runtime voice delivery") and gave no next action.
    javascript = creator_javascript(chooser_server)

    start = javascript.index(
        "function buildVoiceDeliveryStatus("
    )

    end = javascript.index(
        "function renderVoiceSetup(",
        start,
    )

    render = javascript[start:end]

    assert "canonical" not in render.lower()
    assert "Runtime voice delivery" not in render
    assert "Their voice is saved." in render
    assert "button below to start it." in render


def test_completion_screen_renders_completed_synthesis_panel(
    chooser_server,
):
    # Alex 2026-11-21: the completion screen emptied the persona
    # generation panel but left the styled section visible, so the
    # right column showed a single empty box. The completion render
    # must now paint the finished-state panel instead of clearing it.
    javascript = creator_javascript(chooser_server)

    start = javascript.index(
        "function renderCreatorCompletion("
    )

    end = javascript.index(
        "async function loadCreatorCompletion(",
        start,
    )

    render = javascript[start:end]

    assert "renderSynthesisCompleteStatus();" in render
    assert (
        "synthesisStatusRoot.replaceChildren();" not in render
    )

    complete_start = javascript.index(
        "function renderSynthesisCompleteStatus("
    )

    complete_end = javascript.index(
        "function renderSynthesisAlert(",
        complete_start,
    )

    complete = javascript[complete_start:complete_end]

    assert "Every persona section is ready." in complete
    assert "synthesisOutputOrder" in complete
    assert 'row.dataset.status' in complete


def test_completion_screen_offers_direct_chat_entry(
    chooser_server,
):
    # Alex 2026-11-21: after creation the only exit was "Back to
    # companions", forcing a chooser round-trip. The completion screen
    # must offer a direct "Start chatting" entry that selects the new
    # companion and waits for the runtime handoff, and the button must
    # stay hidden on every questionnaire stage.
    javascript = creator_javascript(chooser_server)

    start = javascript.index(
        "function renderCreatorCompletion("
    )

    end = javascript.index(
        "async function loadCreatorCompletion(",
        start,
    )

    render = javascript[start:end]

    assert "enterChatButton.hidden = false;" in render
    assert "Start chatting with" in render
    assert "startChatWithCreatedCompanion(" in render

    handler_start = javascript.index(
        "async function startChatWithCreatedCompanion("
    )
    handler_end = javascript.index(
        "function renderCreatorCompletion(",
        handler_start,
    )
    handler = javascript[handler_start:handler_end]

    assert '"/api/select"' in handler
    assert 'companion_id: companionId' in handler
    assert '"/api/state"' in handler
    assert 'window.location.replace("/")' in handler

    stop_update = javascript[
        javascript.index("function updateStopForNow("):
        javascript.index("function stopForNow(")
    ]
    assert "enterChatButton.hidden = true;" in stop_update

    with open(
        "web/creator.html",
        encoding="utf-8",
    ) as handle:
        html = handle.read()

    assert 'id="creator-enter-chat-button"' in html


def test_completion_screen_offers_greeting_play_retry(
    chooser_server,
):
    javascript = creator_javascript(
        chooser_server
    )

    # Live-test A5 finding: when server-side greeting synthesis fails
    # (e.g. TTS out of GPU memory right after candidate generation),
    # the chat message has no audio to replay either, and a one-shot
    # autoplay left no retry path at all. The completion screen must
    # keep a persistent Play greeting button.
    assert 'playButton.textContent = "Play greeting"' in javascript
    assert "playCreatorReadyGreetingAudio" in javascript

    # The old copy blamed the browser for a server-side failure.
    assert "did not play it automatically" not in javascript


def test_creation_seeds_ready_greeting_as_first_message(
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

    created = (
        chooser_server
        .chooser_state
        .created_companion()
    )

    assert created is not None

    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    exchanges = (
        RuntimeConversationStore(
            created.runtime_db_path
        )
        .load_exchanges()
    )

    assert len(exchanges) == 1

    exchange = exchanges[0]

    assert exchange.kind == "greeting"
    assert exchange.state == "complete"
    assert len(exchange.messages) == 1
    assert exchange.messages[0].role == "companion"
    assert exchange.messages[0].text == (
        expected_greeting
    )

    assert (
        chooser_server
        .chooser_state
        ._created_ready_greeting_message_id
        == exchange.messages[0].message_id
    )


def test_creation_greeting_seed_and_audio_are_fail_soft(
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

    # The deferred-voice companion has no finalized voice, so the
    # creation-time audio attach cannot synthesize. Creation must still
    # succeed and the greeting must still be seeded as text.
    payload = post_json(
        chooser_server,
        "/api/creator/create",
        {},
    )

    assert "created" in payload

    created = (
        chooser_server
        .chooser_state
        .created_companion()
    )

    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    exchanges = (
        RuntimeConversationStore(
            created.runtime_db_path
        )
        .load_exchanges()
    )

    assert [
        exchange.kind
        for exchange in exchanges
    ] == ["greeting"]


def test_creation_attaches_greeting_audio_for_in_chat_replay(
    chooser_server,
    tmp_path,
    monkeypatch,
):
    from types import SimpleNamespace

    redirect_browser_creation_storage(
        monkeypatch,
        tmp_path,
    )

    complete_browser_creator_with_voice(
        chooser_server
    )

    post_json(
        chooser_server,
        "/api/creator/create",
        {},
    )

    state = (
        chooser_server
        .chooser_state
    )

    created = state.created_companion()

    message_id = (
        state
        ._created_ready_greeting_message_id
    )

    assert message_id is not None

    finalized = SimpleNamespace(
        id=created.id,
        display_name=(
            created.display_name
        ),
        voice_provider="qwen",
        voice_name=(
            "runtime-rowan-test"
        ),
        runtime_db_path=(
            created.runtime_db_path
        ),
    )

    with state._lock:
        state._created_companion = (
            finalized
        )

        state._created_ready_audio_path = (
            None
        )

    audio_path = (
        tmp_path
        / "seeded-greeting.wav"
    )

    audio_path.write_bytes(
        b"RIFF"
        + (b"\x00" * 4)
        + b"WAVE"
        + b"seeded-greeting"
    )

    class FakeProvider:
        def synthesize(
            self,
            request,
        ):
            return str(
                audio_path
            )

    monkeypatch.setattr(
        chooser_state_creation,
        "resolve_runtime_speech_provider",
        lambda provider_id, selection, **kwargs: FakeProvider(),
    )

    chooser_server.application_settings = (
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                speech_provider=object(),
                fast_speech=False,
            )
        )
    )

    state._attach_created_ready_greeting_audio(
        chooser_server.application_settings
    )

    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    store = RuntimeConversationStore(
        created.runtime_db_path
    )

    artifact_id = store.load_message_speech(
        message_id
    )

    assert artifact_id is not None

    from app.speech_artifacts import (
        SpeechArtifactStore,
    )

    artifact_store = SpeechArtifactStore(
        created.id
    )

    assert artifact_store.load_record(
        artifact_id
    ) is not None


def test_ready_greeting_play_repairs_missing_audio_link(
    chooser_server,
    tmp_path,
    monkeypatch,
):
    """Milestone-12 punch: a TTS outage during creation left the
    seeded greeting permanently text-only - the completion screen's
    Play-greeting synthesized audio but nothing re-linked it to the
    greeting message. created_ready_greeting_audio() must now repair
    the link whenever it returns a path."""

    from pathlib import Path
    from types import SimpleNamespace

    redirect_browser_creation_storage(
        monkeypatch,
        tmp_path,
    )

    complete_browser_creator_with_voice(
        chooser_server
    )

    post_json(
        chooser_server,
        "/api/creator/create",
        {},
    )

    state = (
        chooser_server
        .chooser_state
    )

    created = state.created_companion()

    message_id = (
        state
        ._created_ready_greeting_message_id
    )

    assert message_id is not None

    finalized = SimpleNamespace(
        id=created.id,
        display_name=(
            created.display_name
        ),
        voice_provider="qwen",
        voice_name=(
            "runtime-rowan-test"
        ),
        runtime_db_path=(
            created.runtime_db_path
        ),
    )

    audio_path = (
        tmp_path
        / "repaired-greeting.wav"
    )

    audio_path.write_bytes(
        b"RIFF"
        + (b"\x00" * 4)
        + b"WAVE"
        + b"repaired-greeting"
    )

    with state._lock:
        state._created_companion = (
            finalized
        )

        # Simulate the outage outcome: audio exists (e.g. played
        # later) but the message link was never created.
        state._created_ready_audio_path = (
            audio_path
        )

    from app.runtime_conversation import (
        RuntimeConversationStore,
    )

    store = RuntimeConversationStore(
        created.runtime_db_path
    )

    assert store.load_message_speech(
        message_id
    ) is None

    served = state.created_ready_greeting_audio(
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                speech_provider=object(),
                fast_speech=False,
            )
        )
    )

    assert Path(served) == Path(audio_path)

    # The play call repaired the link.
    assert store.load_message_speech(
        message_id
    ) is not None

    # Idempotent: a second play does not duplicate or replace.
    first = store.load_message_speech(
        message_id
    )
    state.created_ready_greeting_audio(
        SimpleNamespace(
            state=lambda: SimpleNamespace(
                speech_provider=object(),
                fast_speech=False,
            )
        )
    )
    assert store.load_message_speech(
        message_id
    ) == first
