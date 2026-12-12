from dataclasses import dataclass
from typing import (
    Protocol,
    runtime_checkable,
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


def _optional_positive_int(
    value,
    *,
    field_name,
):
    if value is None:
        return None

    if (
        isinstance(
            value,
            bool,
        )
        or not isinstance(
            value,
            int,
        )
    ):
        raise TypeError(
            f"{field_name} must be an integer or null"
        )

    if value <= 0:
        raise ValueError(
            f"{field_name} must be positive"
        )

    return value


@dataclass(frozen=True)
class AvailableModel:
    """
    Presentation metadata for one provider-discovered model.

    provider_id + endpoint_url + model_key identify the selectable model.
    display_name and descriptive fields are discovery metadata only.

    A singular loaded instance may expose its identifier and provider-owned
    load configuration. Multiple loaded instances are reported as loaded,
    but deliberately do not guess which instance should become canonical.
    """

    provider_id: str
    endpoint_url: str
    model_key: str
    display_name: str
    size_bytes: int | None = None
    params_string: str | None = None
    architecture: str | None = None
    max_context_length: int | None = None
    format: str | None = None
    vision: bool = False
    trained_for_tool_use: bool = False
    loaded: bool = False
    loadable: bool = False
    loaded_instance_count: int = 0
    loaded_instance_identifier: str | None = None
    loaded_load_config: dict | None = None

    def __post_init__(
        self,
    ):
        for field_name in (
            "provider_id",
            "endpoint_url",
            "model_key",
            "display_name",
        ):
            object.__setattr__(
                self,
                field_name,
                _required_text(
                    getattr(
                        self,
                        field_name,
                    ),
                    field_name=field_name,
                ),
            )

        for field_name in (
            "params_string",
            "architecture",
            "format",
            "loaded_instance_identifier",
        ):
            object.__setattr__(
                self,
                field_name,
                _optional_text(
                    getattr(
                        self,
                        field_name,
                    ),
                    field_name=field_name,
                ),
            )

        object.__setattr__(
            self,
            "size_bytes",
            _optional_positive_int(
                self.size_bytes,
                field_name="size_bytes",
            ),
        )

        object.__setattr__(
            self,
            "max_context_length",
            _optional_positive_int(
                self.max_context_length,
                field_name="max_context_length",
            ),
        )

        for field_name in (
            "vision",
            "trained_for_tool_use",
            "loaded",
            "loadable",
        ):
            value = getattr(
                self,
                field_name,
            )

            if not isinstance(
                value,
                bool,
            ):
                raise TypeError(
                    f"{field_name} must be boolean"
                )

        if (
            isinstance(
                self.loaded_instance_count,
                bool,
            )
            or not isinstance(
                self.loaded_instance_count,
                int,
            )
        ):
            raise TypeError(
                "loaded_instance_count must be an integer"
            )

        if self.loaded_instance_count < 0:
            raise ValueError(
                "loaded_instance_count must not be negative"
            )

        if (
            self.loaded
            != (
                self.loaded_instance_count
                > 0
            )
        ):
            raise ValueError(
                "loaded must match loaded_instance_count"
            )

        if (
            self.loaded_instance_count
            != 1
            and (
                self.loaded_instance_identifier
                is not None
                or self.loaded_load_config
                is not None
            )
        ):
            raise ValueError(
                "singular loaded instance metadata "
                "requires exactly one loaded instance"
            )

        if (
            self.loaded_load_config is not None
            and not isinstance(
                self.loaded_load_config,
                dict,
            )
        ):
            raise TypeError(
                "loaded_load_config must be an object or null"
            )


class ModelCatalogUnavailable(
    RuntimeError,
):
    pass


@runtime_checkable
class ModelCatalog(
    Protocol,
):
    def list_models(
        self,
    ) -> tuple[AvailableModel, ...]:
        ...
