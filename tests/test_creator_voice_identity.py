from dataclasses import FrozenInstanceError

import pytest

from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
    CreatorVoiceCandidate,
    CreatorVoiceCandidateKind,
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


def test_accepting_candidate_creates_distinct_canonical_identity():
    candidate = CreatorVoiceCandidate(
        provider_id="qwen",
        candidate_id="design-run-42-option-2",
        kind="designed",
    )

    canonical = (
        CanonicalVoiceIdentity
        .accepted_candidate(
            candidate,
            voice_id="mira-canonical",
        )
    )

    assert canonical.provider_id == "qwen"

    assert canonical.voice_id == (
        "mira-canonical"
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
        canonical.voice_id
        != canonical.source_candidate_id
    )


def test_canonical_identity_has_no_display_name_or_storage_contract():
    candidate = CreatorVoiceCandidate(
        provider_id="qwen",
        candidate_id="candidate-001",
        kind="designed",
    )

    canonical = (
        CanonicalVoiceIdentity
        .accepted_candidate(
            candidate,
            voice_id="rowan-canonical",
        )
    )

    assert not hasattr(
        canonical,
        "display_name",
    )

    assert not hasattr(
        canonical,
        "path",
    )

    assert not hasattr(
        canonical,
        "reference_audio",
    )

    assert not hasattr(
        canonical,
        "model",
    )


def test_canonical_identity_is_immutable():
    canonical = CanonicalVoiceIdentity(
        provider_id="qwen",
        voice_id="rowan-canonical",
        source_candidate_id="candidate-001",
        source_kind="designed",
    )

    with pytest.raises(
        FrozenInstanceError
    ):
        canonical.voice_id = "other"


def test_accept_candidate_requires_candidate_contract():
    with pytest.raises(
        TypeError,
        match="CreatorVoiceCandidate",
    ):
        (
            CanonicalVoiceIdentity
            .accepted_candidate(
                "candidate-001",
                voice_id="rowan-canonical",
            )
        )


@pytest.mark.parametrize(
    "field_name,value",
    [
        (
            "provider_id",
            "",
        ),
        (
            "voice_id",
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
        "provider_id": "qwen",
        "voice_id": "rowan-canonical",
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
            provider_id="qwen",
            voice_id="rowan-canonical",
            source_candidate_id=(
                "candidate-001"
            ),
            source_kind="legacy-list",
        )
