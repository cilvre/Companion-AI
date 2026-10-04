from dataclasses import FrozenInstanceError

import pytest

from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
    CreatorVoiceCandidate,
    CreatorVoiceCandidateKind,
)


def designed_candidate():
    return CreatorVoiceCandidate(
        provider_id="qwen",
        candidate_id="design-run-42-option-2",
        kind="designed",
    )


def test_designed_candidate_keeps_provider_owned_temporary_identity():
    candidate = CreatorVoiceCandidate(
        provider_id=" qwen ",
        candidate_id=" candidate-001 ",
        kind="designed",
    )

    assert candidate.provider_id == "qwen"

    assert (
        candidate.candidate_id
        == "candidate-001"
    )

    assert (
        candidate.kind
        is CreatorVoiceCandidateKind.DESIGNED
    )


def test_cloned_candidate_kind_is_supported_without_provider_assumptions():
    candidate = CreatorVoiceCandidate(
        provider_id="future-provider",
        candidate_id="clone-preview-7",
        kind=(
            CreatorVoiceCandidateKind.CLONED
        ),
    )

    assert (
        candidate.kind
        is CreatorVoiceCandidateKind.CLONED
    )


@pytest.mark.parametrize(
    "field_name,value",
    [
        (
            "provider_id",
            "",
        ),
        (
            "candidate_id",
            "   ",
        ),
    ],
)
def test_candidate_requires_nonblank_identity(
    field_name,
    value,
):
    values = {
        "provider_id": "qwen",
        "candidate_id": "candidate-001",
        "kind": "designed",
    }

    values[field_name] = value

    with pytest.raises(
        ValueError,
        match=field_name,
    ):
        CreatorVoiceCandidate(
            **values
        )


def test_candidate_rejects_unknown_kind():
    with pytest.raises(
        ValueError,
        match="kind",
    ):
        CreatorVoiceCandidate(
            provider_id="qwen",
            candidate_id="candidate-001",
            kind="installed-list-entry",
        )


def test_accepting_candidate_creates_application_owned_canonical_identity():
    candidate = designed_candidate()

    canonical = (
        CanonicalVoiceIdentity
        .accepted_candidate(
            candidate,
            canonical_voice_id=(
                "canonical-voice-001"
            ),
        )
    )

    assert (
        canonical.canonical_voice_id
        == "canonical-voice-001"
    )

    assert (
        canonical.source_provider_id
        == "qwen"
    )

    assert (
        canonical.source_candidate_id
        == "design-run-42-option-2"
    )

    assert (
        canonical.source_kind
        is CreatorVoiceCandidateKind.DESIGNED
    )

    assert (
        canonical.canonical_voice_id
        != canonical.source_candidate_id
    )


def test_canonical_identity_does_not_require_provider_runtime_asset():
    canonical = (
        CanonicalVoiceIdentity
        .accepted_candidate(
            designed_candidate(),
            canonical_voice_id=(
                "canonical-voice-001"
            ),
        )
    )

    assert not hasattr(
        canonical,
        "provider_id",
    )

    assert not hasattr(
        canonical,
        "voice_id",
    )

    assert not hasattr(
        canonical,
        "runtime_voice_id",
    )

    assert not hasattr(
        canonical,
        "provider_voice_id",
    )

    assert not hasattr(
        canonical,
        "delivery_voice_id",
    )


def test_canonical_identity_has_no_storage_or_provisioning_contract():
    canonical = (
        CanonicalVoiceIdentity
        .accepted_candidate(
            designed_candidate(),
            canonical_voice_id=(
                "canonical-voice-001"
            ),
        )
    )

    for field_name in (
        "display_name",
        "path",
        "reference_audio",
        "model",
        "delivery_profile",
        "provisioning_status",
    ):
        assert not hasattr(
            canonical,
            field_name,
        )


def test_canonical_acceptance_is_pure_and_independent_of_provider_work():
    candidate = designed_candidate()

    canonical = (
        CanonicalVoiceIdentity
        .accepted_candidate(
            candidate,
            canonical_voice_id=(
                "canonical-voice-001"
            ),
        )
    )

    assert (
        canonical.source_candidate_id
        == candidate.candidate_id
    )

    assert (
        canonical.source_provider_id
        == candidate.provider_id
    )


def test_canonical_identity_is_immutable():
    canonical = CanonicalVoiceIdentity(
        canonical_voice_id=(
            "canonical-voice-001"
        ),
        source_provider_id="qwen",
        source_candidate_id="candidate-001",
        source_kind="designed",
    )

    with pytest.raises(
        FrozenInstanceError
    ):
        canonical.canonical_voice_id = (
            "other"
        )


def test_accept_candidate_requires_candidate_contract():
    with pytest.raises(
        TypeError,
        match="CreatorVoiceCandidate",
    ):
        (
            CanonicalVoiceIdentity
            .accepted_candidate(
                "candidate-001",
                canonical_voice_id=(
                    "canonical-voice-001"
                ),
            )
        )


@pytest.mark.parametrize(
    "field_name,value",
    [
        (
            "canonical_voice_id",
            "",
        ),
        (
            "source_provider_id",
            " ",
        ),
        (
            "source_candidate_id",
            "\t",
        ),
    ],
)
def test_canonical_identity_requires_complete_identity(
    field_name,
    value,
):
    values = {
        "canonical_voice_id": (
            "canonical-voice-001"
        ),
        "source_provider_id": "qwen",
        "source_candidate_id": (
            "candidate-001"
        ),
        "source_kind": "designed",
    }

    values[field_name] = value

    with pytest.raises(
        ValueError,
        match=field_name,
    ):
        CanonicalVoiceIdentity(
            **values
        )


def test_canonical_identity_rejects_unknown_source_kind():
    with pytest.raises(
        ValueError,
        match="source_kind",
    ):
        CanonicalVoiceIdentity(
            canonical_voice_id=(
                "canonical-voice-001"
            ),
            source_provider_id="qwen",
            source_candidate_id=(
                "candidate-001"
            ),
            source_kind="legacy-list",
        )
