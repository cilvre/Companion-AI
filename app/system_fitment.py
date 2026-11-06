from dataclasses import dataclass

from app.concurrent_fitment import (
    compose_concurrent_fitment,
)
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


_MODEL_RESIDENT = "resident"
_MODEL_HYPOTHETICAL = "hypothetical"
_MODEL_UNCERTAIN = "uncertain"
_MODEL_NO_ACCELERATOR_DEMAND = (
    "no_accelerator_demand"
)


@dataclass(frozen=True)
class _ModelSelectionAssessment:
    outcome: str
    messages: tuple[str, ...]
    estimate: ModelWorkloadEstimate | None = None


def _assess_model_selection_uncached(
    selection,
    models,
    model_workload_estimator,
):
    matches = (
        _matching_discovered_models(
            models,
            selection,
        )
    )

    if len(matches) == 0:
        return _ModelSelectionAssessment(
            outcome=_MODEL_UNCERTAIN,
            messages=(
                (
                    "could not be matched to "
                    "provider discovery, so its "
                    "memory fitment was not guessed."
                ),
            ),
        )

    if len(matches) > 1:
        return _ModelSelectionAssessment(
            outcome=_MODEL_UNCERTAIN,
            messages=(
                (
                    "matched multiple provider "
                    "discovery entries, so Companion "
                    "AI will not guess which workload "
                    "identity should be evaluated."
                ),
            ),
        )

    model = matches[0]

    if (
        model.loaded_instance_count
        > 0
    ):
        if (
            _selection_is_provably_resident(
                selection,
                model,
            )
        ):
            return _ModelSelectionAssessment(
                outcome=_MODEL_RESIDENT,
                messages=(
                    (
                        "is already resident as "
                        "the exact saved provider "
                        "instance/configuration. Its "
                        "memory footprint is already "
                        "reflected in current hardware "
                        "usage and is not charged "
                        "against free VRAM again."
                    ),
                ),
            )

        if (
            model.loaded_instance_count
            == 1
        ):
            return _ModelSelectionAssessment(
                outcome=_MODEL_UNCERTAIN,
                messages=(
                    (
                        "has one loaded provider "
                        "instance, but the saved "
                        "instance/configuration does "
                        "not exactly prove that it is "
                        "the selected resident "
                        "workload. Current free VRAM "
                        "may already include some or "
                        "all of its footprint, so no "
                        "additional-headroom "
                        "classification is made."
                    ),
                ),
            )

        return _ModelSelectionAssessment(
            outcome=_MODEL_UNCERTAIN,
            messages=(
                (
                    "has multiple loaded provider "
                    "instances. Companion AI will not "
                    "guess which instance corresponds "
                    "to the saved selection, so no "
                    "additional-headroom "
                    "classification is made."
                ),
            ),
        )

    try:
        estimate = (
            model_workload_estimator
            .estimate(
                selection
            )
        )
    except (
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
        return _ModelSelectionAssessment(
            outcome=_MODEL_UNCERTAIN,
            messages=(
                (
                    "could not be characterized "
                    "by the provider estimator: "
                    + str(
                        exc
                    )
                ),
            ),
        )

    if not isinstance(
        estimate,
        ModelWorkloadEstimate,
    ):
        return _ModelSelectionAssessment(
            outcome=_MODEL_UNCERTAIN,
            messages=(
                (
                    "returned an invalid provider "
                    "workload estimate, so its "
                    "fitment was not guessed."
                ),
            ),
        )

    if not _estimate_matches_selection(
        estimate,
        selection,
    ):
        return _ModelSelectionAssessment(
            outcome=_MODEL_UNCERTAIN,
            messages=(
                (
                    "returned a provider estimate "
                    "for a different workload "
                    "identity, so it was ignored."
                ),
            ),
        )

    messages = [
        (
            "is not currently loaded. Its "
            "provider estimate is therefore "
            "treated as additional accelerator "
            "demand against current free "
            "headroom."
        ),
        (
            "provider-reported total memory "
            "estimate is "
            + _gib_text(
                estimate
                .estimated_total_memory_bytes
            )
            + ". This value is informational; "
            "Companion AI does not infer host RAM "
            "usage by subtracting accelerator "
            "memory."
        ),
    ]

    if (
        estimate.confidence
        is not None
    ):
        messages.append(
            (
                "provider estimate confidence: "
                + estimate.confidence
                + "."
            )
        )

    if (
        estimate
        .estimated_accelerator_memory_bytes
        == 0
    ):
        messages.append(
            (
                "reports no accelerator memory "
                "requirement, so no accelerator "
                "headroom classification is "
                "needed."
            )
        )

        return _ModelSelectionAssessment(
            outcome=(
                _MODEL_NO_ACCELERATOR_DEMAND
            ),
            messages=tuple(
                messages
            ),
            estimate=estimate,
        )

    return _ModelSelectionAssessment(
        outcome=_MODEL_HYPOTHETICAL,
        messages=tuple(
            messages
        ),
        estimate=estimate,
    )


def _assess_model_selection(
    selection,
    models,
    model_workload_estimator,
    *,
    cache=None,
):
    if cache is not None:
        for (
            cached_selection,
            cached_assessment,
        ) in cache:
            if (
                cached_selection
                == selection
            ):
                return (
                    cached_assessment
                )

    assessment = (
        _assess_model_selection_uncached(
            selection,
            models,
            model_workload_estimator,
        )
    )

    if cache is not None:
        cache.append(
            (
                selection,
                assessment,
            )
        )

    return assessment


def _model_requirement_from_assessment(
    roles,
    selection,
    assessment,
):
    if (
        assessment.outcome
        != _MODEL_HYPOTHETICAL
    ):
        return None

    estimate = (
        assessment.estimate
    )

    if estimate is None:
        raise RuntimeError(
            "Hypothetical model assessment "
            "requires an estimate"
        )

    return WorkloadFitmentRequirement(
        workload_id=(
            _model_workload_id(
                roles,
                selection,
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
                    estimate
                    .estimated_accelerator_memory_bytes
                ),
                safety_margin_bytes=0,
            ),
        ),
    )


def _vision_projector_notes(
    workloads,
    models,
):
    """
    GAP 4: advisory note when a selected model's vision projector is active.

    The mmproj-crash class: a loaded multimodal projector adds a fixed GPU
    allocation (measured ~861 MiB on Qwen3.5/3.6 GGUFs) that crashes or
    squeezes the load on 8 GB cards. Instead of carrying launch-flag
    folklore, the app checks the provider's live discovery state: a
    matched model reporting vision capability means the projector is
    loaded and its footprint is already charged against current usage.
    """

    notes = []

    if not models:
        return notes

    seen = set()

    for roles, model_selection in workloads:
        matches = (
            _matching_discovered_models(
                models,
                model_selection,
            )
        )

        if len(matches) != 1:
            continue

        model = matches[0]

        if not model.vision:
            continue

        if model.model_key in seen:
            continue

        seen.add(
            model.model_key
        )

        notes.append(
            (
                _model_role_label(
                    roles
                )
                + ": "
                + model.model_key
                + " has its vision projector active "
                "(provider reports vision capability). "
                "The projector adds a fixed GPU "
                "allocation that can crash or squeeze "
                "the load on small cards; if this "
                "model is used for text-only chat, "
                "disable the vision/mmproj adapter on "
                "the provider."
            )
        )

    return notes


def _model_recommendation(
    settings,
    hardware,
    *,
    discovered_models=None,
    model_workload_estimator=None,
    model_assessment_cache=None,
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

        assessment = (
            _assess_model_selection(
                model_selection,
                models,
                model_workload_estimator,
                cache=(
                    model_assessment_cache
                ),
            )
        )

        notes.extend(
            label
            + " "
            + message
            for message
            in assessment.messages
        )

        requirement = (
            _model_requirement_from_assessment(
                roles,
                model_selection,
                assessment,
            )
        )

        if requirement is None:
            continue

        results.extend(
            advise_workload_fitment(
                requirement,
                hardware,
            )
        )

    notes.extend(
        _vision_projector_notes(
            workloads,
            models,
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



def _resident_resource_telemetry_status(
    workload_state,
    hardware,
):
    """
    Relate provider-proven resident placement to measured host telemetry.

    Residency and telemetry coverage are separate facts. A resident workload
    remains resident even when its exact resource is unknown or its resource
    is outside the current accelerator-memory snapshot.
    """

    resource_id = (
        workload_state.resource_id
    )

    if resource_id is None:
        return (
            "placement_unknown",
            None,
        )

    resource = next(
        (
            candidate
            for candidate
            in hardware.accelerators
            if (
                candidate.resource_id
                == resource_id
            )
        ),
        None,
    )

    if resource is None:
        return (
            "resource_unmeasured",
            None,
        )

    return (
        "resource_measured",
        resource,
    )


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
        (
            placement_status,
            placement_resource,
        ) = (
            _resident_resource_telemetry_status(
                workload_state,
                hardware,
            )
        )

        if (
            placement_status
            == "placement_unknown"
        ):
            notes.append(
                "The resident workload's exact "
                "compute-resource placement is "
                "not known, so no per-resource "
                "telemetry claim is made."
            )

            message = (
                "Provider state reports the "
                "characterized local speech "
                "workload is already resident. "
                "Exact compute-resource placement "
                "is unknown, so Companion AI "
                "makes no per-resource telemetry "
                "claim and does not add the full "
                "runtime profile as new demand."
            )

        elif (
            placement_status
            == "resource_measured"
        ):
            notes.append(
                "Provider state reports resident "
                "resource "
                f"{workload_state.resource_id} "
                f"({placement_resource.display_name}); "
                "current accelerator-memory "
                "telemetry includes that resource."
            )

            message = (
                "Provider state reports the "
                "characterized local speech "
                "workload is already resident. "
                "Its reported compute resource "
                "is included in current "
                "accelerator-memory telemetry, so "
                "Companion AI does not add the "
                "full runtime profile to current "
                "free memory again."
            )

        else:
            notes.append(
                "Provider state reports resident "
                "resource "
                f"{workload_state.resource_id}, "
                "but that resource is not "
                "represented in current "
                "accelerator-memory telemetry. "
                "No per-resource telemetry claim "
                "is made."
            )

            message = (
                "Provider state reports the "
                "characterized local speech "
                "workload is already resident. "
                "Its reported compute resource "
                "is not represented in current "
                "accelerator-memory telemetry, so "
                "Companion AI makes no "
                "per-resource telemetry claim "
                "and does not add the full "
                "runtime profile as new demand."
            )

        return SystemFitmentRecommendation(
            component_id="speech_provider",
            title="Speech provider",
            status="fitment_available",
            message=message,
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



def _companion_runtime_recommendation(
    settings,
    hardware,
    providers,
    *,
    discovered_models=None,
    model_workload_estimator=None,
    speech_workload_state=None,
    model_assessment_cache=None,
):
    chat_selection = getattr(
        settings,
        "chat_model",
        None,
    )

    speech_selection = getattr(
        settings,
        "speech_provider",
        None,
    )

    if (
        chat_selection is None
        and speech_selection is None
    ):
        return SystemFitmentRecommendation(
            component_id=(
                "companion_runtime"
            ),
            title="Companion runtime",
            status="not_configured",
            message=(
                "No Chat or speech runtime "
                "workload is configured."
            ),
            notes=(
                (
                    "Creator is not part of the "
                    "companion runtime phase."
                ),
            ),
        )

    notes = [
        (
            "Companion runtime includes Chat "
            "and Speech only. Creator is not "
            "part of this phase."
        ),
    ]

    requirements = []
    uncertain = []
    unspecified = []
    has_local = False
    has_remote = False

    if chat_selection is not None:
        model_provider = getattr(
            settings,
            "model_provider",
            None,
        )

        if (
            model_provider is None
            or model_provider.deployment
            is None
        ):
            unspecified.append(
                "Chat"
            )

        elif (
            model_provider.deployment
            == "remote"
        ):
            has_remote = True

            notes.append(
                "Chat is declared remote and "
                "adds no local runtime demand."
            )

        else:
            has_local = True

            if (
                discovered_models is None
                or model_workload_estimator
                is None
            ):
                uncertain.append(
                    "Chat"
                )

                notes.append(
                    "Chat local residency or "
                    "provider resource estimation "
                    "is unavailable."
                )

            else:
                models = (
                    _validate_discovered_models(
                        discovered_models
                    )
                )

                if not isinstance(
                    model_workload_estimator,
                    ModelWorkloadEstimator,
                ):
                    raise TypeError(
                        "model_workload_estimator "
                        "must implement "
                        "ModelWorkloadEstimator"
                    )

                assessment = (
                    _assess_model_selection(
                        chat_selection,
                        models,
                        model_workload_estimator,
                        cache=(
                            model_assessment_cache
                        ),
                    )
                )

                label = (
                    "Chat: "
                    + chat_selection.model_key
                )

                notes.extend(
                    label
                    + " "
                    + message
                    for message
                    in assessment.messages
                )

                if (
                    assessment.outcome
                    == _MODEL_UNCERTAIN
                ):
                    uncertain.append(
                        "Chat"
                    )

                else:
                    requirement = (
                        _model_requirement_from_assessment(
                            (
                                "Chat",
                            ),
                            chat_selection,
                            assessment,
                        )
                    )

                    if (
                        requirement
                        is not None
                    ):
                        requirements.append(
                            requirement
                        )

    if speech_selection is not None:
        if (
            speech_selection.deployment
            is None
        ):
            unspecified.append(
                "Speech"
            )

        elif (
            speech_selection.deployment
            == "remote"
        ):
            has_remote = True

            notes.append(
                "Speech is declared remote and "
                "adds no local runtime demand."
            )

        else:
            has_local = True

            descriptor = _provider_by_id(
                providers,
                speech_selection.provider_id,
            )

            if (
                descriptor is None
                or descriptor.runtime_fitment
                is None
            ):
                uncertain.append(
                    "Speech"
                )

                notes.append(
                    "Speech does not publish a "
                    "characterized local runtime "
                    "memory profile."
                )

            elif (
                speech_workload_state
                is None
            ):
                uncertain.append(
                    "Speech"
                )

                notes.append(
                    "Speech workload residency "
                    "could not be verified."
                )

            elif not isinstance(
                speech_workload_state,
                SpeechWorkloadState,
            ):
                raise TypeError(
                    "speech workload state must "
                    "be a SpeechWorkloadState "
                    "or None"
                )

            elif (
                speech_workload_state
                .workload_id
                != descriptor
                .runtime_fitment
                .workload_id
            ):
                uncertain.append(
                    "Speech"
                )

                notes.append(
                    "Speech workload state "
                    "identity does not match the "
                    "characterized runtime "
                    "workload."
                )

            elif (
                speech_workload_state
                .residency
                == SPEECH_RESIDENCY_UNKNOWN
            ):
                uncertain.append(
                    "Speech"
                )

                notes.extend(
                    speech_workload_state.notes
                )

            elif (
                speech_workload_state
                .residency
                == RESIDENT
            ):
                notes.extend(
                    speech_workload_state.notes
                )

                (
                    placement_status,
                    placement_resource,
                ) = (
                    _resident_resource_telemetry_status(
                        speech_workload_state,
                        hardware,
                    )
                )

                if (
                    placement_status
                    == "placement_unknown"
                ):
                    notes.append(
                        "Speech is resident, but "
                        "its exact compute-resource "
                        "placement is unknown. No "
                        "per-resource telemetry "
                        "claim is made."
                    )

                elif (
                    placement_status
                    == "resource_measured"
                ):
                    notes.append(
                        "Speech is resident on "
                        "measured resource "
                        f"{speech_workload_state.resource_id} "
                        f"({placement_resource.display_name}); "
                        "current accelerator-memory "
                        "telemetry includes that "
                        "resource."
                    )

                else:
                    notes.append(
                        "Speech is resident on "
                        "resource "
                        f"{speech_workload_state.resource_id}, "
                        "but that resource is not "
                        "represented in current "
                        "accelerator-memory telemetry. "
                        "No per-resource telemetry "
                        "claim is made."
                    )

                notes.append(
                    "Speech is already resident, "
                    "so its current memory use is "
                    "not added to free-memory "
                    "demand again."
                )

            elif (
                speech_workload_state
                .residency
                == NOT_RESIDENT
            ):
                notes.extend(
                    speech_workload_state.notes
                )

                requirements.append(
                    descriptor.runtime_fitment
                )

                notes.append(
                    "Speech is not resident, so "
                    "its characterized runtime "
                    "profile is additional local "
                    "demand."
                )

            else:
                raise ValueError(
                    "Unsupported speech workload "
                    "residency state"
                )

    if unspecified:
        return SystemFitmentRecommendation(
            component_id=(
                "companion_runtime"
            ),
            title="Companion runtime",
            status=(
                "deployment_unspecified"
            ),
            message=(
                "Runtime fitment cannot be "
                "combined until deployment "
                "location is declared for: "
                + ", ".join(
                    unspecified
                )
                + "."
            ),
            notes=tuple(
                dict.fromkeys(
                    notes
                )
            ),
        )

    if uncertain:
        return SystemFitmentRecommendation(
            component_id=(
                "companion_runtime"
            ),
            title="Companion runtime",
            status=(
                "local_profile_unavailable"
            ),
            message=(
                "A confident combined local "
                "runtime fitment cannot be "
                "reported because workload "
                "residency or characterization "
                "is uncertain for: "
                + ", ".join(
                    uncertain
                )
                + "."
            ),
            notes=tuple(
                dict.fromkeys(
                    notes
                )
            ),
        )

    if (
        not has_local
        and has_remote
    ):
        return SystemFitmentRecommendation(
            component_id=(
                "companion_runtime"
            ),
            title="Companion runtime",
            status="remote_not_evaluated",
            message=(
                "All configured Chat and Speech "
                "runtime workloads are declared "
                "remote, so they add no local "
                "RAM or VRAM demand."
            ),
            notes=tuple(
                dict.fromkeys(
                    notes
                )
            ),
        )

    if not requirements:
        return SystemFitmentRecommendation(
            component_id=(
                "companion_runtime"
            ),
            title="Companion runtime",
            status="fitment_available",
            message=(
                "No additional characterized "
                "local memory demand is required "
                "for the configured companion "
                "runtime workloads."
            ),
            notes=tuple(
                dict.fromkeys(
                    notes
                )
            ),
        )

    composition = (
        compose_concurrent_fitment(
            "phase:companion_runtime",
            tuple(
                requirements
            ),
        )
    )

    if (
        not composition.complete
        or composition.requirement
        is None
    ):
        notes.append(
            "Some concurrent runtime mode "
            "combinations require different "
            "resource kinds or incompatible "
            "accelerator backends. Cross-resource "
            "phase composition is not guessed."
        )

        return SystemFitmentRecommendation(
            component_id=(
                "companion_runtime"
            ),
            title="Companion runtime",
            status=(
                "local_profile_unavailable"
            ),
            message=(
                "The configured local runtime "
                "workloads cannot yet be "
                "represented as one complete "
                "concurrent fitment scenario."
            ),
            notes=tuple(
                dict.fromkeys(
                    notes
                )
            ),
        )

    results = advise_workload_fitment(
        composition.requirement,
        hardware,
    )

    return SystemFitmentRecommendation(
        component_id=(
            "companion_runtime"
        ),
        title="Companion runtime",
        status="fitment_available",
        message=(
            "Additional local Chat and Speech "
            "runtime demands that may need to "
            "coexist are evaluated together. "
            "Already-resident and remote "
            "workloads are not charged again."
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

    model_assessment_cache = []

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
            model_assessment_cache=(
                model_assessment_cache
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
        _companion_runtime_recommendation(
            settings,
            hardware,
            providers,
            discovered_models=(
                discovered_models
            ),
            model_workload_estimator=(
                model_workload_estimator
            ),
            speech_workload_state=(
                speech_workload_state
            ),
            model_assessment_cache=(
                model_assessment_cache
            ),
        ),
    )
