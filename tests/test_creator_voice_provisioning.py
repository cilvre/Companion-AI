from pathlib import Path

import pytest

from app.creator.canonical_voice_asset import (
    CanonicalVoiceAsset,
)
from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
)
from app.creator.voice_provisioning import (
    CreatorVoiceDeliveryProvisioner,
    CreatorVoiceDeliveryProvisioningRequest,
    CreatorVoiceDeliveryProvisioningResult,
)


def canonical_asset():
    return CanonicalVoiceAsset(
        identity=CanonicalVoiceIdentity(
            canonical_voice_id="Rowan Vale",
            source_provider_id="qwen",
            source_candidate_id=(
                "design-run-42-option-2"
            ),
            source_kind="designed",
        ),
        audio_path=Path(
            "/not/provider/runtime/reference.wav"
        ),
        reference_text=(
            "This is Rowan's exact "
            "accepted reference."
        ),
        language="English",
        media_type="audio/wav",
    )


def test_provisioning_request_keeps_canonical_asset_and_operation_identity():
    asset = canonical_asset()

    request = (
        CreatorVoiceDeliveryProvisioningRequest(
            canonical_asset=asset,
            operation_id=(
                "  creator-draft-"
                "8f0f43c5  "
            ),
        )
    )

    assert request.canonical_asset is asset

    assert (
        request.operation_id
        == "creator-draft-8f0f43c5"
    )


def test_provisioning_request_requires_canonical_asset():
    with pytest.raises(
        TypeError,
        match="CanonicalVoiceAsset",
    ):
        CreatorVoiceDeliveryProvisioningRequest(
            canonical_asset="not-an-asset",
            operation_id="operation-1",
        )


@pytest.mark.parametrize(
    "operation_id",
    (
        "",
        "   ",
        None,
    ),
)
def test_provisioning_request_requires_operation_identity(
    operation_id,
):
    error = (
        TypeError
        if operation_id is None
        else ValueError
    )

    with pytest.raises(
        error,
        match="operation_id",
    ):
        CreatorVoiceDeliveryProvisioningRequest(
            canonical_asset=(
                canonical_asset()
            ),
            operation_id=operation_id,
        )


def test_provisioning_result_owns_only_provider_runtime_identity():
    result = (
        CreatorVoiceDeliveryProvisioningResult(
            provider_id=" qwen ",
            voice_id=" runtime-voice-001 ",
        )
    )

    assert result.provider_id == "qwen"

    assert (
        result.voice_id
        == "runtime-voice-001"
    )

    for field_name in (
        "canonical_voice",
        "canonical_voice_id",
        "canonical_asset",
        "source_provider_id",
        "source_candidate_id",
        "source_kind",
        "audio_path",
        "reference_text",
        "language",
        "media_type",
        "operation_id",
        "attempt_number",
        "model",
        "endpoint_url",
        "delivery_profile",
    ):
        assert not hasattr(
            result,
            field_name,
        )


@pytest.mark.parametrize(
    (
        "field_name",
        "value",
        "error",
    ),
    (
        (
            "provider_id",
            "",
            ValueError,
        ),
        (
            "provider_id",
            None,
            TypeError,
        ),
        (
            "voice_id",
            "   ",
            ValueError,
        ),
        (
            "voice_id",
            None,
            TypeError,
        ),
    ),
)
def test_provisioning_result_requires_runtime_identity(
    field_name,
    value,
    error,
):
    values = {
        "provider_id": "qwen",
        "voice_id": "runtime-voice-001",
    }

    values[
        field_name
    ] = value

    with pytest.raises(
        error,
        match=field_name,
    ):
        CreatorVoiceDeliveryProvisioningResult(
            **values
        )


def test_provisioner_protocol_is_provider_neutral():
    class FakeProvisioner:
        provider_id = "future-provider"

        def provision(
            self,
            request,
        ):
            assert isinstance(
                request,
                CreatorVoiceDeliveryProvisioningRequest,
            )

            return (
                CreatorVoiceDeliveryProvisioningResult(
                    provider_id=(
                        self.provider_id
                    ),
                    voice_id=(
                        "provider-owned-voice"
                    ),
                )
            )

    provisioner = FakeProvisioner()

    assert isinstance(
        provisioner,
        CreatorVoiceDeliveryProvisioner,
    )

    result = provisioner.provision(
        CreatorVoiceDeliveryProvisioningRequest(
            canonical_asset=(
                canonical_asset()
            ),
            operation_id="operation-1",
        )
    )

    assert (
        result.provider_id
        == "future-provider"
    )

    assert (
        result.voice_id
        == "provider-owned-voice"
    )


def test_provider_neutral_contract_contains_no_qwen_configuration():
    request = (
        CreatorVoiceDeliveryProvisioningRequest(
            canonical_asset=(
                canonical_asset()
            ),
            operation_id="operation-1",
        )
    )

    for field_name in (
        "provider_id",
        "model",
        "attention",
        "generation",
        "endpoint_url",
        "voice_root",
        "resource_id",
        "execution_target",
        "seed",
    ):
        assert not hasattr(
            request,
            field_name,
        )
