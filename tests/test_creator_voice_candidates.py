from dataclasses import (
    FrozenInstanceError,
)

import pytest

from app.creator.voice_candidates import (
    CreatorVoiceCandidateListing,
    CreatorVoiceCandidateSource,
    CreatorVoiceCandidateSourceUnavailable,
)
from app.creator.voice_identity import (
    CreatorVoiceCandidate,
    CreatorVoiceCandidateKind,
)


def designed_candidate():
    return CreatorVoiceCandidate(
        provider_id="qwen",
        candidate_id="design-run-42-option-2",
        kind="designed",
    )


def test_candidate_listing_keeps_identity_separate_from_label():
    candidate = designed_candidate()

    listing = CreatorVoiceCandidateListing(
        candidate=candidate,
        label="  Voice option 2  ",
    )

    assert listing.candidate is candidate

    assert (
        listing.label
        == "Voice option 2"
    )

    assert (
        listing.candidate.provider_id
        == "qwen"
    )

    assert (
        listing.candidate.candidate_id
        == "design-run-42-option-2"
    )

    assert (
        listing.candidate.kind
        is CreatorVoiceCandidateKind.DESIGNED
    )


def test_candidate_listing_does_not_create_canonical_or_storage_identity():
    listing = CreatorVoiceCandidateListing(
        candidate=designed_candidate(),
        label="Voice option 2",
    )

    assert not hasattr(
        listing,
        "voice_id",
    )

    assert not hasattr(
        listing,
        "path",
    )

    assert not hasattr(
        listing,
        "model",
    )

    assert not hasattr(
        listing,
        "audio",
    )

    assert not hasattr(
        listing,
        "delivery_profile",
    )


def test_candidate_listing_requires_candidate_contract():
    with pytest.raises(
        TypeError,
        match="CreatorVoiceCandidate",
    ):
        CreatorVoiceCandidateListing(
            candidate="candidate-001",
            label="Voice option 1",
        )


@pytest.mark.parametrize(
    "label",
    [
        "",
        "   ",
        "\t",
    ],
)
def test_candidate_listing_requires_nonblank_label(
    label,
):
    with pytest.raises(
        ValueError,
        match="label",
    ):
        CreatorVoiceCandidateListing(
            candidate=designed_candidate(),
            label=label,
        )


def test_candidate_listing_is_immutable():
    listing = CreatorVoiceCandidateListing(
        candidate=designed_candidate(),
        label="Voice option 2",
    )

    with pytest.raises(
        FrozenInstanceError
    ):
        listing.label = "Changed"


def test_candidate_source_protocol_accepts_temporary_inventory():
    designed = CreatorVoiceCandidateListing(
        candidate=designed_candidate(),
        label="Designed option",
    )

    cloned = CreatorVoiceCandidateListing(
        candidate=CreatorVoiceCandidate(
            provider_id="future-provider",
            candidate_id="clone-preview-7",
            kind="cloned",
        ),
        label="Clone preview",
    )

    class FakeCandidateSource:
        def list_candidates(
            self,
        ):
            return (
                designed,
                cloned,
            )

    source = FakeCandidateSource()

    assert isinstance(
        source,
        CreatorVoiceCandidateSource,
    )

    assert (
        source.list_candidates()
        == (
            designed,
            cloned,
        )
    )


def test_candidate_source_protocol_rejects_missing_operation():
    class NotCandidateSource:
        pass

    assert not isinstance(
        NotCandidateSource(),
        CreatorVoiceCandidateSource,
    )


def test_candidate_source_unavailable_is_runtime_failure():
    error = (
        CreatorVoiceCandidateSourceUnavailable(
            "candidate generation has not run"
        )
    )

    assert isinstance(
        error,
        RuntimeError,
    )
