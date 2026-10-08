import base64

import pytest
import requests

from app.creator.canonical_voice_asset import (
    CanonicalVoiceAsset,
)
from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
)
from app.creator.voice_provisioning import (
    CreatorVoiceDeliveryProvisioner,
    CreatorVoiceDeliveryProvisioningRequest,
    CreatorVoiceDeliveryProvisioningUnavailable,
)
from app.qwen_voice_provisioning import (
    QwenCreatorVoiceDeliveryProvisioner,
)


VALID_WAV = (
    b"RIFF"
    b"\x00\x00\x00\x00"
    b"WAVE"
    b"reference"
)


class FakeResponse:
    def __init__(
        self,
        *,
        status_code=200,
        payload=None,
        text="",
        json_error=None,
    ):
        if payload is None:
            payload = {
                "provider_id": "qwen",
                "voice_id": (
                    "op-provider-runtime-001"
                ),
            }

        self.status_code = (
            status_code
        )
        self._payload = payload
        self.text = text
        self._json_error = (
            json_error
        )

    def raise_for_status(
        self,
    ):
        if self.status_code >= 400:
            raise requests.HTTPError(
                f"{self.status_code} "
                "Server Error"
            )

    def json(
        self,
    ):
        if self._json_error is not None:
            raise self._json_error

        return self._payload


def config():
    return {
        "runtime": {
            "model": "runtime-model",
        },
        "voice_design": {
            "endpoint_url": (
                "http://design.test/"
                "api/voice-design"
            ),
            "model": "design-model",
        },
        "provisioning": {
            "endpoint_url": (
                "http://qwen-runtime.test/"
                "api/voices/provision"
            ),
            "timeout_seconds": 240,
            "model": (
                "historical-unused-model"
            ),
            "seed": 4404,
        },
    }


def provisioning_request(
    tmp_path,
    *,
    operation_id="operation-001",
    content=VALID_WAV,
):
    audio_path = (
        tmp_path
        / "reference.wav"
    )

    audio_path.write_bytes(
        content
    )

    canonical = CanonicalVoiceAsset(
        identity=(
            CanonicalVoiceIdentity(
                canonical_voice_id=(
                    "Rowan Vale / Human Name"
                ),
                source_provider_id="qwen",
                source_candidate_id=(
                    "design-run-42-option-2"
                ),
                source_kind="designed",
            )
        ),
        audio_path=audio_path,
        reference_text=(
            "This is the exact "
            "reference transcript."
        ),
        language="English",
        media_type="audio/wav",
    )

    return (
        CreatorVoiceDeliveryProvisioningRequest(
            canonical_asset=canonical,
            operation_id=operation_id,
        )
    )


def test_qwen_provisioner_implements_provider_neutral_contract():
    value = (
        QwenCreatorVoiceDeliveryProvisioner(
            config=config(),
            post=lambda *args, **kwargs: (
                FakeResponse()
            ),
        )
    )

    assert isinstance(
        value,
        CreatorVoiceDeliveryProvisioner,
    )

    assert value.provider_id == "qwen"


def test_qwen_provisioner_posts_only_delivery_asset_contract(
    tmp_path,
):
    captured = {}

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured[
            "url"
        ] = url

        captured[
            "json"
        ] = json

        captured[
            "timeout"
        ] = timeout

        return FakeResponse()

    value = (
        QwenCreatorVoiceDeliveryProvisioner(
            config=config(),
            post=fake_post,
        )
    )

    request = provisioning_request(
        tmp_path
    )

    result = value.provision(
        request
    )

    assert captured[
        "url"
    ] == (
        "http://qwen-runtime.test/"
        "api/voices/provision"
    )

    assert captured[
        "timeout"
    ] == 240.0

    payload = captured[
        "json"
    ]

    assert set(payload) == {
        "operation_id",
        "audio_base64",
        "reference_text",
        "language",
        "media_type",
    }

    assert payload[
        "operation_id"
    ] == "operation-001"

    assert (
        base64.b64decode(
            payload[
                "audio_base64"
            ]
        )
        == VALID_WAV
    )

    assert payload[
        "reference_text"
    ] == (
        "This is the exact "
        "reference transcript."
    )

    assert payload[
        "language"
    ] == "English"

    assert payload[
        "media_type"
    ] == "audio/wav"

    for forbidden in (
        "canonical_voice_id",
        "candidate_id",
        "companion_id",
        "display_name",
        "model",
        "seed",
        "runtime",
        "voice_design",
        "voice_id",
    ):
        assert (
            forbidden
            not in payload
        )

    assert result.provider_id == "qwen"

    assert (
        result.voice_id
        == "op-provider-runtime-001"
    )


def test_qwen_provisioner_uses_explicit_provisioning_endpoint_only(
    tmp_path,
):
    captured = {}

    value_config = config()

    value_config[
        "runtime_endpoint_url"
    ] = (
        "http://must-not-be-used.test/"
        "api/synthesize"
    )

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured[
            "url"
        ] = url

        return FakeResponse()

    value = (
        QwenCreatorVoiceDeliveryProvisioner(
            config=value_config,
            post=fake_post,
        )
    )

    value.provision(
        provisioning_request(
            tmp_path
        )
    )

    assert captured[
        "url"
    ] == (
        "http://qwen-runtime.test/"
        "api/voices/provision"
    )


def test_qwen_provisioner_copies_its_configuration():
    value_config = config()

    value = (
        QwenCreatorVoiceDeliveryProvisioner(
            config=value_config,
            post=lambda *args, **kwargs: (
                FakeResponse()
            ),
        )
    )

    value_config[
        "provisioning"
    ][
        "endpoint_url"
    ] = "mutated"

    assert (
        value
        .provisioning_config[
            "endpoint_url"
        ]
        == (
            "http://qwen-runtime.test/"
            "api/voices/provision"
        )
    )


def test_qwen_provisioner_requires_provisioning_section():
    with pytest.raises(
        ValueError,
        match="config.provisioning",
    ):
        QwenCreatorVoiceDeliveryProvisioner(
            config={
                "runtime": {
                    "model": "runtime-model",
                },
            },
        )


def test_qwen_provisioner_requires_explicit_endpoint():
    with pytest.raises(
        ValueError,
        match="endpoint_url",
    ):
        QwenCreatorVoiceDeliveryProvisioner(
            config={
                "provisioning": {},
            },
        )


@pytest.mark.parametrize(
    "field,value",
    [
        (
            "model",
            "legacy-model",
        ),
        (
            "seed",
            4404,
        ),
    ],
)
def test_qwen_provisioner_accepts_historical_placeholder_fields_as_inert(
    field,
    value,
):
    supplied = {
        "endpoint_url": (
            "http://qwen.test/"
            "api/voices/provision"
        ),
        field: value,
    }

    provisioner = (
        QwenCreatorVoiceDeliveryProvisioner(
            config={
                "provisioning": supplied,
            },
        )
    )

    assert (
        provisioner
        .provisioning_config
        == {
            "endpoint_url": (
                "http://qwen.test/"
                "api/voices/provision"
            ),
            "timeout_seconds": 180.0,
        }
    )

    assert (
        field
        not in provisioner
        .provisioning_config
    )


def test_qwen_provisioner_rejects_unknown_provisioning_field():
    with pytest.raises(
        ValueError,
        match="Unsupported config.provisioning",
    ):
        QwenCreatorVoiceDeliveryProvisioner(
            config={
                "provisioning": {
                    "endpoint_url": (
                        "http://qwen.test/"
                        "api/voices/provision"
                    ),
                    "future_unknown_field": True,
                },
            },
        )


@pytest.mark.parametrize(
    "timeout",
    [
        True,
        "180",
    ],
)
def test_qwen_provisioner_rejects_non_numeric_timeout(
    timeout,
):
    value = config()

    value[
        "provisioning"
    ][
        "timeout_seconds"
    ] = timeout

    with pytest.raises(
        TypeError,
        match="timeout_seconds",
    ):
        QwenCreatorVoiceDeliveryProvisioner(
            config=value,
        )


@pytest.mark.parametrize(
    "timeout",
    [
        0,
        -1,
    ],
)
def test_qwen_provisioner_rejects_non_positive_timeout(
    timeout,
):
    value = config()

    value[
        "provisioning"
    ][
        "timeout_seconds"
    ] = timeout

    with pytest.raises(
        ValueError,
        match="positive",
    ):
        QwenCreatorVoiceDeliveryProvisioner(
            config=value,
        )


def test_qwen_provisioner_rejects_non_request():
    value = (
        QwenCreatorVoiceDeliveryProvisioner(
            config=config(),
        )
    )

    with pytest.raises(
        TypeError,
        match=(
            "CreatorVoiceDelivery"
            "ProvisioningRequest"
        ),
    ):
        value.provision(
            "not-a-request"
        )


def test_qwen_provisioner_reports_missing_canonical_audio(
    tmp_path,
):
    request = provisioning_request(
        tmp_path
    )

    request.canonical_asset.audio_path.unlink()

    value = (
        QwenCreatorVoiceDeliveryProvisioner(
            config=config(),
        )
    )

    with pytest.raises(
        CreatorVoiceDeliveryProvisioningUnavailable,
        match="missing or unsafe",
    ):
        value.provision(
            request
        )


def test_qwen_provisioner_rejects_non_wav_canonical_audio(
    tmp_path,
):
    value = (
        QwenCreatorVoiceDeliveryProvisioner(
            config=config(),
        )
    )

    with pytest.raises(
        CreatorVoiceDeliveryProvisioningUnavailable,
        match="not WAV audio",
    ):
        value.provision(
            provisioning_request(
                tmp_path,
                content=b"not-a-wave-file",
            )
        )


def test_qwen_provisioner_reports_unreachable_service(
    tmp_path,
):
    def broken_post(
        *args,
        **kwargs,
    ):
        raise requests.ConnectionError(
            "offline"
        )

    value = (
        QwenCreatorVoiceDeliveryProvisioner(
            config=config(),
            post=broken_post,
        )
    )

    with pytest.raises(
        CreatorVoiceDeliveryProvisioningUnavailable,
        match="could not be reached",
    ):
        value.provision(
            provisioning_request(
                tmp_path
            )
        )


def test_qwen_provisioner_includes_service_error_body(
    tmp_path,
):
    value = (
        QwenCreatorVoiceDeliveryProvisioner(
            config=config(),
            post=(
                lambda *args, **kwargs: (
                    FakeResponse(
                        status_code=409,
                        text=(
                            '{"detail":'
                            '"different source material"}'
                        ),
                    )
                )
            ),
        )
    )

    with pytest.raises(
        CreatorVoiceDeliveryProvisioningUnavailable,
        match="different source material",
    ):
        value.provision(
            provisioning_request(
                tmp_path
            )
        )


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {
            "provider_id": "qwen",
        },
        {
            "provider_id": "wrong-provider",
            "voice_id": "runtime-001",
        },
        {
            "provider_id": "qwen",
            "voice_id": "runtime-001",
            "unexpected": True,
        },
    ],
)
def test_qwen_provisioner_rejects_invalid_success_response(
    tmp_path,
    payload,
):
    value = (
        QwenCreatorVoiceDeliveryProvisioner(
            config=config(),
            post=(
                lambda *args, **kwargs: (
                    FakeResponse(
                        payload=payload
                    )
                )
            ),
        )
    )

    with pytest.raises(
        CreatorVoiceDeliveryProvisioningUnavailable,
    ):
        value.provision(
            provisioning_request(
                tmp_path
            )
        )


def test_qwen_provisioner_rejects_non_json_success_response(
    tmp_path,
):
    value = (
        QwenCreatorVoiceDeliveryProvisioner(
            config=config(),
            post=(
                lambda *args, **kwargs: (
                    FakeResponse(
                        json_error=ValueError(
                            "not json"
                        )
                    )
                )
            ),
        )
    )

    with pytest.raises(
        CreatorVoiceDeliveryProvisioningUnavailable,
        match="invalid response",
    ):
        value.provision(
            provisioning_request(
                tmp_path
            )
        )


def test_qwen_provisioner_rejects_invalid_post():
    with pytest.raises(
        TypeError,
        match="post must be callable",
    ):
        QwenCreatorVoiceDeliveryProvisioner(
            config=config(),
            post="not-callable",
        )
