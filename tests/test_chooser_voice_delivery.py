"""Chooser tests: voice delivery provisioning and ready-greeting flows.
Split from test_companion_chooser.py on 2026-11-07 (pure motion).
Shared fakes/helpers live in tests/chooser_support.py."""
import pytest
from tests.chooser_support import (
    CanonicalVoiceAsset, CanonicalVoiceIdentity, CreatorVoiceDeliveryAttempt,
    CreatorVoiceDeliveryProvisioningResult,
    CreatorVoiceDeliveryProvisioningUnavailable, CreatorVoiceDeliveryState,
    CreatorVoiceDeliveryStatus, DEFAULT_CREATOR_VOICE_AUDITION_TEXT, Event,
    FakeCreatorSynthesisBackend, HTTPError, Thread, chooser, chooser_server,
    complete_browser_creator_to_review, dataclasses, json, post_json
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
