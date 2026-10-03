from dataclasses import dataclass

from app.model_catalog import (
    AvailableModel,
)
from app.model_workload_estimator import (
    ModelWorkloadEstimate,
    ModelWorkloadEstimator,
)
from app.resource_fitment import (
    ACCELERATOR_MEMORY,
    FitmentResult,
    LocalHardwareSnapshot,
    WorkloadFitmentMode,
    WorkloadFitmentRequirement,
    advise_workload_fitment,
)
from app.speech_provider_catalog import (
    AvailableSpeechProvider,
)
from app.speech_workload_state import (
    NOT_RESIDENT,
    RESIDENT,
    UNKNOWN as SPEECH_RESIDENCY_UNKNOWN,
    SpeechWorkloadState,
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


def _selected_model_workloads(
    settings,
):
    """
    Group exact-equal Creator and Chat selections into logical workloads.

    Exact ModelSelection equality includes provider, endpoint, model key,
    instance identifier, and provider-owned load configuration.
    """

    groups = []

    for role, field_name in (
        (
            "Creator",
            "creator_model",
        ),
        (
            "Chat",
            "chat_model",
        ),
    ):
        selection = getattr(
            settings,
            field_name,
            None,
        )

        if selection is None:
            continue

        existing = None

        for group in groups:
            if (
                group[
                    "selection"
                ]
                == selection
            ):
                existing = group
                break

        if existing is None:
            groups.append(
                {
                    "roles": [
                        role,
                    ],
                    "selection": (
                        selection
                    ),
                }
            )

            continue

        existing[
            "roles"
        ].append(
            role
        )

    return tuple(
        (
            tuple(
                group[
                    "roles"
                ]
            ),
            group[
                "selection"
            ],
        )
        for group
        in groups
    )


def _model_role_label(
    roles,
):
    if roles == (
        "Creator",
        "Chat",
    ):
        return "Creator and Chat"

    return " and ".join(
        roles
    )


def _model_workload_id(
    roles,
    selection,
):
    role_id = "-".join(
        role.casefold()
        for role
        in roles
    )

    return (
        "model:"
        + role_id
        + ":"
        + selection.model_key
    )


def _validate_discovered_models(
    discovered_models,
):
    if discovered_models is None:
        return None

    if isinstance(
        discovered_models,
        (
            str,
            bytes,
        ),
    ):
        raise TypeError(
            "discovered_models must "
            "be iterable"
        )

    try:
        models = tuple(
            discovered_models
        )
    except TypeError as exc:
        raise TypeError(
            "discovered_models must "
            "be iterable"
        ) from exc

    for model in models:
        if not isinstance(
            model,
            AvailableModel,
        ):
            raise TypeError(
                "discovered_models must contain "
                "only AvailableModel values"
            )

    return models


def _matching_discovered_models(
    models,
    selection,
):
    return tuple(
        model
        for model
        in models
        if (
            model.provider_id
            == selection.provider_id
            and model.endpoint_url
            == selection.endpoint_url
            and model.model_key
            == selection.model_key
        )
    )


def _selection_is_provably_resident(
    selection,
    model,
):
    """
    Require complete saved/discovered identity before calling a workload
    resident.

    A model-key match alone is deliberately insufficient. Discovery state
    also does not imply process ownership.
    """

    return (
        model.loaded_instance_count
        == 1
        and selection.instance_identifier
        is not None
        and model.loaded_instance_identifier
        is not None
        and selection.instance_identifier
        == model.loaded_instance_identifier
        and selection.load_config
        is not None
        and model.loaded_load_config
        is not None
        and selection.load_config
        == model.loaded_load_config
    )


def _estimate_matches_selection(
    estimate,
    selection,
):
    return (
        estimate.provider_id
        == selection.provider_id
        and estimate.endpoint_url
        == selection.endpoint_url
        and estimate.model_key
        == selection.model_key
    )


def _gib_text(
    value,
):
    return (
        f"{value / (1024 ** 3):.2f} GiB"
    )


def _model_recommendation(
    settings,
    hardware,
    *,
    discovered_models=None,
    model_workload_estimator=None,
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

    workloads = (
        _selected_model_workloads(
            settings
        )
    )

    if not workloads:
        return SystemFitmentRecommendation(
            component_id="model_provider",
            title="Model server",
            status="fitment_available",
            message=(
                "The model server is declared "
                "local, but no Creator or Chat "
                "model workload is selected."
            ),
            notes=(
                (
                    "No model memory demand is "
                    "added until a model is "
                    "selected."
                ),
            ),
        )

    if (
        discovered_models is None
        or model_workload_estimator
        is None
    ):
        return SystemFitmentRecommendation(
            component_id="model_provider",
            title="Model server",
            status="local_profile_unavailable",
            message=(
                "The model server is declared local. "
                "Provider-owned model discovery or "
                "resource estimation is unavailable, "
                "so Companion AI will not guess from "
                "model file size, parameter count, "
                "or loaded process state."
                + _selected_model_summary(
                    settings
                )
            ),
        )

    models = _validate_discovered_models(
        discovered_models
    )

    if not isinstance(
        model_workload_estimator,
        ModelWorkloadEstimator,
    ):
        raise TypeError(
            "model_workload_estimator must "
            "implement ModelWorkloadEstimator"
        )

    results = []
    notes = []

    for roles, model_selection in workloads:
        role_label = (
            _model_role_label(
                roles
            )
        )

        label = (
            role_label
            + ": "
            + model_selection.model_key
        )

        matches = (
            _matching_discovered_models(
                models,
                model_selection,
            )
        )

        if len(matches) == 0:
            notes.append(
                label
                + " could not be matched to "
                "provider discovery, so its "
                "memory fitment was not guessed."
            )

            continue

        if len(matches) > 1:
            notes.append(
                label
                + " matched multiple provider "
                "discovery entries, so Companion "
                "AI will not guess which workload "
                "identity should be evaluated."
            )

            continue

        model = matches[0]

        if (
            model.loaded_instance_count
            > 0
        ):
            if (
                _selection_is_provably_resident(
                    model_selection,
                    model,
                )
            ):
                notes.append(
                    label
                    + " is already resident as "
                    "the exact saved provider "
                    "instance/configuration. Its "
                    "memory footprint is already "
                    "reflected in current hardware "
                    "usage and is not charged "
                    "against free VRAM again."
                )

                continue

            if (
                model.loaded_instance_count
                == 1
            ):
                notes.append(
                    label
                    + " has one loaded provider "
                    "instance, but the saved "
                    "instance/configuration does "
                    "not exactly prove that it is "
                    "the selected resident "
                    "workload. Current free VRAM "
                    "may already include some or "
                    "all of its footprint, so no "
                    "additional-headroom "
                    "classification is made."
                )

                continue

            notes.append(
                label
                + " has multiple loaded provider "
                "instances. Companion AI will not "
                "guess which instance corresponds "
                "to the saved selection, so no "
                "additional-headroom "
                "classification is made."
            )

            continue

        try:
            estimate = (
                model_workload_estimator
                .estimate(
                    model_selection
                )
            )
        except (
            TypeError,
            ValueError,
            RuntimeError,
        ) as exc:
            notes.append(
                label
                + " could not be characterized "
                "by the provider estimator: "
                + str(
                    exc
                )
            )

            continue

        if not isinstance(
            estimate,
            ModelWorkloadEstimate,
        ):
            notes.append(
                label
                + " returned an invalid provider "
                "workload estimate, so its "
                "fitment was not guessed."
            )

            continue

        if not _estimate_matches_selection(
            estimate,
            model_selection,
        ):
            notes.append(
                label
                + " returned a provider estimate "
                "for a different workload "
                "identity, so it was ignored."
            )

            continue

        notes.append(
            label
            + " is not currently loaded. Its "
            "provider estimate is therefore "
            "treated as additional accelerator "
            "demand against current free "
            "headroom."
        )

        notes.append(
            label
            + " provider-reported total memory "
            "estimate is "
            + _gib_text(
                estimate
                .estimated_total_memory_bytes
            )
            + ". This value is informational; "
            "Companion AI does not infer host RAM "
            "usage by subtracting accelerator "
            "memory."
        )

        if (
            estimate.confidence
            is not None
        ):
            notes.append(
                label
                + " provider estimate confidence: "
                + estimate.confidence
                + "."
            )

        accelerator_bytes = (
            estimate
            .estimated_accelerator_memory_bytes
        )

        if accelerator_bytes == 0:
            notes.append(
                label
                + " reports no accelerator memory "
                "requirement, so no accelerator "
                "headroom classification is "
                "needed."
            )

            continue

        requirement = (
            WorkloadFitmentRequirement(
                workload_id=(
                    _model_workload_id(
                        roles,
                        model_selection,
                    )
                ),
                modes=(
                    WorkloadFitmentMode(
                        mode_id=(
                            "provider_estimated_"
                            "accelerator"
                        ),
                        resource_kind=(
                            ACCELERATOR_MEMORY
                        ),
                        required_memory_bytes=(
                            accelerator_bytes
                        ),
                        safety_margin_bytes=0,
                    ),
                ),
            )
        )

        results.extend(
            advise_workload_fitment(
                requirement,
                hardware,
            )
        )

    return SystemFitmentRecommendation(
        component_id="model_provider",
        title="Model server",
        status="fitment_available",
        message=(
            "Selected local model workloads were "
            "evaluated using provider-owned "
            "discovery and resource estimates. "
            "Fitment rows apply only to workloads "
            "that would add new accelerator "
            "demand; resident or uncertain loaded "
            "state is reported separately and is "
            "never double-counted against current "
            "free VRAM."
        ),
        fitment_results=tuple(
            results
        ),
        notes=tuple(
            notes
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
    *,
    workload_state=None,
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

    if (
        workload_state is not None
        and not isinstance(
            workload_state,
            SpeechWorkloadState,
        )
    ):
        raise TypeError(
            "speech workload state must be a "
            "SpeechWorkloadState or None"
        )

    notes = list(
        descriptor.advisory_notes
    )

    if workload_state is None:
        notes.append(
            "Speech workload residency could "
            "not be verified."
        )

        return SystemFitmentRecommendation(
            component_id="speech_provider",
            title="Speech provider",
            status="fitment_available",
            message=(
                "The speech provider publishes a "
                "characterized local runtime "
                "profile, but current residency "
                "is unknown. Companion AI will "
                "not compare the full profile "
                "with current free memory because "
                "that could double-count an "
                "already-resident workload."
            ),
            notes=tuple(
                dict.fromkeys(
                    notes
                )
            ),
        )

    notes.extend(
        workload_state.notes
    )

    if (
        workload_state.workload_id
        != descriptor.runtime_fitment.workload_id
    ):
        notes.append(
            "Provider workload state identity "
            "does not match the characterized "
            "speech runtime workload."
        )

        return SystemFitmentRecommendation(
            component_id="speech_provider",
            title="Speech provider",
            status="fitment_available",
            message=(
                "The speech provider publishes a "
                "characterized local runtime "
                "profile, but its current "
                "residency could not be matched "
                "to that workload. Companion AI "
                "will not guess current-memory "
                "fitment."
            ),
            notes=tuple(
                dict.fromkeys(
                    notes
                )
            ),
        )

    if (
        workload_state.residency
        == RESIDENT
    ):
        if (
            workload_state.resource_id
            is None
        ):
            notes.append(
                "The resident workload's exact "
                "compute-resource placement is "
                "not known, so no per-resource "
                "co-residency claim is made."
            )
        else:
            notes.append(
                "Provider state reports resident "
                "resource "
                f"{workload_state.resource_id}."
            )

        return SystemFitmentRecommendation(
            component_id="speech_provider",
            title="Speech provider",
            status="fitment_available",
            message=(
                "Provider state reports the "
                "characterized local speech "
                "workload is already resident. "
                "Its existing memory use is "
                "already reflected in current "
                "host telemetry, so Companion AI "
                "does not add the full runtime "
                "profile to current free memory "
                "again."
            ),
            notes=tuple(
                dict.fromkeys(
                    notes
                )
            ),
        )

    if (
        workload_state.residency
        == SPEECH_RESIDENCY_UNKNOWN
    ):
        return SystemFitmentRecommendation(
            component_id="speech_provider",
            title="Speech provider",
            status="fitment_available",
            message=(
                "The speech provider publishes a "
                "characterized local runtime "
                "profile, but current residency "
                "is unknown. Companion AI will "
                "not compare the full profile "
                "with current free memory because "
                "that could double-count an "
                "already-resident workload."
            ),
            notes=tuple(
                dict.fromkeys(
                    notes
                )
            ),
        )

    if (
        workload_state.residency
        != NOT_RESIDENT
    ):
        raise ValueError(
            "Unsupported speech workload "
            "residency state"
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
            "Provider state reports the "
            "characterized local speech workload "
            "is not currently resident. Its "
            "execution modes are therefore "
            "compared with currently available "
            "hardware as additional demand. "
            "These comparisons are advisory only."
        ),
        fitment_results=results,
        notes=tuple(
            dict.fromkeys(
                notes
            )
        ),
    )



def build_system_fitment_recommendations(
    settings,
    hardware,
    speech_providers,
    *,
    discovered_models=None,
    model_workload_estimator=None,
    speech_workload_state=None,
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
            settings,
            hardware,
            discovered_models=(
                discovered_models
            ),
            model_workload_estimator=(
                model_workload_estimator
            ),
        ),
        _speech_recommendation(
            settings,
            hardware,
            providers,
            workload_state=(
                speech_workload_state
            ),
        ),
    )
