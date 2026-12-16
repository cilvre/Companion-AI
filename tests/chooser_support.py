"""Shared fakes, fixture, and helpers for the split chooser test files.
Extracted verbatim from test_companion_chooser.py on 2026-11-07 (pure motion).
The chooser_server fixture is pytest-discoverable here for all split files."""
import ast
import os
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
                    provider_id="lmstudio",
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
        # 2s was too tight for the creator create flow on slower
        # hardware (Windows validation box); the flow does real work
        # (voice staging, definition writes) before responding.
        timeout=15,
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



def confirm_basics(
    server,
):
    """Resolve and confirm the basics stage.

    Basics now ends with the display_name question, so confirming it
    fires identity synthesis. Returns the continue payload; the
    session lands on personality afterwards.
    """
    resolve_current_creator_section(
        server
    )

    return post_json(
        server,
        "/api/creator/continue",
        {},
    )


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
        self.delete_calls = []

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

    def delete(
        self,
        candidate_id,
    ):
        self.delete_calls.append(
            candidate_id
        )
        remaining = tuple(
            listing
            for listing
            in self.candidates
            if listing.candidate.candidate_id
            != candidate_id
        )
        if len(remaining) == len(self.candidates):
            raise FileNotFoundError(candidate_id)
        self.candidates = remaining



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


CREATOR_SCRIPTS = (
    "/creator-core.js",
    "/creator-synthesis.js",
    "/creator-review.js",
    "/creator-voice.js",
    "/creator-state.js",
)


def creator_script(
    chooser_server,
    name,
):
    """Fetch one creator page script by path (e.g. '/creator-review.js')."""
    with urlopen(
        server_url(chooser_server, name),
        timeout=2,
    ) as response:
        return response.read().decode("utf-8")


def creator_javascript(
    chooser_server,
):
    """Concatenated creator page scripts in load order.

    creator.js was split into five classic scripts on 2026-11-07; tests
    that string-assert on the page's JavaScript read the concatenation.
    """
    parts = []
    for script in CREATOR_SCRIPTS:
        with urlopen(
            server_url(chooser_server, script),
            timeout=2,
        ) as response:
            parts.append(response.read().decode("utf-8"))
    return "".join(parts)


CREATOR_SCRIPT_FILES = (
    "creator-core.js",
    "creator-synthesis.js",
    "creator-review.js",
    "creator-voice.js",
    "creator-state.js",
)


def creator_javascript_from_disk():
    """Concatenated creator page scripts from disk in load order.

    For tests that string-inspect the page JavaScript without a server.
    """
    web_root = Path(__file__).resolve().parents[1] / "web"
    return "".join(
        (web_root / name).read_text(encoding="utf-8")
        for name in CREATOR_SCRIPT_FILES
    )


# ---------------------------------------------------------------------------
# FastAPI chooser mode (increment 7+): the stdlib chooser server was
# deleted, so the entire chooser suite runs against the FastAPI port
# through the adapter below, with zero edits to the test files themselves.
# The adapter exposes the same surface the tests use: server_port,
# serve_forever, shutdown, server_close, chooser_state, and free attribute
# assignment.
# ---------------------------------------------------------------------------

FASTAPI_TEST_MODE = True


class FastAPIChooserServerAdapter:
    """uvicorn-backed stand-in for the stdlib chooser server."""

    def __init__(self, container):
        import socket as _socket
        import http.client

        import uvicorn

        from app.webapp.chooser import create_chooser_app

        self.chooser_state = container.chooser_state
        self._container = container

        self._sock = _socket.socket()
        self._sock.bind(("127.0.0.1", 0))
        self.server_port = self._sock.getsockname()[1]

        self._server = uvicorn.Server(
            uvicorn.Config(
                create_chooser_app(container),
                log_level="warning",
                timeout_graceful_shutdown=1,
            )
        )
        self._thread = Thread(
            target=self._server.run,
            kwargs={"sockets": [self._sock]},
            daemon=True,
        )
        self._thread.start()

        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                conn = http.client.HTTPConnection(
                    "127.0.0.1", self.server_port, timeout=1
                )
                conn.request("GET", "/api/companions")
                conn.getresponse().read()
                conn.close()
                break
            except OSError:
                time.sleep(0.05)
        else:
            raise RuntimeError("FastAPI chooser adapter never came up")

    @property
    def application_settings(self):
        # Handlers read this off the container at request time; tests may
        # reassign it on the server object after construction (stdlib
        # semantics), so forward reads and writes to the container.
        return self._container.application_settings

    @application_settings.setter
    def application_settings(self, value):
        self._container.application_settings = value

    def serve_forever(self):
        self._thread.join()

    def shutdown(self):
        self._server.should_exit = True

    def server_close(self):
        self._thread.join(timeout=5)


def _fastapi_create_companion_chooser_server(companions, **kwargs):
    from app.webapp.chooser import build_chooser_container

    kwargs.pop("host", None)
    kwargs.pop("port", None)
    container = build_chooser_container(companions=companions, **kwargs)
    return FastAPIChooserServerAdapter(container)


# The stdlib factory no longer exists; publish the FastAPI replacement
# under the old name so every suite that calls it keeps working.
chooser.create_companion_chooser_server = (
    _fastapi_create_companion_chooser_server
)
