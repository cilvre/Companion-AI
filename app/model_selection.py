from copy import deepcopy
from dataclasses import dataclass
import json


_MODEL_SELECTION_FIELDS = frozenset(
    {
        "provider_id",
        "endpoint_url",
        "model_key",
        "instance_identifier",
        "load_config",
        "accepts_images",
    }
)


def _optional_bool(value, *, field_name):
    """Tri-state capability flag: None (untested) | True | False."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    raise TypeError(f"{field_name} must be a boolean or null")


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


def _load_config(
    value,
):
    if value is None:
        return None

    if not isinstance(
        value,
        dict,
    ):
        raise TypeError(
            "load_config must be an object or null"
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
            "load_config must contain only "
            "JSON-compatible values"
        ) from exc

    return candidate


@dataclass(frozen=True)
class ModelSelection:
    """
    Durable provider/model identity for one Companion AI model role.

    model_key is the provider's canonical model identity. Human-friendly
    labels are intentionally not authoritative persisted state; provider
    discovery can supply those when presenting the selection.

    instance_identifier is optional because a downloaded model can be
    selected before an instance exists.

    load_config is provider-owned JSON-compatible configuration retained
    so a managed lifecycle can faithfully restore a released model.
    """

    provider_id: str
    model_key: str
    endpoint_url: str | None = None
    instance_identifier: str | None = None
    load_config: dict | None = None
    accepts_images: bool | None = None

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
            "model_key",
            _required_text(
                self.model_key,
                field_name="model_key",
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
            "instance_identifier",
            _optional_text(
                self.instance_identifier,
                field_name=(
                    "instance_identifier"
                ),
            ),
        )

        object.__setattr__(
            self,
            "load_config",
            _load_config(
                self.load_config
            ),
        )

        object.__setattr__(
            self,
            "accepts_images",
            _optional_bool(
                self.accepts_images,
                field_name="accepts_images",
            ),
        )

    @classmethod
    def from_value(
        cls,
        value,
        *,
        field_name="model selection",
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
            - _MODEL_SELECTION_FIELDS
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

        missing = {
            "provider_id",
            "model_key",
        } - set(value)

        if missing:
            raise ValueError(
                f"{field_name} is missing: "
                + ", ".join(
                    sorted(
                        missing
                    )
                )
            )

        return cls(
            provider_id=(
                value["provider_id"]
            ),
            endpoint_url=(
                value.get(
                    "endpoint_url"
                )
            ),
            model_key=(
                value["model_key"]
            ),
            instance_identifier=(
                value.get(
                    "instance_identifier"
                )
            ),
            load_config=(
                value.get(
                    "load_config"
                )
            ),
            accepts_images=(
                value.get(
                    "accepts_images"
                )
            ),
        )
