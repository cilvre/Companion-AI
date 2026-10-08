from dataclasses import dataclass
from typing import (
    Protocol,
    runtime_checkable,
)
import unicodedata

from app.creator.canonical_voice_asset import (
    CanonicalVoiceAsset,
)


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

    value = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    if not value:
        raise ValueError(
            f"{field_name} is required"
        )

    return value


@dataclass(frozen=True)
class CreatorVoiceDeliveryProvisioningRequest:
    """
    Provider-neutral request to provision one accepted canonical voice.

    canonical_asset is the already accepted application-owned source material.
    operation_id is an opaque stable idempotency identity for this logical
    provisioning operation. Retries must reuse it so an external provider can
    recover a request whose result may have been created before transport was
    interrupted.

    operation_id is not a canonical voice id, provider runtime voice id,
    filesystem identity, model name, or provider-specific delivery profile.
    """

    canonical_asset: CanonicalVoiceAsset
    operation_id: str

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.canonical_asset,
            CanonicalVoiceAsset,
        ):
            raise TypeError(
                "canonical_asset must be a "
                "CanonicalVoiceAsset"
            )

        object.__setattr__(
            self,
            "operation_id",
            _required_text(
                self.operation_id,
                field_name="operation_id",
            ),
        )


@dataclass(frozen=True)
class CreatorVoiceDeliveryProvisioningResult:
    """
    Provider-owned runtime identity produced by successful provisioning.

    This result deliberately contains no canonical source material or Creator
    persistence state. The caller owns the transition from an in-progress
    CreatorVoiceDeliveryState to READY.
    """

    provider_id: str
    voice_id: str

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
            "voice_id",
            _required_text(
                self.voice_id,
                field_name="voice_id",
            ),
        )


class CreatorVoiceDeliveryProvisioningUnavailable(
    RuntimeError
):
    """
    The configured external delivery provider could not provision the voice.

    This is recoverable Creator workflow failure. It grants no authority to
    start, stop, load, unload, or otherwise manage the external provider.
    """


@runtime_checkable
class CreatorVoiceDeliveryProvisioner(
    Protocol,
):
    """
    Provider-neutral capability for creating provider-owned delivery assets.

    Implementations may call an external provider service and may transform
    canonical source material into provider-specific hidden delivery assets.

    Implementations do not mutate canonical voice identity, Creator durable
    delivery state, or provider process/model lifecycle.
    """

    provider_id: str

    def provision(
        self,
        request: CreatorVoiceDeliveryProvisioningRequest,
    ) -> CreatorVoiceDeliveryProvisioningResult:
        ...
