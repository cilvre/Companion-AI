import pytest

from tests.chooser_support import (
    creator_javascript_from_disk,
)

def test_deferred_voice_creator_api_and_ui_are_explicit():
    from pathlib import Path

    project_root = (
        Path(__file__)
        .resolve()
        .parents[1]
    )

    # The defer state logic lives in the setup mixin split out of
    # companion_chooser (increment 3b); the route moved to the FastAPI
    # chooser port when the stdlib server was deleted.
    chooser_routes = (
        project_root
        / "app"
        / "webapp"
        / "chooser.py"
    ).read_text(
        encoding="utf-8"
    )

    javascript = creator_javascript_from_disk()

    assert (
        "/api/creator/voice/defer"
        in chooser_routes
    )

    setup = (
        project_root
        / "app"
        / "chooser_state_setup.py"
    ).read_text(
        encoding="utf-8"
    )

    assert (
        "def defer_creator_voice("
        in setup
    )

    # The live defer path resolves the canonical resolution; the
    # legacy '"kind": "deferred"' serialization died with
    # serialized_creator_voice_selection (voice-compat cleanup A).
    assert (
        ".deferred()"
        in setup
    )

    assert (
        "/api/creator/voice/defer"
        in javascript
    )

    assert (
        "Not now — add a voice later"
        in javascript
    )

def test_creator_ready_greeting_ui_surfaces_progress_retry_and_polling():
    from pathlib import Path

    project_root = (
        Path(__file__)
        .resolve()
        .parents[1]
    )

    javascript = creator_javascript_from_disk()

    assert (
        "/api/creator/ready-greeting/retry"
        in javascript
    )

    assert (
        "Getting ready to say hello..."
        in javascript
    )

    assert (
        "Ready to say hello"
        in javascript
    )

    assert (
        "Retry greeting"
        in javascript
    )

    assert (
        'generation.status === "generating"'
        in javascript
    )

    assert (
        "greetingGenerating"
        in javascript
    )

    assert (
        'generation.status === "failed"'
        in javascript
    )

    assert (
        'generation.status === "interrupted"'
        in javascript
    )


def test_creator_voice_delivery_ui_surfaces_progress_retry_and_polling():
    from pathlib import Path

    project_root = (
        Path(__file__)
        .resolve()
        .parents[1]
    )

    javascript = creator_javascript_from_disk()

    assert (
        "/api/creator/voice-delivery/retry"
        in javascript
    )

    assert (
        "Finding their voice..."
        in javascript
    )

    assert (
        "Retry voice setup"
        in javascript
    )

    assert (
        'delivery.status === "provisioning"'
        in javascript
    )

    assert (
        "deliveryProvisioning"
        in javascript
    )

    assert (
        'document.body.dataset.creatorStage\n        !== "voice_setup"'
        in javascript
    )

    assert (
        "preserveQuestionForm,"
        in javascript
    )

    assert (
        'delivery.status === "failed"'
        in javascript
    )

    assert (
        'delivery.status === "interrupted"'
        in javascript
    )

    assert (
        'delivery.status === "ready"'
        in javascript
    )


def test_creator_create_button_requires_ready_greeting():
    from pathlib import Path

    project_root = (
        Path(__file__)
        .resolve()
        .parents[1]
    )

    javascript = creator_javascript_from_disk()

    assert (
        "readyGreetingAvailable"
        in javascript
    )

    assert (
        'greetingGeneration.status'
        in javascript
    )

    assert (
        '=== "ready"'
        in javascript
    )

    assert (
        "voiceSetupResolved"
        in javascript
    )

    assert (
        "&& readyGreetingAvailable"
        in javascript
    )

    assert (
        "Their first greeting must be ready before"
        in javascript
    )
