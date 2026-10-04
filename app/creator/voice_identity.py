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
    Durable identity of the voice accepted as part of one companion.

    provider_id and voice_id identify the provider-owned canonical asset used
    by normal runtime speech. The source fields record which temporary
    candidate the user accepted.

    This contract deliberately does not prescribe the provider's physical
    representation. For Qwen, the corresponding provider asset may contain a
    reference waveform and exact transcript. Another future provider may use
    a different durable representation.

    Canonical identity is therefore not a display label, generated filename,
    VoiceDesign model name, or runtime delivery profile.
    """

    provider_id: str
    voice_id: str
    source_candidate_id: str
    source_kind: CreatorVoiceCandidateKind

    def __post_init__(
        self,
    ):
        for field_name in (
            "provider_id",
            "voice_id",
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
        voice_id,
    ):
        """
        Construct canonical identity from one explicitly accepted candidate.

        This is a pure identity transition. Provider materialization must
        succeed before callers persist the returned canonical identity as
        accepted companion state.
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
            provider_id=(
                candidate.provider_id
            ),
            voice_id=voice_id,
            source_candidate_id=(
                candidate.candidate_id
            ),
            source_kind=(
                candidate.kind
            ),
        )
