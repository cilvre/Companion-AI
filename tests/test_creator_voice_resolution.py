from dataclasses import (
    FrozenInstanceError,
)

import pytest

from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
    CreatorVoiceCandidate,
)
from app.creator.voice_resolution import (
    CreatorVoiceSetupDisposition,
    CreatorVoiceSetupResolution,
)


def canonical_voice():
    candidate = CreatorVoiceCandidate(
        provider_id="qwen",
        candidate_id="candidate-001",
        kind="designed",
    )

    return (
        CanonicalVoiceIdentity
        .accepted_candidate(
            candidate,
            canonical_voice_id=(
                "canonical-voice-001"
            ),
        )
    )


def test_resolution_defaults_to_unresolved():
    resolution = (
        CreatorVoiceSetupResolution()
    )

    assert (
        resolution.canonical_voice
        is None
    )

    assert (
        resolution.disposition
        is None
    )

    assert resolution.resolved is False
    assert resolution.has_voice is False


def test_accepted_voice_is_resolved_and_has_voice():
    voice = canonical_voice()

    resolution = (
        CreatorVoiceSetupResolution(
            canonical_voice=voice,
        )
    )

    assert (
        resolution.canonical_voice
        == voice
    )

    assert (
        resolution.disposition
        is None
    )

    assert resolution.resolved is True
    assert resolution.has_voice is True


def test_accepted_factory_uses_canonical_identity():
    voice = canonical_voice()

    resolution = (
        CreatorVoiceSetupResolution
        .accepted(
            voice
        )
    )

    assert (
        resolution.canonical_voice
        == voice
    )

    assert resolution.resolved is True
    assert resolution.has_voice is True


def test_deferred_is_resolved_without_voice():
    resolution = (
        CreatorVoiceSetupResolution
        .deferred()
    )

    assert (
        resolution.canonical_voice
        is None
    )

    assert (
        resolution.disposition
        is CreatorVoiceSetupDisposition.DEFERRED
    )

    assert resolution.resolved is True
    assert resolution.has_voice is False


def test_no_voice_is_resolved_without_voice():
    resolution = (
        CreatorVoiceSetupResolution
        .no_voice()
    )

    assert (
        resolution.canonical_voice
        is None
    )

    assert (
        resolution.disposition
        is CreatorVoiceSetupDisposition.NO_VOICE
    )

    assert resolution.resolved is True
    assert resolution.has_voice is False


@pytest.mark.parametrize(
    "value,expected",
    (
        (
            "deferred",
            CreatorVoiceSetupDisposition
            .DEFERRED,
        ),
        (
            "no_voice",
            CreatorVoiceSetupDisposition
            .NO_VOICE,
        ),
    ),
)
def test_resolution_normalizes_supported_disposition(
    value,
    expected,
):
    resolution = (
        CreatorVoiceSetupResolution(
            disposition=value
        )
    )

    assert (
        resolution.disposition
        is expected
    )


def test_resolution_rejects_unknown_disposition():
    with pytest.raises(
        ValueError,
        match="disposition",
    ):
        CreatorVoiceSetupResolution(
            disposition="legacy-selection",
        )


def test_resolution_rejects_noncanonical_voice():
    with pytest.raises(
        TypeError,
        match="CanonicalVoiceIdentity",
    ):
        CreatorVoiceSetupResolution(
            canonical_voice="voice-001",
        )


def test_resolution_rejects_voice_and_disposition_together():
    with pytest.raises(
        ValueError,
        match="both",
    ):
        CreatorVoiceSetupResolution(
            canonical_voice=(
                canonical_voice()
            ),
            disposition="deferred",
        )


def test_deferred_and_no_voice_are_distinct():
    deferred = (
        CreatorVoiceSetupResolution
        .deferred()
    )

    no_voice = (
        CreatorVoiceSetupResolution
        .no_voice()
    )

    assert deferred != no_voice

    assert (
        deferred.disposition
        is CreatorVoiceSetupDisposition.DEFERRED
    )

    assert (
        no_voice.disposition
        is CreatorVoiceSetupDisposition.NO_VOICE
    )


def test_unresolved_is_not_deferred():
    unresolved = (
        CreatorVoiceSetupResolution()
    )

    deferred = (
        CreatorVoiceSetupResolution
        .deferred()
    )

    assert unresolved != deferred
    assert unresolved.resolved is False
    assert deferred.resolved is True


def test_resolution_contains_no_workspace_or_delivery_state():
    resolution = (
        CreatorVoiceSetupResolution
        .accepted(
            canonical_voice()
        )
    )

    for field_name in (
        "workspace",
        "active_flow",
        "clone",
        "upload_id",
        "reference_text",
        "permission_confirmed",
        "candidate",
        "candidate_id",
        "voice_id",
        "runtime_voice_id",
        "provider_voice_id",
        "delivery_voice_id",
        "delivery_profile",
        "provisioning_status",
        "audio_path",
        "storage_path",
    ):
        assert not hasattr(
            resolution,
            field_name,
        )


def test_resolution_does_not_duplicate_provider_identity():
    resolution = (
        CreatorVoiceSetupResolution
        .accepted(
            canonical_voice()
        )
    )

    assert not hasattr(
        resolution,
        "provider_id",
    )

    assert not hasattr(
        resolution,
        "source_provider_id",
    )

    assert (
        resolution
        .canonical_voice
        .source_provider_id
        == "qwen"
    )


def test_resolution_contract_is_immutable():
    resolution = (
        CreatorVoiceSetupResolution()
    )

    with pytest.raises(
        FrozenInstanceError
    ):
        resolution.disposition = (
            CreatorVoiceSetupDisposition
            .DEFERRED
        )
