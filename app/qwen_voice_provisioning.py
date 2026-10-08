import base64
from copy import deepcopy

import requests

from app.creator.voice_provisioning import (
    CreatorVoiceDeliveryProvisioningRequest,
    CreatorVoiceDeliveryProvisioningResult,
    CreatorVoiceDeliveryProvisioningUnavailable,
)


_DEFAULT_TIMEOUT_SECONDS = 180.0

_PROVISIONING_CONFIG_FIELDS = frozenset(
    {
        "endpoint_url",
        "timeout_seconds",
    }
)

_PROVISIONING_COMPATIBILITY_FIELDS = frozenset(
    {
        "model",
        "seed",
    }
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

    value = value.strip()

    if not value:
        raise ValueError(
            f"{field_name} is required"
        )

    return value


def _provisioning_config(
    config,
):
    """
    Extract only Qwen configuration owned by delivery provisioning.

    Provisioning has its own explicit external-service endpoint. It is never
    inferred from the ordinary runtime synthesis endpoint or VoiceDesign
    endpoint.

    Historical model/seed placeholders deliberately have no semantics here.
    """

    if config is None:
        config = {}

    if not isinstance(
        config,
        dict,
    ):
        raise TypeError(
            "config must be an object or null"
        )

    provisioning = config.get(
        "provisioning"
    )

    if not isinstance(
        provisioning,
        dict,
    ):
        raise ValueError(
            "config.provisioning must be "
            "an object"
        )

    provisioning = deepcopy(
        provisioning
    )

    unknown = (
        set(provisioning)
        - _PROVISIONING_CONFIG_FIELDS
        - _PROVISIONING_COMPATIBILITY_FIELDS
    )

    if unknown:
        raise ValueError(
            "Unsupported config.provisioning "
            "field: "
            + ", ".join(
                sorted(
                    unknown
                )
            )
        )

    if "endpoint_url" not in provisioning:
        raise ValueError(
            "config.provisioning.endpoint_url "
            "is required"
        )

    endpoint_url = _required_text(
        provisioning[
            "endpoint_url"
        ],
        field_name=(
            "config.provisioning.endpoint_url"
        ),
    )

    timeout_seconds = (
        provisioning.get(
            "timeout_seconds",
            _DEFAULT_TIMEOUT_SECONDS,
        )
    )

    if (
        isinstance(
            timeout_seconds,
            bool,
        )
        or not isinstance(
            timeout_seconds,
            (
                int,
                float,
            ),
        )
    ):
        raise TypeError(
            "config.provisioning.timeout_seconds "
            "must be a number"
        )

    timeout_seconds = float(
        timeout_seconds
    )

    if timeout_seconds <= 0:
        raise ValueError(
            "config.provisioning.timeout_seconds "
            "must be positive"
        )

    return {
        "endpoint_url": endpoint_url,
        "timeout_seconds": (
            timeout_seconds
        ),
    }


def _raise_for_response_error(
    response,
):
    try:
        response.raise_for_status()

    except requests.HTTPError as exc:
        detail = ""

        try:
            detail = (
                response.text
                .strip()
            )
        except (
            AttributeError,
            TypeError,
        ):
            pass

        message = (
            "Qwen voice provisioning "
            f"request failed: {exc}"
        )

        if detail:
            message += (
                f" Response: {detail[:1000]}"
            )

        raise (
            CreatorVoiceDeliveryProvisioningUnavailable(
                message
            )
        ) from exc


def _response_result(
    response,
):
    try:
        payload = response.json()
    except (
        AttributeError,
        TypeError,
        ValueError,
    ) as exc:
        raise (
            CreatorVoiceDeliveryProvisioningUnavailable(
                "Qwen voice provisioning "
                "returned an invalid response"
            )
        ) from exc

    if not isinstance(
        payload,
        dict,
    ):
        raise (
            CreatorVoiceDeliveryProvisioningUnavailable(
                "Qwen voice provisioning "
                "response must be an object"
            )
        )

    expected = {
        "provider_id",
        "voice_id",
    }

    if set(payload) != expected:
        raise (
            CreatorVoiceDeliveryProvisioningUnavailable(
                "Qwen voice provisioning "
                "response has an unsupported shape"
            )
        )

    try:
        provider_id = _required_text(
            payload[
                "provider_id"
            ],
            field_name=(
                "provisioning response "
                "provider_id"
            ),
        )

        voice_id = _required_text(
            payload[
                "voice_id"
            ],
            field_name=(
                "provisioning response "
                "voice_id"
            ),
        )

    except (
        TypeError,
        ValueError,
    ) as exc:
        raise (
            CreatorVoiceDeliveryProvisioningUnavailable(
                "Qwen voice provisioning "
                "response identity is invalid"
            )
        ) from exc

    if provider_id != "qwen":
        raise (
            CreatorVoiceDeliveryProvisioningUnavailable(
                "Qwen voice provisioning "
                "returned the wrong provider"
            )
        )

    try:
        return (
            CreatorVoiceDeliveryProvisioningResult(
                provider_id=provider_id,
                voice_id=voice_id,
            )
        )
    except (
        TypeError,
        ValueError,
    ) as exc:
        raise (
            CreatorVoiceDeliveryProvisioningUnavailable(
                "Qwen voice provisioning "
                "result is invalid"
            )
        ) from exc


class QwenCreatorVoiceDeliveryProvisioner:
    """
    Application-side adapter for external Qwen delivery provisioning.

    The adapter receives already-accepted provider-neutral canonical source
    material and one durable operation identity. It sends only the service
    provisioning contract and returns the provider-owned runtime voice id.

    It does not generate canonical identity, mutate Creator state, choose or
    manage models, start/stop services, or perform ordinary speech synthesis.
    """

    provider_id = "qwen"

    def __init__(
        self,
        *,
        config,
        post=None,
    ):
        if (
            post is not None
            and not callable(
                post
            )
        ):
            raise TypeError(
                "post must be callable"
            )

        self._config = (
            _provisioning_config(
                config
            )
        )

        self._post = (
            requests.post
            if post is None
            else post
        )

    @property
    def provisioning_config(
        self,
    ):
        return deepcopy(
            self._config
        )

    def provision(
        self,
        request: CreatorVoiceDeliveryProvisioningRequest,
    ) -> CreatorVoiceDeliveryProvisioningResult:
        if not isinstance(
            request,
            CreatorVoiceDeliveryProvisioningRequest,
        ):
            raise TypeError(
                "request must be a "
                "CreatorVoiceDeliveryProvisioningRequest"
            )

        canonical = (
            request.canonical_asset
        )

        audio_path = (
            canonical.audio_path
        )

        if (
            not audio_path.exists()
            or audio_path.is_symlink()
            or not audio_path.is_file()
        ):
            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    "Canonical voice source audio "
                    "is missing or unsafe"
                )
            )

        try:
            audio = audio_path.read_bytes()
        except OSError as exc:
            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    "Canonical voice source audio "
                    "could not be read"
                )
            ) from exc

        if (
            len(audio) < 12
            or audio[:4] != b"RIFF"
            or audio[8:12] != b"WAVE"
        ):
            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    "Canonical voice source audio "
                    "is not WAV audio"
                )
            )

        payload = {
            "operation_id": (
                request.operation_id
            ),
            "audio_base64": (
                base64.b64encode(
                    audio
                ).decode(
                    "ascii"
                )
            ),
            "reference_text": (
                canonical.reference_text
            ),
            "language": (
                canonical.language
            ),
            "media_type": (
                canonical.media_type
            ),
        }

        try:
            response = self._post(
                self._config[
                    "endpoint_url"
                ],
                json=payload,
                timeout=(
                    self._config[
                        "timeout_seconds"
                    ]
                ),
            )

        except requests.RequestException as exc:
            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    "Qwen voice provisioning "
                    "service could not be reached"
                )
            ) from exc

        _raise_for_response_error(
            response
        )

        return _response_result(
            response
        )
