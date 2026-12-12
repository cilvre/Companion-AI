import pytest

from tests.chooser_support import (
    creator_javascript_from_disk,
)

from app.creator.creator_draft import (
    _voice_selection_from_mapping,
    _voice_selection_to_mapping,
)
from app.creator.voice_selection import (
    DeferredVoiceSelection,
    VoiceSelection,
    VoiceSelectionKind,
)


def test_deferred_voice_selection_is_explicit():
    selection = DeferredVoiceSelection()

    assert (
        selection.kind
        is VoiceSelectionKind.DEFERRED
    )

    assert isinstance(
        selection,
        VoiceSelection,
    )


def test_none_still_means_voice_setup_is_unresolved():
    assert (
        _voice_selection_to_mapping(
            None
        )
        is None
    )

    assert (
        _voice_selection_from_mapping(
            None
        )
        is None
    )


def test_deferred_selection_is_not_serialized_as_none():
    selection = DeferredVoiceSelection()

    assert (
        _voice_selection_to_mapping(
            selection
        )
        == {
            "kind": "deferred",
        }
    )


def test_deferred_voice_selection_round_trips():
    restored = (
        _voice_selection_from_mapping(
            {
                "kind": "deferred",
            }
        )
    )

    assert isinstance(
        restored,
        DeferredVoiceSelection,
    )

    assert (
        restored.kind
        is VoiceSelectionKind.DEFERRED
    )


def test_deferred_mapping_rejects_extra_fields():
    with pytest.raises(
        ValueError,
        match=(
            "creator draft deferred "
            "voice selection"
        ),
    ):
        _voice_selection_from_mapping(
            {
                "kind": "deferred",
                "voice_id": "not-allowed",
            }
        )


def test_unknown_voice_selection_kind_still_fails_closed():
    with pytest.raises(
        ValueError,
        match=(
            "unsupported creator draft "
            "voice selection kind"
        ),
    ):
        _voice_selection_from_mapping(
            {
                "kind": "mystery",
            }
        )



def test_deferred_voice_creator_api_and_ui_are_explicit():
    from pathlib import Path

    project_root = (
        Path(__file__)
        .resolve()
        .parents[1]
    )

    chooser = (
        project_root
        / "app"
        / "companion_chooser.py"
    ).read_text(
        encoding="utf-8"
    )

    # The route moved to the FastAPI chooser port when the stdlib
    # server was deleted; the state logic stays in companion_chooser.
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

    assert (
        "def defer_creator_voice("
        in chooser
    )

    # The live defer path resolves the canonical resolution; the
    # legacy '"kind": "deferred"' serialization died with
    # serialized_creator_voice_selection (voice-compat cleanup A).
    assert (
        ".deferred()"
        in chooser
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
