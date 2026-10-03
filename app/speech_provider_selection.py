from copy import deepcopy
from dataclasses import dataclass
import json

from app.deployment_topology import (
    normalize_provider_deployment,
)


_SPEECH_PROVIDER_SELECTION_FIELDS = frozenset(
    {
        "provider_id",
        "deployment",
        "endpoint_url",
        "config",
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
            f"{field_name} must not be blank"
        )

    return value


def _optional_text(
    value,
    *,
    field_name,
):
    if value is None:
        return None

    return _required_text(
        value,
        field_name=field_name,
    )


def _provider_config(
    value,
):
    if value is None:
        return None

    if not isinstance(
        value,
        dict,
    ):
        raise TypeError(
            "config must be an object or null"
        )

    candidate = deepcopy(
        value
    )

    try:
        json.dumps(
            candidate,
            allow_nan=False,
        )
    except (
        TypeError,
        ValueError,
    ) as exc:
        raise ValueError(
            "config must contain only "
            "JSON-compatible values"
        ) from exc

    return candidate


@dataclass(frozen=True)
class SpeechProviderSelection:
    """
    Durable application-level configuration for one speech provider.

    provider_id identifies the provider implementation. deployment
    explicitly records whether that provider runs on the Companion AI host or
    elsewhere. None means legacy/not-yet-declared topology; locality is never
    inferred from endpoint_url.

    endpoint_url is optional because some providers may run in-process or
    derive transport from provider-owned configuration.

    config is deliberately provider-owned JSON-compatible state. Companion
    AI does not impose one generic speech-model field because providers may
    require multiple model roles, reference assets, provisioning settings,
    or other provider-specific runtime configuration.
    """

    provider_id: str
    deployment: str | None = None
    endpoint_url: str | None = None
    config: dict | None = None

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
            "deployment",
            normalize_provider_deployment(
                self.deployment,
                field_name="deployment",
            ),
        )

        object.__setattr__(
            self,
            "endpoint_url",
            _optional_text(
                self.endpoint_url,
                field_name="endpoint_url",
            ),
        )

        object.__setattr__(
            self,
            "config",
            _provider_config(
                self.config
            ),
        )

    @classmethod
    def from_value(
        cls,
        value,
        *,
        field_name=(
            "speech provider selection"
        ),
    ):
        if value is None:
            return None

        if isinstance(
            value,
            cls,
        ):
            return deepcopy(
                value
            )

        if not isinstance(
            value,
            dict,
        ):
            raise TypeError(
                f"{field_name} must be an "
                "object or null"
            )

        unknown = (
            set(value)
            - _SPEECH_PROVIDER_SELECTION_FIELDS
        )

        if unknown:
            raise ValueError(
                f"Unsupported {field_name} field: "
                + ", ".join(
                    sorted(
                        unknown
                    )
                )
            )

        if "provider_id" not in value:
            raise ValueError(
                f"{field_name} is missing: "
                "provider_id"
            )

        return cls(
            provider_id=value[
                "provider_id"
            ],
            deployment=value.get(
                "deployment"
            ),
            endpoint_url=value.get(
                "endpoint_url"
            ),
            config=value.get(
                "config"
            ),
        )
