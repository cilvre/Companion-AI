from dataclasses import dataclass

from app.resource_fitment import (
    FitmentResult,
    LocalHardwareSnapshot,
    advise_workload_fitment,
)
from app.speech_provider_catalog import (
    AvailableSpeechProvider,
)


RECOMMENDATION_STATUSES = frozenset(
    {
        "not_configured",
        "deployment_unspecified",
        "remote_not_evaluated",
        "local_profile_unavailable",
        "fitment_available",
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


@dataclass(frozen=True)
class SystemFitmentRecommendation:
    """
    One advisory System Setup recommendation.

    A recommendation reports facts and provider-characterized comparisons.
    It never chooses an execution mode or authorizes resource mutation.
    """

    component_id: str
    title: str
    status: str
    message: str
    fitment_results: tuple[
        FitmentResult,
        ...,
    ] = ()
    notes: tuple[
        str,
        ...,
    ] = ()

    def __post_init__(
        self,
    ):
        for field_name in (
            "component_id",
            "title",
            "status",
            "message",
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

        if (
            self.status
            not in RECOMMENDATION_STATUSES
        ):
            raise ValueError(
                "Unsupported recommendation status"
            )

        try:
            results = tuple(
                self.fitment_results
            )
        except TypeError as exc:
            raise TypeError(
                "fitment_results must "
                "be iterable"
            ) from exc

        for result in results:
            if not isinstance(
                result,
                FitmentResult,
            ):
                raise TypeError(
                    "fitment_results must contain "
                    "only FitmentResult values"
                )

        object.__setattr__(
            self,
            "fitment_results",
            results,
        )

        if isinstance(
            self.notes,
            (
                str,
                bytes,
            ),
        ):
            raise TypeError(
                "notes must be an iterable "
                "of strings"
            )

        try:
            notes = tuple(
                _required_text(
                    note,
                    field_name="note",
                )
                for note in self.notes
            )
        except TypeError as exc:
            raise TypeError(
                "notes must be an iterable "
                "of strings"
            ) from exc

        object.__setattr__(
            self,
            "notes",
            notes,
        )


def _selected_model_summary(
    settings,
):
    values = []

    creator = getattr(
        settings,
        "creator_model",
        None,
    )

    chat = getattr(
        settings,
        "chat_model",
        None,
    )

    if creator is not None:
        values.append(
            "Creator: "
            + creator.model_key
        )

    if chat is not None:
        values.append(
            "Chat: "
            + chat.model_key
        )

    if not values:
        return ""

    return (
        " Selected models: "
        + "; ".join(
            values
        )
        + "."
    )


def _model_recommendation(
    settings,
):
    selection = getattr(
        settings,
        "model_provider",
        None,
    )

    if selection is None:
        return SystemFitmentRecommendation(
            component_id="model_provider",
            title="Model server",
            status="not_configured",
            message=(
                "No model server is configured."
            ),
        )

    if selection.deployment is None:
        return SystemFitmentRecommendation(
            component_id="model_provider",
            title="Model server",
            status=(
                "deployment_unspecified"
            ),
            message=(
                "Choose whether the model server "
                "runs on this machine or another "
                "machine before local fitment is "
                "evaluated."
                + _selected_model_summary(
                    settings
                )
            ),
        )

    if selection.deployment == "remote":
        return SystemFitmentRecommendation(
            component_id="model_provider",
            title="Model server",
            status="remote_not_evaluated",
            message=(
                "The model server is declared "
                "remote, so local RAM and VRAM "
                "are not evaluated for its "
                "Creator or Chat models."
                + _selected_model_summary(
                    settings
                )
            ),
        )

    return SystemFitmentRecommendation(
        component_id="model_provider",
        title="Model server",
        status="local_profile_unavailable",
        message=(
            "The model server is declared local. "
            "Model-specific memory fitment is not "
            "yet characterized, so Companion AI "
            "will not guess from model file size "
            "or inspect loaded model processes."
            + _selected_model_summary(
                settings
            )
        ),
    )


def _provider_by_id(
    providers,
    provider_id,
):
    matches = tuple(
        provider
        for provider in providers
        if (
            provider.provider_id
            == provider_id
        )
    )

    if len(matches) > 1:
        raise ValueError(
            "Speech provider catalog contains "
            "duplicate provider_id values"
        )

    if not matches:
        return None

    return matches[0]


def _speech_recommendation(
    settings,
    hardware,
    providers,
):
    selection = getattr(
        settings,
        "speech_provider",
        None,
    )

    if selection is None:
        return SystemFitmentRecommendation(
            component_id="speech_provider",
            title="Speech provider",
            status="not_configured",
            message=(
                "No speech provider is configured."
            ),
        )

    if selection.deployment is None:
        return SystemFitmentRecommendation(
            component_id="speech_provider",
            title="Speech provider",
            status=(
                "deployment_unspecified"
            ),
            message=(
                "Choose whether the speech "
                "provider runs on this machine "
                "or another machine before local "
                "fitment is evaluated."
            ),
        )

    if selection.deployment == "remote":
        return SystemFitmentRecommendation(
            component_id="speech_provider",
            title="Speech provider",
            status="remote_not_evaluated",
            message=(
                "The speech provider is declared "
                "remote, so local RAM and VRAM "
                "are not evaluated for it."
            ),
        )

    descriptor = _provider_by_id(
        providers,
        selection.provider_id,
    )

    if (
        descriptor is None
        or descriptor.runtime_fitment
        is None
    ):
        notes = (
            descriptor.advisory_notes
            if descriptor is not None
            else ()
        )

        return SystemFitmentRecommendation(
            component_id="speech_provider",
            title="Speech provider",
            status="local_profile_unavailable",
            message=(
                "The speech provider is declared "
                "local, but it does not publish a "
                "characterized runtime memory "
                "profile. Companion AI will not "
                "guess its fitment."
            ),
            notes=notes,
        )

    results = advise_workload_fitment(
        descriptor.runtime_fitment,
        hardware,
    )

    return SystemFitmentRecommendation(
        component_id="speech_provider",
        title="Speech provider",
        status="fitment_available",
        message=(
            "Characterized local execution modes "
            "are compared with the currently "
            "detected hardware below. These are "
            "advisory comparisons only."
        ),
        fitment_results=results,
        notes=(
            descriptor.advisory_notes
        ),
    )


def build_system_fitment_recommendations(
    settings,
    hardware,
    speech_providers,
):
    """
    Build System Setup guidance from explicit topology and local telemetry.

    Remote workloads never consume the local fitment budget. Unspecified
    topology remains unknown. No endpoint hostname heuristics are used.
    """

    if not isinstance(
        hardware,
        LocalHardwareSnapshot,
    ):
        raise TypeError(
            "hardware must be a "
            "LocalHardwareSnapshot"
        )

    if isinstance(
        speech_providers,
        (
            str,
            bytes,
        ),
    ):
        raise TypeError(
            "speech_providers must "
            "be iterable"
        )

    try:
        providers = tuple(
            speech_providers
        )
    except TypeError as exc:
        raise TypeError(
            "speech_providers must "
            "be iterable"
        ) from exc

    for provider in providers:
        if not isinstance(
            provider,
            AvailableSpeechProvider,
        ):
            raise TypeError(
                "speech_providers must contain "
                "AvailableSpeechProvider values"
            )

    return (
        _model_recommendation(
            settings
        ),
        _speech_recommendation(
            settings,
            hardware,
            providers,
        ),
    )
