import base64
from pathlib import Path
import subprocess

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
            "extraction_command": None,
            "extraction_timeout_seconds": 600.0,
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


class FakeCompleted:
    def __init__(self, *, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def extraction_config(**overrides):
    base = config()
    base["provisioning"]["extraction_command"] = [
        "/opt/flow/run-xvec-extract-flow.sh",
    ]
    base["provisioning"].update(overrides)
    return base


def embedding_response(value):
    return FakeResponse(
        payload={
            "provider_id": "qwen",
            "voice_id": "op-provider-runtime-001",
            "speaker_embedding": value,
        }
    )


def test_provisioning_config_accepts_extraction_fields():
    value = QwenCreatorVoiceDeliveryProvisioner(
        config=extraction_config(extraction_timeout_seconds=90),
        post=lambda *a, **k: FakeResponse(),
    )

    assert value.provisioning_config["extraction_command"] == [
        "/opt/flow/run-xvec-extract-flow.sh",
    ]
    assert value.provisioning_config["extraction_timeout_seconds"] == 90.0


def test_provisioning_config_defaults_extraction_timeout():
    value = QwenCreatorVoiceDeliveryProvisioner(
        config=extraction_config(),
        post=lambda *a, **k: FakeResponse(),
    )

    assert (
        value.provisioning_config["extraction_timeout_seconds"]
        == 600.0
    )


@pytest.mark.parametrize(
    "command",
    [
        "not-a-list",
        [],
        ["/ok", ""],
        ["/ok", 5],
    ],
)
def test_provisioning_config_rejects_bad_extraction_command(command):
    base = config()
    base["provisioning"]["extraction_command"] = command

    with pytest.raises(TypeError):
        QwenCreatorVoiceDeliveryProvisioner(
            config=base,
            post=lambda *a, **k: FakeResponse(),
        )


@pytest.mark.parametrize("timeout", [True, 0, -1, "240"])
def test_provisioning_config_rejects_bad_extraction_timeout(timeout):
    base = extraction_config(
        extraction_timeout_seconds=timeout
    )

    raises = TypeError if isinstance(timeout, (bool, str)) else ValueError
    with pytest.raises(raises):
        QwenCreatorVoiceDeliveryProvisioner(
            config=base,
            post=lambda *a, **k: FakeResponse(),
        )


def test_provision_skips_extraction_when_embedding_present(tmp_path):
    calls = []

    value = QwenCreatorVoiceDeliveryProvisioner(
        config=extraction_config(),
        post=lambda *a, **k: embedding_response(True),
        subprocess_run=lambda *a, **k: calls.append(a) or FakeCompleted(),
    )

    result = value.provision(provisioning_request(tmp_path))

    assert result.voice_id == "op-provider-runtime-001"
    assert calls == []


def test_provision_runs_extraction_when_embedding_missing(tmp_path):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs))
        return FakeCompleted()

    value = QwenCreatorVoiceDeliveryProvisioner(
        config=extraction_config(extraction_timeout_seconds=77),
        post=lambda *a, **k: embedding_response(False),
        subprocess_run=fake_run,
    )

    result = value.provision(provisioning_request(tmp_path))

    assert result.voice_id == "op-provider-runtime-001"
    assert len(calls) == 1
    argv, kwargs = calls[0]
    assert argv == [
        "/opt/flow/run-xvec-extract-flow.sh",
        "--voice-id",
        "op-provider-runtime-001",
    ]
    assert kwargs["timeout"] == 77.0
    assert kwargs["capture_output"] is True


def test_provision_unknown_embedding_runs_configured_command(tmp_path):
    # Older services omit the capability flag: unknown means "run the
    # idempotent flow", which no-ops when xvec.npy already exists.
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return FakeCompleted()

    value = QwenCreatorVoiceDeliveryProvisioner(
        config=extraction_config(),
        post=lambda *a, **k: FakeResponse(),
        subprocess_run=fake_run,
    )

    value.provision(provisioning_request(tmp_path))

    assert calls == [
        [
            "/opt/flow/run-xvec-extract-flow.sh",
            "--voice-id",
            "op-provider-runtime-001",
        ]
    ]


def test_provision_unknown_embedding_without_command_succeeds(tmp_path):
    # Backward compatibility: legacy service + no configured command
    # behaves exactly as before this feature.
    value = QwenCreatorVoiceDeliveryProvisioner(
        config=config(),
        post=lambda *a, **k: FakeResponse(),
    )

    result = value.provision(provisioning_request(tmp_path))

    assert result.voice_id == "op-provider-runtime-001"


def test_provision_without_command_fails_when_embedding_missing(tmp_path):
    value = QwenCreatorVoiceDeliveryProvisioner(
        config=config(),
        post=lambda *a, **k: embedding_response(False),
    )

    with pytest.raises(
        CreatorVoiceDeliveryProvisioningUnavailable,
        match="extraction_command",
    ):
        value.provision(provisioning_request(tmp_path))


def test_provision_surfaces_extraction_failure(tmp_path):
    value = QwenCreatorVoiceDeliveryProvisioner(
        config=extraction_config(),
        post=lambda *a, **k: embedding_response(False),
        subprocess_run=lambda *a, **k: FakeCompleted(
            returncode=1,
            stderr="extraction failed (rc 1): encoder exploded",
        ),
    )

    with pytest.raises(
        CreatorVoiceDeliveryProvisioningUnavailable,
        match="encoder exploded",
    ):
        value.provision(provisioning_request(tmp_path))


def test_provision_maps_extraction_timeout(tmp_path):
    def fake_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="flow", timeout=1)

    value = QwenCreatorVoiceDeliveryProvisioner(
        config=extraction_config(),
        post=lambda *a, **k: embedding_response(False),
        subprocess_run=fake_run,
    )

    with pytest.raises(
        CreatorVoiceDeliveryProvisioningUnavailable,
        match="timed out",
    ):
        value.provision(provisioning_request(tmp_path))


def test_provision_maps_extraction_start_failure(tmp_path):
    def fake_run(*args, **kwargs):
        raise FileNotFoundError("no such script")

    value = QwenCreatorVoiceDeliveryProvisioner(
        config=extraction_config(),
        post=lambda *a, **k: embedding_response(False),
        subprocess_run=fake_run,
    )

    with pytest.raises(
        CreatorVoiceDeliveryProvisioningUnavailable,
        match="could not be started",
    ):
        value.provision(provisioning_request(tmp_path))


def test_provisioning_response_rejects_non_bool_embedding_flag(tmp_path):
    value = QwenCreatorVoiceDeliveryProvisioner(
        config=extraction_config(),
        post=lambda *a, **k: embedding_response("yes"),
    )

    with pytest.raises(
        CreatorVoiceDeliveryProvisioningUnavailable,
        match="speaker_embedding flag is invalid",
    ):
        value.provision(provisioning_request(tmp_path))


def test_provisioning_response_rejects_unknown_fields(tmp_path):
    value = QwenCreatorVoiceDeliveryProvisioner(
        config=extraction_config(),
        post=lambda *a, **k: FakeResponse(
            payload={
                "provider_id": "qwen",
                "voice_id": "op-x",
                "surprise": 1,
            }
        ),
    )

    with pytest.raises(
        CreatorVoiceDeliveryProvisioningUnavailable,
        match="unsupported shape",
    ):
        value.provision(provisioning_request(tmp_path))


def test_provision_forwards_status_file_stages(tmp_path):
    stages = []

    def fake_run(argv, **kwargs):
        # The provisioner must pass a status file when a progress
        # callback is attached; simulate the flow script writing stages.
        status_path = Path(argv[argv.index("--status-file") + 1])
        status_path.write_text(
            '{"stage": "stopping_speech", "at": 1}\n'
            '{"stage": "extracting", "at": 2}\n'
            'not-json\n'
            '{"stage": "done", "at": 3}\n',
            encoding="utf-8",
        )
        return FakeCompleted()

    value = QwenCreatorVoiceDeliveryProvisioner(
        config=extraction_config(),
        post=lambda *a, **k: embedding_response(False),
        subprocess_run=fake_run,
        progress_callback=stages.append,
    )

    value.provision(provisioning_request(tmp_path))

    assert stages == ["stopping_speech", "extracting", "done"]


def test_provision_without_progress_callback_skips_status_file(tmp_path):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return FakeCompleted()

    value = QwenCreatorVoiceDeliveryProvisioner(
        config=extraction_config(),
        post=lambda *a, **k: embedding_response(False),
        subprocess_run=fake_run,
    )

    value.provision(provisioning_request(tmp_path))

    assert "--status-file" not in calls[0]


def test_set_progress_callback_validation_and_detach():
    value = QwenCreatorVoiceDeliveryProvisioner(
        config=extraction_config(),
        post=lambda *a, **k: FakeResponse(),
    )

    with pytest.raises(TypeError):
        value.set_progress_callback("not-callable")

    value.set_progress_callback(lambda stage: None)
    value.set_progress_callback(None)


def test_progress_callback_rejected_at_construction():
    with pytest.raises(TypeError):
        QwenCreatorVoiceDeliveryProvisioner(
            config=extraction_config(),
            post=lambda *a, **k: FakeResponse(),
            progress_callback=42,
        )
