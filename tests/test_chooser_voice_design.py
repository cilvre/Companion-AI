"""Chooser tests: voice setup hub, voice design generation, candidates, audition.
Split from test_companion_chooser.py on 2026-11-07 (pure motion).
Shared fakes/helpers live in tests/chooser_support.py."""
import re
from pathlib import Path

import pytest
from tests.chooser_support import (
    creator_javascript,
    creator_javascript_from_disk,
    BytesIO, CanonicalVoiceAssetStore, CreatorVoiceAuditionResult,
    CreatorVoiceCandidate, CreatorVoiceCandidateListing,
    CreatorVoiceCandidateStore, CreatorVoiceDeliveryProvisioningResult,
    DEFAULT_CREATOR_VOICE_AUDITION_TEXT, Event,
    FakeBrowserVoiceDesignCapability, FakeCreatorSynthesisBackend, HTTPError,
    Request, StoredCreatorVoiceCandidateAccess,
    StoredCreatorVoiceCanonicalAssetStager, Thread, chooser, chooser_server,
    complete_browser_creator_to_review,
    complete_creator_ready_greeting_for_creation,
    create_voice_design_route_server, json, post_json, read_json,
    redirect_browser_creation_storage, server_url, urlopen,
    wait_for_voice_design_generation, wave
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








def test_voice_flow_buttons_use_standard_styles():
    # Every button the voice subflow builds must carry the system's
    # standard button class (UX checklist #13), not browser defaults.
    javascript = (
        Path(__file__).resolve().parents[1]
        / "web"
        / "creator-voice.js"
    ).read_text(encoding="utf-8")

    button_creations = re.finditer(
        r"const (\w+) = \(?\s*document\.createElement\(\s*\"button\"\s*\)",
        javascript,
    )

    found = 0

    for match in button_creations:
        found += 1
        name = match.group(1)
        tail = javascript[match.end():match.end() + 400]
        assert re.search(
            rf"{name}\.className\s*=\s*\(?\s*\n?\s*"
            r"\"(primary|secondary)-button\"",
            tail,
        ), f"{name} lacks a standard button class"

    assert found >= 10


def test_voice_candidate_render_appends_in_place():
    # Poll refreshes must diff rows by candidate id instead of
    # blanking and redrawing the list (UX checklist #14).
    javascript = creator_javascript_from_disk()

    render_start = javascript.index(
        "function renderCreatorVoiceDesignCandidates("
    )
    render_body = javascript[
        render_start:javascript.index(
            "async function refreshCreatorVoiceDesignCandidates(",
            render_start,
        )
    ]

    assert "dataset.candidateId" in render_body
    assert "insertBefore" in render_body
    assert "voiceDesignCandidatesCache = designedCandidates" in render_body

    # The only replaceChildren allowed is the empty-list branch.
    assert render_body.count("replaceChildren") == 1

    # A rebuilt subflow paints the cached rows synchronously.
    assert (
        "voiceDesignCandidatesCache.length > 0"
        in javascript
    )


def test_voice_description_label_sits_above_textarea():
    # "Describe the voice" is a small header above the textarea,
    # not inline text beside it (UX checklist #16).
    javascript = creator_javascript_from_disk()

    assert 'label.className = (\n    "creator-field-label"' in javascript
    assert "label.appendChild(labelText)" in javascript

    styles = (
        Path(__file__).resolve().parent.parent
        / "web"
        / "styles.css"
    ).read_text(encoding="utf-8")

    assert ".creator-field-label {" in styles
    assert ".creator-field-label > span:first-child {" in styles


def test_voice_candidate_labels_distinguish_batches():
    # Labels are "Voice preview N of M"; the stored description is
    # shown on hover and a full list warns before culling (#15).
    javascript = creator_javascript_from_disk()

    # Hover shows the description that produced the candidate.
    assert "row.title = candidate.description" in javascript
    assert (
        'candidate.description || ""' in javascript
    )

    # Pre-batch warning before a culling batch.
    assert "will remove the oldest" in javascript
    assert "window.confirm" in javascript
    assert "generation_limits" in javascript


def test_creator_javascript_offers_voice_setup_hub(
    chooser_server,
):
    javascript = creator_javascript(chooser_server)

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
    javascript = creator_javascript(chooser_server)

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



def test_browser_creator_voice_candidate_discard_route(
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
            "/api/creator/voice-candidates/discard",
            {
                "candidate_id": browser_id,
            },
        )

        assert len(capability.delete_calls) == 1
        assert response["candidates"] == []

        # Discarding the same candidate again is a 404.
        with pytest.raises(
            HTTPError,
        ) as exc_info:
            post_json(
                server,
                "/api/creator/voice-candidates/discard",
                {
                    "candidate_id": browser_id,
                },
            )

        error = exc_info.value

        try:
            assert error.code == 404
        finally:
            error.close()

        # Bad payloads are 400s.
        for payload in (
            {},
            {"candidate_id": ""},
            {"candidate_id": "candidate-x", "extra": 1},
        ):
            with pytest.raises(
                HTTPError,
            ) as exc_info:
                post_json(
                    server,
                    "/api/creator/voice-candidates/discard",
                    payload,
                )

            error = exc_info.value

            try:
                assert error.code == 400
            finally:
                error.close()

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_poll_skips_rebuild_when_state_unchanged():
    # UX checklist #24: the 700ms poll rebuilt the whole stage every
    # tick, making the page stutter. Identical poll payloads now skip
    # the rebuild and just reschedule the poll.
    javascript = creator_javascript_from_disk()

    assert "lastRenderedCreatorSignature" in javascript
    assert "isPoll" in javascript
    assert "isPoll: true" in javascript

    state_start = javascript.index(
        "async function loadCreatorState("
    )
    state_body = javascript[state_start:]

    skip = state_body.index(
        "=== lastRenderedCreatorSignature"
    )
    full_render = state_body.index(
        "renderCreatorState(\n      payload.creator,"
    )
    assert skip < full_render

    # The skip path keeps polling so changes are still picked up.
    reschedule = state_body.index(
        "scheduleSynthesisPoll(",
        skip,
    )
    assert reschedule < full_render


def test_clone_hub_option_communicates_coming_soon():
    # UX checklist #19: cloning is intentionally not in this build,
    # so the hub button and subflow say "coming soon" instead of
    # reading like a dead end.
    javascript = creator_javascript_from_disk()

    assert '"Clone from a voice clip (coming soon)"' in javascript
    assert "Voice cloning is coming soon" in javascript
    assert "not available in this " not in javascript


def test_voice_setup_hub_uses_spaced_equal_button_grid():
    # UX checklist #18: the four hub options sit in a 2x2 grid with
    # spacing and share one button style.
    javascript = creator_javascript_from_disk()

    assert 'hubGrid.className = (\n    "creator-voice-hub-grid"' in javascript
    assert "hubGrid.append(" in javascript

    hub_start = javascript.index("function buildVoiceSetupHub(")
    hub_body = javascript[hub_start:javascript.index("async function creatorVoiceJson")]

    # All four hub options use the same secondary style.
    assert hub_body.count('className = "secondary-button"') == 4
    assert "primary-button" not in hub_body

    styles = (
        Path(__file__).resolve().parent.parent
        / "web"
        / "styles.css"
    ).read_text(encoding="utf-8")

    assert ".creator-voice-hub-grid {" in styles
    assert "grid-template-columns: repeat(2, minmax(0, 1fr));" in styles
    assert "gap: 12px;" in styles


def test_discard_button_and_explanatory_copy_present():
    # UX checklist #17: each candidate row gets a Discard button and
    # the list carries copy explaining previews are temporary.
    javascript = creator_javascript_from_disk()

    assert '"/api/creator/voice-candidates/discard"' in javascript
    assert "discardCreatorVoiceCandidate" in javascript
    assert '"Discard"' in javascript
    assert "creator-candidates-note" in javascript
    assert "Previews are temporary." in javascript

    styles = (
        Path(__file__).resolve().parent.parent
        / "web"
        / "styles.css"
    ).read_text(encoding="utf-8")

    assert ".creator-candidates-note {" in styles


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
