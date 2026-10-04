from dataclasses import dataclass
from enum import Enum
import unicodedata


def _required_text(
    value,
    *,
    field_name,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{field_name} must be a string"
        )

    value = unicodedata.normalize(
        "NFKC",
        value,
    ).strip()

    if not value:
        raise ValueError(
            f"{field_name} is required"
        )

    return value


class CreatorVoiceCandidateKind(
    str,
    Enum,
):
    """
    How one temporary creator-time voice candidate was produced.

    Candidate kind describes provenance only. It does not select a speech
    provider implementation or prescribe how that provider stores candidate
    audio.
    """

    DESIGNED = "designed"
    CLONED = "cloned"


@dataclass(frozen=True)
class CreatorVoiceCandidate:
    """
    Temporary provider-owned voice candidate presented during Voice Setup.

    candidate_id is meaningful only to the provider capability that produced
    it. It is deliberately separate from the eventual canonical voice_id:
    auditioning or generating a candidate does not make that candidate part
    of companion canon.

    This identity contains no display name, filesystem path, model name, or
    audio bytes. Those are presentation, transport, or provider-storage
    concerns rather than durable creator identity.
    """

    provider_id: str
    candidate_id: str
    kind: CreatorVoiceCandidateKind

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "provider_id",
            _required_text(
                self.provider_id,
                field_name="provider_id",
            ),
        )

        object.__setattr__(
            self,
            "candidate_id",
            _required_text(
                self.candidate_id,
                field_name="candidate_id",
            ),
        )

        try:
            kind = (
                CreatorVoiceCandidateKind(
                    self.kind
                )
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise ValueError(
                "kind must be a supported "
                "CreatorVoiceCandidateKind"
            ) from exc

        object.__setattr__(
            self,
            "kind",
            kind,
        )


@dataclass(frozen=True)
class CanonicalVoiceIdentity:
    """
    Application-owned identity of the voice explicitly accepted as canon.

    canonical_voice_id belongs to Companion AI. It exists as soon as the
    user accepts one temporary creator candidate and is deliberately not a
    provider runtime voice id, generated filename, filesystem path, model
    name, delivery profile, or provisioning artifact.

    The source fields preserve provenance for the temporary provider-owned
    candidate that was accepted. They do not make provider identity the
    canonical identity.

    Provider materialization and delivery provisioning are separate later
    states that may fail or be retried without invalidating this accepted
    canonical identity.
    """

    canonical_voice_id: str
    source_provider_id: str
    source_candidate_id: str
    source_kind: CreatorVoiceCandidateKind

    def __post_init__(
        self,
    ):
        for field_name in (
            "canonical_voice_id",
            "source_provider_id",
            "source_candidate_id",
        ):
            object.__setattr__(
                self,
                field_name,
                _required_text(
                    getattr(
                        self,
                        field_name,
                    ),
                    field_name=field_name,
                ),
            )

        try:
            source_kind = (
                CreatorVoiceCandidateKind(
                    self.source_kind
                )
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise ValueError(
                "source_kind must be a supported "
                "CreatorVoiceCandidateKind"
            ) from exc

        object.__setattr__(
            self,
            "source_kind",
            source_kind,
        )

    @classmethod
    def accepted_candidate(
        cls,
        candidate,
        *,
        canonical_voice_id,
    ):
        """
        Create durable application identity for one explicitly accepted
        temporary candidate.

        This transition is pure and requires no provider materialization,
        runtime asset, provisioning result, or delivery profile.
        """

        if not isinstance(
            candidate,
            CreatorVoiceCandidate,
        ):
            raise TypeError(
                "candidate must be a "
                "CreatorVoiceCandidate"
            )

        return cls(
            canonical_voice_id=(
                canonical_voice_id
            ),
            source_provider_id=(
                candidate.provider_id
            ),
            source_candidate_id=(
                candidate.candidate_id
            ),
            source_kind=(
                candidate.kind
            ),
        )
