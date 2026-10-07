from dataclasses import dataclass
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




@dataclass(frozen=True)
class QwenSpeechProviderStatus:
    """
    Read-only observation of the configured external Qwen runtime.

    This result describes what the provider reports. It grants no lifecycle
    authority and never starts, stops, loads, unloads, or reconfigures Qwen.
    """

    status: str
    provider_id: str = "qwen"
    endpoint_url: str | None = None
    configured_model: str | None = None
    reported_model: str | None = None
    configured_attention: str | None = None
    reported_attention: str | None = None
    resource_id: str | None = None
    notes: tuple[str, ...] = ()


class QwenSpeechWorkloadStateResolver:
    """
    Read Qwen's provider-owned runtime health contract.

    inspect_status() exposes operational health for System Setup.

    inspect() preserves the provider-neutral workload residency contract used
    by fitment. Only an exact ready identity match proves RESIDENT. Every
    other operational outcome remains UNKNOWN rather than being treated as
    proof that the configured workload is absent.

    Neither method has lifecycle authority.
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

    def inspect_status(
        self,
        selection,
    ):
        """
        Observe the configured Qwen service without mutating it.
        """

        if not isinstance(
            selection,
            SpeechProviderSelection,
        ):
            raise TypeError(
                "selection must be a "
                "SpeechProviderSelection"
            )

        if (
            selection.provider_id
            != self.provider_id
        ):
            raise ValueError(
                "Qwen status resolver requires "
                "provider_id 'qwen'"
            )

        endpoint_url = (
            selection.endpoint_url
        )

        config = selection.config

        if not isinstance(
            config,
            dict,
        ):
            return QwenSpeechProviderStatus(
                status="invalid_configuration",
                endpoint_url=endpoint_url,
                notes=(
                    (
                        "Qwen status could not be "
                        "verified because the "
                        "configured runtime identity "
                        "is unavailable."
                    ),
                ),
            )

        runtime = config.get(
            "runtime"
        )

        if not isinstance(
            runtime,
            dict,
        ):
            return QwenSpeechProviderStatus(
                status="invalid_configuration",
                endpoint_url=endpoint_url,
                notes=(
                    (
                        "Qwen status could not be "
                        "verified because "
                        "config.runtime is unavailable."
                    ),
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
            return QwenSpeechProviderStatus(
                status="invalid_configuration",
                endpoint_url=endpoint_url,
                notes=(
                    (
                        "Qwen status could not be "
                        "verified because "
                        "config.runtime.model is "
                        "unavailable."
                    ),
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
                return QwenSpeechProviderStatus(
                    status="invalid_configuration",
                    endpoint_url=endpoint_url,
                    configured_model=model,
                    notes=(
                        (
                            "Qwen status could not be "
                            "verified because "
                            "config.runtime.attention "
                            "is invalid."
                        ),
                    ),
                )

            attention = (
                attention.strip()
            )

        if endpoint_url is None:
            return QwenSpeechProviderStatus(
                status="invalid_configuration",
                endpoint_url=None,
                configured_model=model,
                configured_attention=attention,
                notes=(
                    (
                        "Qwen status could not be "
                        "verified because no service "
                        "endpoint is configured."
                    ),
                ),
            )

        try:
            health_url = (
                _qwen_health_url(
                    endpoint_url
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
            return QwenSpeechProviderStatus(
                status="unavailable",
                endpoint_url=endpoint_url,
                configured_model=model,
                configured_attention=attention,
                notes=(
                    (
                        "Qwen provider health could "
                        "not be read."
                    ),
                ),
            )

        if not isinstance(
            health,
            dict,
        ):
            return QwenSpeechProviderStatus(
                status="invalid_response",
                endpoint_url=endpoint_url,
                configured_model=model,
                configured_attention=attention,
                notes=(
                    (
                        "Qwen provider health returned "
                        "an invalid payload."
                    ),
                ),
            )

        reported_model = health.get(
            "model"
        )

        if not isinstance(
            reported_model,
            str,
        ):
            reported_model = None

        reported_attention = health.get(
            "attention"
        )

        if not isinstance(
            reported_attention,
            str,
        ):
            reported_attention = None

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

        common = {
            "endpoint_url": endpoint_url,
            "configured_model": model,
            "reported_model": reported_model,
            "configured_attention": attention,
            "reported_attention": (
                reported_attention
            ),
            "resource_id": resource_id,
        }

        if (
            health.get("ready")
            is not True
        ):
            return QwenSpeechProviderStatus(
                status="not_ready",
                notes=(
                    (
                        "Qwen provider answered but "
                        "did not report ready=true."
                    ),
                ),
                **common,
            )

        if (
            health.get(
                "provider_id"
            )
            != self.provider_id
        ):
            return QwenSpeechProviderStatus(
                status="identity_mismatch",
                notes=(
                    (
                        "Qwen provider health "
                        "identity does not match the "
                        "configured provider."
                    ),
                ),
                **common,
            )

        if (
            reported_model
            != model
        ):
            return QwenSpeechProviderStatus(
                status="identity_mismatch",
                notes=(
                    (
                        "Qwen resident model does not "
                        "match the configured runtime "
                        "model."
                    ),
                ),
                **common,
            )

        if (
            attention is not None
            and reported_attention
            != attention
        ):
            return QwenSpeechProviderStatus(
                status="identity_mismatch",
                notes=(
                    (
                        "Qwen resident attention "
                        "implementation does not match "
                        "the configured runtime."
                    ),
                ),
                **common,
            )

        notes = [
            (
                "Qwen provider health confirms the "
                "configured runtime is ready."
            ),
        ]

        if resource_id is None:
            notes.append(
                (
                    "Qwen provider health does not "
                    "report an exact compute-resource "
                    "identity."
                )
            )
        else:
            notes.append(
                (
                    "Qwen provider health reports "
                    "exact compute resource "
                    + resource_id
                    + "."
                )
            )

        return QwenSpeechProviderStatus(
            status="ready",
            notes=tuple(
                notes
            ),
            **common,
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

        status = self.inspect_status(
            selection
        )

        return SpeechWorkloadState(
            workload_id=(
                fitment.workload_id
            ),
            residency=(
                RESIDENT
                if status.status == "ready"
                else UNKNOWN
            ),
            resource_id=(
                status.resource_id
                if status.status == "ready"
                else None
            ),
            notes=status.notes,
        )
