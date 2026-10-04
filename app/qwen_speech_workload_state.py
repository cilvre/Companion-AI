from urllib.parse import (
    urlsplit,
    urlunsplit,
)

import requests

from app.speech_provider_catalog import (
    AvailableSpeechProvider,
)
from app.speech_provider_selection import (
    SpeechProviderSelection,
)
from app.speech_workload_state import (
    RESIDENT,
    UNKNOWN,
    SpeechWorkloadState,
)


_DEFAULT_TIMEOUT_SECONDS = 2.0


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


def _qwen_health_url(
    endpoint_url,
):
    """
    Resolve the provider-owned Qwen health route from its synthesis endpoint.

    This is transport routing only. It does not infer local/remote
    deployment or compute-resource placement from the hostname.
    """

    endpoint_url = _required_text(
        endpoint_url,
        field_name="endpoint_url",
    )

    parsed = urlsplit(
        endpoint_url
    )

    if (
        parsed.scheme
        not in {
            "http",
            "https",
        }
        or not parsed.netloc
        or parsed.hostname is None
    ):
        raise ValueError(
            "Qwen endpoint_url must be "
            "an HTTP or HTTPS URL with a host"
        )

    return urlunsplit(
        (
            parsed.scheme,
            parsed.netloc,
            "/health",
            "",
            "",
        )
    )


def _unknown(
    workload_id,
    note,
):
    return SpeechWorkloadState(
        workload_id=workload_id,
        residency=UNKNOWN,
        resource_id=None,
        notes=(
            note,
        ),
    )


class QwenSpeechWorkloadStateResolver:
    """
    Read Qwen's provider-owned runtime health contract.

    A matching ready service proves that the configured runtime model is
    already resident in that service process. The current Qwen health
    contract does not expose a concrete compute-resource identity, so
    resource_id remains None.

    Unreachable, malformed, not-ready, or identity-mismatched health is
    UNKNOWN rather than NOT_RESIDENT.
    """

    provider_id = "qwen"

    def __init__(
        self,
        *,
        get=None,
        timeout_seconds=(
            _DEFAULT_TIMEOUT_SECONDS
        ),
    ):
        if get is None:
            get = requests.get

        if not callable(
            get
        ):
            raise TypeError(
                "get must be callable"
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
                "timeout_seconds must be "
                "a number"
            )

        if timeout_seconds <= 0:
            raise ValueError(
                "timeout_seconds must be "
                "positive"
            )

        self._get = get
        self.timeout_seconds = float(
            timeout_seconds
        )

    def inspect(
        self,
        selection,
        descriptor,
    ):
        if not isinstance(
            selection,
            SpeechProviderSelection,
        ):
            raise TypeError(
                "selection must be a "
                "SpeechProviderSelection"
            )

        if not isinstance(
            descriptor,
            AvailableSpeechProvider,
        ):
            raise TypeError(
                "descriptor must be an "
                "AvailableSpeechProvider"
            )

        if (
            selection.provider_id
            != self.provider_id
            or descriptor.provider_id
            != self.provider_id
        ):
            raise ValueError(
                "Qwen workload state resolver "
                "requires provider_id 'qwen'"
            )

        fitment = (
            descriptor.runtime_fitment
        )

        if fitment is None:
            raise ValueError(
                "Qwen speech descriptor does "
                "not define a runtime workload"
            )

        workload_id = (
            fitment.workload_id
        )

        config = selection.config

        if not isinstance(
            config,
            dict,
        ):
            return _unknown(
                workload_id,
                (
                    "Qwen residency could not "
                    "be verified because the "
                    "configured runtime identity "
                    "is unavailable."
                ),
            )

        runtime = config.get(
            "runtime"
        )

        if not isinstance(
            runtime,
            dict,
        ):
            return _unknown(
                workload_id,
                (
                    "Qwen residency could not "
                    "be verified because "
                    "config.runtime is "
                    "unavailable."
                ),
            )

        model = runtime.get(
            "model"
        )

        if (
            not isinstance(
                model,
                str,
            )
            or not model.strip()
        ):
            return _unknown(
                workload_id,
                (
                    "Qwen residency could not "
                    "be verified because "
                    "config.runtime.model is "
                    "unavailable."
                ),
            )

        model = model.strip()

        attention = runtime.get(
            "attention"
        )

        if attention is not None:
            if (
                not isinstance(
                    attention,
                    str,
                )
                or not attention.strip()
            ):
                return _unknown(
                    workload_id,
                    (
                        "Qwen residency could not "
                        "be verified because "
                        "config.runtime.attention "
                        "is invalid."
                    ),
                )

            attention = (
                attention.strip()
            )

        if (
            selection.endpoint_url
            is None
        ):
            return _unknown(
                workload_id,
                (
                    "Qwen residency could not "
                    "be verified because no "
                    "service endpoint is "
                    "configured."
                ),
            )

        try:
            health_url = (
                _qwen_health_url(
                    selection.endpoint_url
                )
            )

            response = self._get(
                health_url,
                timeout=(
                    self.timeout_seconds
                ),
            )

            response.raise_for_status()

            health = response.json()

        except (
            requests.RequestException,
            OSError,
            ValueError,
        ):
            return _unknown(
                workload_id,
                (
                    "Qwen residency is unknown "
                    "because provider health "
                    "could not be read."
                ),
            )

        if not isinstance(
            health,
            dict,
        ):
            return _unknown(
                workload_id,
                (
                    "Qwen residency is unknown "
                    "because provider health "
                    "returned an invalid "
                    "payload."
                ),
            )

        if (
            health.get("ready")
            is not True
        ):
            return _unknown(
                workload_id,
                (
                    "Qwen residency is unknown "
                    "because the provider did "
                    "not report ready=true."
                ),
            )

        if (
            health.get(
                "provider_id"
            )
            != self.provider_id
        ):
            return _unknown(
                workload_id,
                (
                    "Qwen residency is unknown "
                    "because provider health "
                    "identity does not match "
                    "the configured provider."
                ),
            )

        if (
            health.get("model")
            != model
        ):
            return _unknown(
                workload_id,
                (
                    "Qwen residency is unknown "
                    "because the resident model "
                    "does not match the "
                    "configured runtime model."
                ),
            )

        if (
            attention is not None
            and health.get(
                "attention"
            )
            != attention
        ):
            return _unknown(
                workload_id,
                (
                    "Qwen residency is unknown "
                    "because the resident "
                    "attention implementation "
                    "does not match the "
                    "configured runtime."
                ),
            )

        resource_id = health.get(
            "resource_id"
        )

        if (
            not isinstance(
                resource_id,
                str,
            )
            or not resource_id.strip()
        ):
            resource_id = None
        else:
            resource_id = (
                resource_id.strip()
            )

        notes = [
            (
                "Qwen provider health "
                "proves the configured "
                "runtime model is resident."
            ),
        ]

        if resource_id is None:
            notes.append(
                (
                    "Qwen provider health does "
                    "not report an exact "
                    "compute-resource identity."
                )
            )
        else:
            notes.append(
                (
                    "Qwen provider health "
                    "reports exact compute "
                    "resource "
                    + resource_id
                    + "."
                )
            )

        return SpeechWorkloadState(
            workload_id=workload_id,
            residency=RESIDENT,
            resource_id=resource_id,
            notes=tuple(
                notes
            ),
        )
