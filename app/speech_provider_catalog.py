from dataclasses import dataclass
from typing import (
    Protocol,
    runtime_checkable,
)

from app.speech_provider_selection import (
    SpeechProviderSelection,
)
from app.resource_fitment import (
    WorkloadFitmentRequirement,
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


@dataclass(frozen=True)
class AvailableSpeechProvider:
    """
    One speech-provider implementation available to Companion AI.

    This describes application-level provider configuration only. It does not
    identify which provider owns any individual companion voice.

    default_selection is provider-owned suggested configuration that a
    Settings UI may offer when the provider is first selected. It is not
    automatically activated merely because the provider appears here.

    runtime_fitment optionally describes a provider-characterized runtime
    workload for advisory local hardware comparison. It is never treated as
    an allocation or as authority to load, unload, move, or stop resources.

    advisory_notes may explain supported but uncharacterized alternatives.

    "Available" means Companion AI knows how to configure the implementation;
    it does not imply that an external service is currently running or ready.
    """

    provider_id: str
    display_name: str
    description: str
    endpoint_required: bool
    default_selection: SpeechProviderSelection
    runtime_fitment: (
        WorkloadFitmentRequirement
        | None
    ) = None
    advisory_notes: tuple[
        str,
        ...,
    ] = ()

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
            "display_name",
            _required_text(
                self.display_name,
                field_name="display_name",
            ),
        )

        object.__setattr__(
            self,
            "description",
            _required_text(
                self.description,
                field_name="description",
            ),
        )

        if not isinstance(
            self.endpoint_required,
            bool,
        ):
            raise TypeError(
                "endpoint_required must be a boolean"
            )

        if not isinstance(
            self.default_selection,
            SpeechProviderSelection,
        ):
            raise TypeError(
                "default_selection must be a "
                "SpeechProviderSelection"
            )

        selection = (
            SpeechProviderSelection.from_value(
                self.default_selection
            )
        )

        if (
            selection.provider_id
            != self.provider_id
        ):
            raise ValueError(
                "default_selection provider_id "
                "must match provider_id"
            )

        if (
            self.endpoint_required
            and selection.endpoint_url is None
        ):
            raise ValueError(
                "default_selection endpoint_url "
                "is required for this provider"
            )

        object.__setattr__(
            self,
            "default_selection",
            selection,
        )


        if (
            self.runtime_fitment is not None
            and not isinstance(
                self.runtime_fitment,
                WorkloadFitmentRequirement,
            )
        ):
            raise TypeError(
                "runtime_fitment must be a "
                "WorkloadFitmentRequirement "
                "or None"
            )

        if isinstance(
            self.advisory_notes,
            (
                str,
                bytes,
            ),
        ):
            raise TypeError(
                "advisory_notes must be "
                "an iterable of strings"
            )

        try:
            notes = tuple(
                _required_text(
                    note,
                    field_name="advisory_note",
                )
                for note
                in self.advisory_notes
            )
        except TypeError as exc:
            raise TypeError(
                "advisory_notes must be "
                "an iterable of strings"
            ) from exc

        if (
            len(notes)
            != len(
                set(
                    notes
                )
            )
        ):
            raise ValueError(
                "advisory_notes must not "
                "contain duplicates"
            )

        object.__setattr__(
            self,
            "advisory_notes",
            notes,
        )


class SpeechProviderCatalogUnavailable(
    RuntimeError
):
    pass


@runtime_checkable
class SpeechProviderCatalog(
    Protocol,
):
    """
    Read-only discovery contract for supported speech providers.

    Catalog implementations may know concrete provider implementations.
    Settings and HTTP consumers depend only on this contract.
    """

    def list_providers(
        self,
    ) -> tuple[
        AvailableSpeechProvider,
        ...,
    ]:
        ...
