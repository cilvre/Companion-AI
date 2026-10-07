from typing import (
    Protocol,
    runtime_checkable,
)

from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
)


class CreatorVoiceCanonicalizationUnavailable(
    RuntimeError
):
    """
    Accepted creator voice source material could not be durably staged.
    """


@runtime_checkable
class CreatorVoiceCanonicalAssetStager(
    Protocol
):
    """
    Stage and, when necessary, roll back one accepted canonical voice asset.

    This boundary is provider-neutral. It preserves application-owned
    canonical source material only; it does not provision runtime delivery
    assets or mutate an external speech service.
    """

    def stage(
        self,
        identity: CanonicalVoiceIdentity,
    ):
        ...

    def discard(
        self,
        identity: CanonicalVoiceIdentity,
    ) -> bool:
        ...


@runtime_checkable
class CreatorVoiceCanonicalAssetPublisher(
    Protocol
):
    """
    Publish one already-staged canonical voice into companion-owned storage.

    Publication is part of the local companion creation transaction. It
    preserves canonical source material only; provider-specific runtime
    delivery provisioning remains a separate concern.
    """

    def publish(
        self,
        identity: CanonicalVoiceIdentity,
        companion_data_dir,
    ):
        ...
