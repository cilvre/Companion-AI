from app.application_settings import (
    ApplicationSettings,
)
from app.builtin_speech_provider_catalog import (
    BuiltinSpeechProviderCatalog,
)
from app.compute_resources import (
    ComputeResourceSnapshot,
    SystemMemorySnapshot,
)
from app.model_provider_selection import (
    ModelProviderSelection,
)
from app.model_selection import (
    ModelSelection,
)
from app.resource_fitment import (
    CAPACITY_FIT_HEADROOM_LOW,
    FITS_NOW,
    UNKNOWN,
    LocalHardwareSnapshot,
)
from app.speech_provider_selection import (
    SpeechProviderSelection,
)
from app.speech_workload_state import (
    NOT_RESIDENT,
    RESIDENT,
    SpeechWorkloadState,
)
from app.system_fitment import (
    build_system_fitment_recommendations,
)


GIB = 1024 * 1024 * 1024


def hardware(
    *,
    gpu_resource_id="nvidia:GPU-test",
    gpu_total_gib=8,
    gpu_free_gib=6,
):
    return LocalHardwareSnapshot(
        system_memory=(
            SystemMemorySnapshot(
                total_ram_bytes=(
                    32 * GIB
                ),
                available_ram_bytes=(
                    24 * GIB
                ),
            )
        ),
        accelerators=(
            ComputeResourceSnapshot(
                resource_id=(
                    gpu_resource_id
                ),
                display_name="Test GPU",
                total_vram_bytes=(
                    gpu_total_gib
                    * GIB
                ),
                used_vram_bytes=(
                    (
                        gpu_total_gib
                        - gpu_free_gib
                    )
                    * GIB
                ),
                free_vram_bytes=(
                    gpu_free_gib
                    * GIB
                ),
            ),
        ),
    )


def providers():
    return (
        BuiltinSpeechProviderCatalog()
        .list_providers()
    )


def speech_state(
    residency,
    *,
    resource_id=None,
):
    return SpeechWorkloadState(
        workload_id=(
            "speech:qwen:"
            "Qwen3-TTS-12Hz-1.7B-CustomVoice"
        ),
        residency=residency,
        resource_id=resource_id,
    )


def recommendation_for(
    values,
    component_id,
):
    return next(
        value
        for value in values
        if value.component_id
        == component_id
    )


def model_selection(
    key,
):
    return ModelSelection(
        provider_id="lmstudio",
        endpoint_url=(
            "http://models.test:1234"
        ),
        model_key=key,
    )


def test_remote_workloads_do_not_consume_local_fitment():
    settings = ApplicationSettings(
        model_provider=(
            ModelProviderSelection(
                provider_id="lmstudio",
                deployment="remote",
                endpoint_url=(
                    "http://models.test:1234"
                ),
            )
        ),
        creator_model=(
            model_selection(
                "creator-model"
            )
        ),
        chat_model=(
            model_selection(
                "chat-model"
            )
        ),
        speech_provider=(
            SpeechProviderSelection(
                provider_id="qwen",
                deployment="remote",
                endpoint_url=(
                    "http://speech.test/"
                    "api/synthesize"
                ),
            )
        ),
    )

    values = (
        build_system_fitment_recommendations(
            settings,
            hardware(),
            providers(),
        )
    )

    assert (
        recommendation_for(
            values,
            "model_provider",
        ).status
        == "remote_not_evaluated"
    )

    speech = recommendation_for(
        values,
        "speech_provider",
    )

    assert (
        speech.status
        == "remote_not_evaluated"
    )

    assert speech.fitment_results == ()


def test_unspecified_topology_is_not_inferred_from_loopback_urls():
    settings = ApplicationSettings(
        model_provider=(
            ModelProviderSelection(
                provider_id="lmstudio",
                endpoint_url=(
                    "http://127.0.0.1:1234"
                ),
            )
        ),
        speech_provider=(
            SpeechProviderSelection(
                provider_id="qwen",
                endpoint_url=(
                    "http://localhost:9000/"
                    "api/synthesize"
                ),
            )
        ),
    )

    values = (
        build_system_fitment_recommendations(
            settings,
            hardware(),
            providers(),
        )
    )

    assert all(
        value.status
        == "deployment_unspecified"
        for value in values
    )


def test_local_model_server_does_not_guess_model_memory_fit():
    settings = ApplicationSettings(
        model_provider=(
            ModelProviderSelection(
                provider_id="lmstudio",
                deployment="local",
                endpoint_url=(
                    "http://127.0.0.1:1234"
                ),
            )
        ),
        creator_model=(
            model_selection(
                "creator-model"
            )
        ),
        chat_model=(
            model_selection(
                "chat-model"
            )
        ),
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            settings,
            hardware(),
            providers(),
        ),
        "model_provider",
    )

    assert (
        value.status
        == "local_profile_unavailable"
    )

    assert (
        "will not guess"
        in value.message
    )

    assert (
        "creator-model"
        in value.message
    )

    assert (
        "chat-model"
        in value.message
    )


def test_local_qwen_gpu_profile_fits_with_current_headroom():
    settings = ApplicationSettings(
        speech_provider=(
            SpeechProviderSelection(
                provider_id="qwen",
                deployment="local",
                endpoint_url=(
                    "http://127.0.0.1:9000/"
                    "api/synthesize"
                ),
            )
        ),
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            settings,
            hardware(
                gpu_total_gib=8,
                gpu_free_gib=6,
            ),
            providers(),
            speech_workload_state=(
                speech_state(
                    NOT_RESIDENT
                )
            ),
        ),
        "speech_provider",
    )

    assert (
        value.status
        == "fitment_available"
    )

    assert len(
        value.fitment_results
    ) == 1

    assert (
        value.fitment_results[0]
        .classification
        == FITS_NOW
    )


def test_local_qwen_reports_capacity_fit_when_current_headroom_is_low():
    settings = ApplicationSettings(
        speech_provider=(
            SpeechProviderSelection(
                provider_id="qwen",
                deployment="local",
                endpoint_url=(
                    "http://127.0.0.1:9000/"
                    "api/synthesize"
                ),
            )
        ),
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            settings,
            hardware(
                gpu_total_gib=8,
                gpu_free_gib=4,
            ),
            providers(),
            speech_workload_state=(
                speech_state(
                    NOT_RESIDENT
                )
            ),
        ),
        "speech_provider",
    )

    result = value.fitment_results[0]

    assert (
        result.classification
        == CAPACITY_FIT_HEADROOM_LOW
    )

    assert (
        result.total_memory_bytes
        == 8 * GIB
    )

    assert (
        result.available_memory_bytes
        == 4 * GIB
    )

    assert any(
        "CPU"
        in note
        for note
        in value.notes
    )


def test_local_qwen_non_nvidia_fitment_remains_unknown_not_rejected():
    settings = ApplicationSettings(
        speech_provider=(
            SpeechProviderSelection(
                provider_id="qwen",
                deployment="local",
                endpoint_url=(
                    "http://127.0.0.1:9000/"
                    "api/synthesize"
                ),
            )
        ),
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            settings,
            hardware(
                gpu_resource_id="amd:GPU-test",
            ),
            providers(),
            speech_workload_state=(
                speech_state(
                    NOT_RESIDENT
                )
            ),
        ),
        "speech_provider",
    )

    assert (
        value.fitment_results[0]
        .classification
        == UNKNOWN
    )

    assert any(
        "CPU"
        in note
        for note
        in value.notes
    )


def test_local_unknown_provider_does_not_receive_guessed_profile():
    settings = ApplicationSettings(
        speech_provider=(
            SpeechProviderSelection(
                provider_id="future-provider",
                deployment="local",
                endpoint_url=(
                    "http://127.0.0.1:9500/"
                    "api/synthesize"
                ),
            )
        ),
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            settings,
            hardware(),
            providers(),
        ),
        "speech_provider",
    )

    assert (
        value.status
        == "local_profile_unavailable"
    )

    assert value.fitment_results == ()


def test_local_unloaded_model_uses_provider_estimate_as_additional_headroom():
    from app.model_catalog import (
        AvailableModel,
    )
    from app.model_workload_estimator import (
        ModelWorkloadEstimate,
    )

    calls = []

    class Estimator:
        def estimate(
            self,
            selection,
        ):
            calls.append(
                selection
            )

            return ModelWorkloadEstimate(
                provider_id=(
                    selection.provider_id
                ),
                endpoint_url=(
                    selection.endpoint_url
                ),
                model_key=(
                    selection.model_key
                ),
                provider_resource_id=(
                    "provider/model-a"
                ),
                estimated_accelerator_memory_bytes=(
                    2 * GIB
                ),
                estimated_total_memory_bytes=(
                    3 * GIB
                ),
                source="provider-estimate",
            )

    selected = ModelSelection(
        provider_id="lmstudio",
        endpoint_url=(
            "http://models.test:1234"
        ),
        model_key="model-a",
    )

    settings = ApplicationSettings(
        model_provider=(
            ModelProviderSelection(
                provider_id="lmstudio",
                deployment="local",
                endpoint_url=(
                    "http://models.test:1234"
                ),
            )
        ),
        creator_model=selected,
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            settings,
            hardware(
                gpu_total_gib=8,
                gpu_free_gib=5,
            ),
            providers(),
            discovered_models=(
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:1234"
                    ),
                    model_key="model-a",
                    display_name="Model A",
                    loaded=False,
                    loaded_instance_count=0,
                ),
            ),
            model_workload_estimator=(
                Estimator()
            ),
        ),
        "model_provider",
    )

    assert value.status == "fitment_available"

    assert len(
        value.fitment_results
    ) == 1

    result = value.fitment_results[0]

    assert (
        result.classification
        == FITS_NOW
    )

    assert (
        result.required_memory_bytes
        == 2 * GIB
    )

    assert (
        result.safety_margin_bytes
        == 0
    )

    assert calls == [
        selected,
    ]

    assert any(
        "not currently loaded"
        in note
        for note
        in value.notes
    )

    assert any(
        "informational"
        in note
        for note
        in value.notes
    )


def test_exact_equal_creator_and_chat_model_is_estimated_once():
    from app.model_catalog import (
        AvailableModel,
    )
    from app.model_workload_estimator import (
        ModelWorkloadEstimate,
    )

    calls = []

    class Estimator:
        def estimate(
            self,
            selection,
        ):
            calls.append(
                selection
            )

            return ModelWorkloadEstimate(
                provider_id=(
                    selection.provider_id
                ),
                endpoint_url=(
                    selection.endpoint_url
                ),
                model_key=(
                    selection.model_key
                ),
                provider_resource_id="model-a",
                estimated_accelerator_memory_bytes=(
                    GIB
                ),
                estimated_total_memory_bytes=(
                    2 * GIB
                ),
                source="provider-estimate",
            )

    selected = ModelSelection(
        provider_id="lmstudio",
        endpoint_url=(
            "http://models.test:1234"
        ),
        model_key="model-a",
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            ApplicationSettings(
                model_provider=(
                    ModelProviderSelection(
                        provider_id=(
                            "lmstudio"
                        ),
                        deployment="local",
                        endpoint_url=(
                            "http://models.test:1234"
                        ),
                    )
                ),
                creator_model=selected,
                chat_model=selected,
            ),
            hardware(),
            providers(),
            discovered_models=(
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:1234"
                    ),
                    model_key="model-a",
                    display_name="Model A",
                    loaded=False,
                    loaded_instance_count=0,
                ),
            ),
            model_workload_estimator=(
                Estimator()
            ),
        ),
        "model_provider",
    )

    assert len(
        calls
    ) == 1

    assert len(
        value.fitment_results
    ) == 1

    assert (
        value
        .fitment_results[0]
        .workload_id
        == "model:creator-chat:model-a"
    )

    assert any(
        note.startswith(
            "Creator and Chat: model-a"
        )
        for note
        in value.notes
    )


def test_exact_saved_loaded_identity_is_resident_and_not_double_charged():
    from app.model_catalog import (
        AvailableModel,
    )

    class Estimator:
        def estimate(
            self,
            _selection,
        ):
            raise AssertionError(
                "resident workload must not "
                "be estimated as new demand"
            )

    config = {
        "gpu": {
            "ratio": 0.625,
        },
        "contextLength": 8192,
        "flashAttention": True,
    }

    selected = ModelSelection(
        provider_id="lmstudio",
        endpoint_url=(
            "http://models.test:1234"
        ),
        model_key="model-a",
        instance_identifier="runtime-a",
        load_config=config,
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            ApplicationSettings(
                model_provider=(
                    ModelProviderSelection(
                        provider_id=(
                            "lmstudio"
                        ),
                        deployment="local",
                        endpoint_url=(
                            "http://models.test:1234"
                        ),
                    )
                ),
                creator_model=selected,
                chat_model=selected,
            ),
            hardware(
                gpu_total_gib=8,
                gpu_free_gib=1,
            ),
            providers(),
            discovered_models=(
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:1234"
                    ),
                    model_key="model-a",
                    display_name="Model A",
                    loaded=True,
                    loaded_instance_count=1,
                    loaded_instance_identifier=(
                        "runtime-a"
                    ),
                    loaded_load_config=config,
                ),
            ),
            model_workload_estimator=(
                Estimator()
            ),
        ),
        "model_provider",
    )

    assert value.status == "fitment_available"

    assert value.fitment_results == ()

    assert any(
        "already resident"
        in note
        for note
        in value.notes
    )

    assert any(
        "not charged"
        in note
        for note
        in value.notes
    )


def test_loaded_model_without_exact_saved_identity_is_not_double_charged():
    from app.model_catalog import (
        AvailableModel,
    )

    class Estimator:
        def estimate(
            self,
            _selection,
        ):
            raise AssertionError(
                "uncertain loaded workload must "
                "not be estimated as additional "
                "free-memory demand"
            )

    selected = ModelSelection(
        provider_id="lmstudio",
        endpoint_url=(
            "http://models.test:1234"
        ),
        model_key="model-a",
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            ApplicationSettings(
                model_provider=(
                    ModelProviderSelection(
                        provider_id=(
                            "lmstudio"
                        ),
                        deployment="local",
                        endpoint_url=(
                            "http://models.test:1234"
                        ),
                    )
                ),
                creator_model=selected,
            ),
            hardware(),
            providers(),
            discovered_models=(
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:1234"
                    ),
                    model_key="model-a",
                    display_name="Model A",
                    loaded=True,
                    loaded_instance_count=1,
                    loaded_instance_identifier=(
                        "runtime-a"
                    ),
                    loaded_load_config={
                        "contextLength": 8192,
                    },
                ),
            ),
            model_workload_estimator=(
                Estimator()
            ),
        ),
        "model_provider",
    )

    assert value.fitment_results == ()

    assert any(
        "does not exactly prove"
        in note
        for note
        in value.notes
    )

    assert any(
        "no additional-headroom"
        in note
        for note
        in value.notes
    )


def test_multiple_loaded_instances_remain_identity_uncertain():
    from app.model_catalog import (
        AvailableModel,
    )

    class Estimator:
        def estimate(
            self,
            _selection,
        ):
            raise AssertionError(
                "ambiguous loaded instances must "
                "not be estimated as new demand"
            )

    selected = ModelSelection(
        provider_id="lmstudio",
        endpoint_url=(
            "http://models.test:1234"
        ),
        model_key="model-a",
        instance_identifier="runtime-a",
        load_config={
            "contextLength": 8192,
        },
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            ApplicationSettings(
                model_provider=(
                    ModelProviderSelection(
                        provider_id=(
                            "lmstudio"
                        ),
                        deployment="local",
                        endpoint_url=(
                            "http://models.test:1234"
                        ),
                    )
                ),
                creator_model=selected,
            ),
            hardware(),
            providers(),
            discovered_models=(
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:1234"
                    ),
                    model_key="model-a",
                    display_name="Model A",
                    loaded=True,
                    loaded_instance_count=2,
                ),
            ),
            model_workload_estimator=(
                Estimator()
            ),
        ),
        "model_provider",
    )

    assert value.fitment_results == ()

    assert any(
        "multiple loaded provider instances"
        in note
        for note
        in value.notes
    )


def test_provider_estimation_failure_is_reported_without_metadata_guess():
    from app.model_catalog import (
        AvailableModel,
    )

    class Estimator:
        def estimate(
            self,
            _selection,
        ):
            raise RuntimeError(
                "provider dry-run unavailable"
            )

    selected = ModelSelection(
        provider_id="lmstudio",
        endpoint_url=(
            "http://models.test:1234"
        ),
        model_key="model-a",
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            ApplicationSettings(
                model_provider=(
                    ModelProviderSelection(
                        provider_id=(
                            "lmstudio"
                        ),
                        deployment="local",
                        endpoint_url=(
                            "http://models.test:1234"
                        ),
                    )
                ),
                creator_model=selected,
            ),
            hardware(),
            providers(),
            discovered_models=(
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:1234"
                    ),
                    model_key="model-a",
                    display_name="Model A",
                    size_bytes=(
                        99 * GIB
                    ),
                    params_string="999B",
                    loaded=False,
                    loaded_instance_count=0,
                ),
            ),
            model_workload_estimator=(
                Estimator()
            ),
        ),
        "model_provider",
    )

    assert value.status == "fitment_available"

    assert value.fitment_results == ()

    assert any(
        "provider dry-run unavailable"
        in note
        for note
        in value.notes
    )


def test_remote_model_provider_does_not_consult_discovery_or_estimator():
    class Estimator:
        def estimate(
            self,
            _selection,
        ):
            raise AssertionError(
                "remote model workload must "
                "not be estimated locally"
            )

    settings = ApplicationSettings(
        model_provider=(
            ModelProviderSelection(
                provider_id="lmstudio",
                deployment="remote",
                endpoint_url=(
                    "http://models.test:1234"
                ),
            )
        ),
        creator_model=(
            model_selection(
                "creator-model"
            )
        ),
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            settings,
            hardware(),
            providers(),
            discovered_models=(
                object(),
            ),
            model_workload_estimator=(
                Estimator()
            ),
        ),
        "model_provider",
    )

    assert (
        value.status
        == "remote_not_evaluated"
    )


def test_local_model_server_without_selected_workloads_needs_no_estimator():
    value = recommendation_for(
        build_system_fitment_recommendations(
            ApplicationSettings(
                model_provider=(
                    ModelProviderSelection(
                        provider_id=(
                            "lmstudio"
                        ),
                        deployment="local",
                        endpoint_url=(
                            "http://models.test:1234"
                        ),
                    )
                ),
            ),
            hardware(),
            providers(),
        ),
        "model_provider",
    )

    assert value.status == "fitment_available"

    assert value.fitment_results == ()

    assert (
        "no Creator or Chat"
        in value.message
    )


def test_resident_local_speech_workload_is_not_double_charged():
    settings = ApplicationSettings(
        speech_provider=(
            SpeechProviderSelection(
                provider_id="qwen",
                deployment="local",
                endpoint_url=(
                    "http://127.0.0.1:9000/"
                    "api/synthesize"
                ),
            )
        ),
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            settings,
            hardware(
                gpu_total_gib=8,
                gpu_free_gib=1,
            ),
            providers(),
            speech_workload_state=(
                speech_state(
                    RESIDENT
                )
            ),
        ),
        "speech_provider",
    )

    assert (
        value.status
        == "fitment_available"
    )

    assert (
        value.fitment_results
        == ()
    )

    assert (
        "already resident"
        in value.message
    )

    assert any(
        "placement"
        in note
        for note
        in value.notes
    )



def test_resident_local_speech_measured_resource_is_identified():
    settings = ApplicationSettings(
        speech_provider=(
            SpeechProviderSelection(
                provider_id="qwen",
                deployment="local",
                endpoint_url=(
                    "http://127.0.0.1:9000/"
                    "api/synthesize"
                ),
            )
        ),
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            settings,
            hardware(),
            providers(),
            speech_workload_state=(
                speech_state(
                    RESIDENT,
                    resource_id=(
                        "nvidia:GPU-test"
                    ),
                )
            ),
        ),
        "speech_provider",
    )

    assert (
        value.fitment_results
        == ()
    )

    assert (
        "included in current "
        "accelerator-memory telemetry"
        in value.message
    )

    assert any(
        "nvidia:GPU-test"
        in note
        and "Test GPU"
        in note
        for note
        in value.notes
    )


def test_resident_local_speech_unmeasured_resource_avoids_telemetry_claim():
    settings = ApplicationSettings(
        speech_provider=(
            SpeechProviderSelection(
                provider_id="qwen",
                deployment="local",
                endpoint_url=(
                    "http://127.0.0.1:9000/"
                    "api/synthesize"
                ),
            )
        ),
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            settings,
            hardware(),
            providers(),
            speech_workload_state=(
                speech_state(
                    RESIDENT,
                    resource_id=(
                        "nvidia:GPU-other"
                    ),
                )
            ),
        ),
        "speech_provider",
    )

    assert (
        value.fitment_results
        == ()
    )

    assert (
        "not represented in current "
        "accelerator-memory telemetry"
        in value.message
    )

    assert any(
        "nvidia:GPU-other"
        in note
        and "No per-resource telemetry "
        "claim is made."
        in note
        for note
        in value.notes
    )


def test_local_speech_with_unknown_residency_is_not_charged_to_free_memory():
    settings = ApplicationSettings(
        speech_provider=(
            SpeechProviderSelection(
                provider_id="qwen",
                deployment="local",
                endpoint_url=(
                    "http://127.0.0.1:9000/"
                    "api/synthesize"
                ),
            )
        ),
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            settings,
            hardware(
                gpu_total_gib=8,
                gpu_free_gib=1,
            ),
            providers(),
        ),
        "speech_provider",
    )

    assert (
        value.status
        == "fitment_available"
    )

    assert (
        value.fitment_results
        == ()
    )

    assert (
        "residency is unknown"
        in value.message
    )

    assert any(
        "could not be verified"
        in note
        for note
        in value.notes
    )


def test_mismatched_speech_workload_state_is_not_used_for_fitment():
    settings = ApplicationSettings(
        speech_provider=(
            SpeechProviderSelection(
                provider_id="qwen",
                deployment="local",
                endpoint_url=(
                    "http://127.0.0.1:9000/"
                    "api/synthesize"
                ),
            )
        ),
    )

    state = SpeechWorkloadState(
        workload_id="speech:other",
        residency=NOT_RESIDENT,
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            settings,
            hardware(),
            providers(),
            speech_workload_state=state,
        ),
        "speech_provider",
    )

    assert (
        value.fitment_results
        == ()
    )

    assert (
        "could not be matched"
        in value.message
    )

    assert any(
        "does not match"
        in note
        for note
        in value.notes
    )


def test_companion_runtime_combines_hypothetical_chat_and_speech():
    from app.model_catalog import (
        AvailableModel,
    )
    from app.model_workload_estimator import (
        ModelWorkloadEstimate,
    )

    calls = []

    class Estimator:
        def estimate(
            self,
            selection,
        ):
            calls.append(
                selection.model_key
            )

            return ModelWorkloadEstimate(
                provider_id=(
                    selection.provider_id
                ),
                endpoint_url=(
                    selection.endpoint_url
                ),
                model_key=(
                    selection.model_key
                ),
                provider_resource_id=(
                    "chat-resource"
                ),
                estimated_accelerator_memory_bytes=(
                    2 * GIB
                ),
                estimated_total_memory_bytes=(
                    3 * GIB
                ),
                source="provider-estimate",
            )

    chat = model_selection(
        "chat-model"
    )

    settings = ApplicationSettings(
        model_provider=(
            ModelProviderSelection(
                provider_id="lmstudio",
                deployment="local",
                endpoint_url=(
                    "http://models.test:1234"
                ),
            )
        ),
        chat_model=chat,
        speech_provider=(
            SpeechProviderSelection(
                provider_id="qwen",
                deployment="local",
                endpoint_url=(
                    "http://127.0.0.1:9000/"
                    "api/synthesize"
                ),
            )
        ),
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            settings,
            hardware(
                gpu_total_gib=8,
                gpu_free_gib=6,
            ),
            providers(),
            discovered_models=(
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:1234"
                    ),
                    model_key="chat-model",
                    display_name="Chat Model",
                    loaded=False,
                    loaded_instance_count=0,
                ),
            ),
            model_workload_estimator=(
                Estimator()
            ),
            speech_workload_state=(
                speech_state(
                    NOT_RESIDENT
                )
            ),
        ),
        "companion_runtime",
    )

    assert calls == [
        "chat-model",
    ]

    assert (
        value.status
        == "fitment_available"
    )

    assert len(
        value.fitment_results
    ) == 1

    result = (
        value.fitment_results[0]
    )

    assert (
        result.workload_id
        == "phase:companion_runtime"
    )

    assert (
        result.required_memory_bytes
        == 7 * GIB
    )

    assert (
        result.safety_margin_bytes
        == 512 * 1024 * 1024
    )

    assert (
        result.classification
        == CAPACITY_FIT_HEADROOM_LOW
    )


def test_companion_runtime_does_not_double_estimate_chat():
    from app.model_catalog import (
        AvailableModel,
    )
    from app.model_workload_estimator import (
        ModelWorkloadEstimate,
    )

    calls = []

    class Estimator:
        def estimate(
            self,
            selection,
        ):
            calls.append(
                selection.model_key
            )

            return ModelWorkloadEstimate(
                provider_id=(
                    selection.provider_id
                ),
                endpoint_url=(
                    selection.endpoint_url
                ),
                model_key=(
                    selection.model_key
                ),
                provider_resource_id=(
                    "chat-resource"
                ),
                estimated_accelerator_memory_bytes=(
                    2 * GIB
                ),
                estimated_total_memory_bytes=(
                    3 * GIB
                ),
                source="provider-estimate",
            )

    chat = model_selection(
        "chat-model"
    )

    values = (
        build_system_fitment_recommendations(
            ApplicationSettings(
                model_provider=(
                    ModelProviderSelection(
                        provider_id="lmstudio",
                        deployment="local",
                        endpoint_url=(
                            "http://models.test:1234"
                        ),
                    )
                ),
                chat_model=chat,
            ),
            hardware(),
            providers(),
            discovered_models=(
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:1234"
                    ),
                    model_key="chat-model",
                    display_name="Chat Model",
                    loaded=False,
                    loaded_instance_count=0,
                ),
            ),
            model_workload_estimator=(
                Estimator()
            ),
        )
    )

    assert calls == [
        "chat-model",
    ]

    assert (
        recommendation_for(
            values,
            "model_provider",
        ).fitment_results
    )

    assert (
        recommendation_for(
            values,
            "companion_runtime",
        ).fitment_results
    )


def test_companion_runtime_unknown_speech_blocks_confident_aggregate():
    from app.model_catalog import (
        AvailableModel,
    )
    from app.model_workload_estimator import (
        ModelWorkloadEstimate,
    )

    class Estimator:
        def estimate(
            self,
            selection,
        ):
            return ModelWorkloadEstimate(
                provider_id=(
                    selection.provider_id
                ),
                endpoint_url=(
                    selection.endpoint_url
                ),
                model_key=(
                    selection.model_key
                ),
                provider_resource_id=(
                    "chat-resource"
                ),
                estimated_accelerator_memory_bytes=(
                    2 * GIB
                ),
                estimated_total_memory_bytes=(
                    3 * GIB
                ),
                source="provider-estimate",
            )

    chat = model_selection(
        "chat-model"
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            ApplicationSettings(
                model_provider=(
                    ModelProviderSelection(
                        provider_id="lmstudio",
                        deployment="local",
                        endpoint_url=(
                            "http://models.test:1234"
                        ),
                    )
                ),
                chat_model=chat,
                speech_provider=(
                    SpeechProviderSelection(
                        provider_id="qwen",
                        deployment="local",
                        endpoint_url=(
                            "http://127.0.0.1:9000/"
                            "api/synthesize"
                        ),
                    )
                ),
            ),
            hardware(),
            providers(),
            discovered_models=(
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:1234"
                    ),
                    model_key="chat-model",
                    display_name="Chat Model",
                    loaded=False,
                    loaded_instance_count=0,
                ),
            ),
            model_workload_estimator=(
                Estimator()
            ),
        ),
        "companion_runtime",
    )

    assert (
        value.status
        == "local_profile_unavailable"
    )

    assert (
        value.fitment_results
        == ()
    )

    assert (
        "Speech"
        in value.message
    )


def test_companion_runtime_resident_speech_is_not_added_again():
    from app.model_catalog import (
        AvailableModel,
    )
    from app.model_workload_estimator import (
        ModelWorkloadEstimate,
    )

    class Estimator:
        def estimate(
            self,
            selection,
        ):
            return ModelWorkloadEstimate(
                provider_id=(
                    selection.provider_id
                ),
                endpoint_url=(
                    selection.endpoint_url
                ),
                model_key=(
                    selection.model_key
                ),
                provider_resource_id=(
                    "chat-resource"
                ),
                estimated_accelerator_memory_bytes=(
                    2 * GIB
                ),
                estimated_total_memory_bytes=(
                    3 * GIB
                ),
                source="provider-estimate",
            )

    chat = model_selection(
        "chat-model"
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            ApplicationSettings(
                model_provider=(
                    ModelProviderSelection(
                        provider_id="lmstudio",
                        deployment="local",
                        endpoint_url=(
                            "http://models.test:1234"
                        ),
                    )
                ),
                chat_model=chat,
                speech_provider=(
                    SpeechProviderSelection(
                        provider_id="qwen",
                        deployment="local",
                        endpoint_url=(
                            "http://127.0.0.1:9000/"
                            "api/synthesize"
                        ),
                    )
                ),
            ),
            hardware(
                gpu_total_gib=8,
                gpu_free_gib=3,
            ),
            providers(),
            discovered_models=(
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:1234"
                    ),
                    model_key="chat-model",
                    display_name="Chat Model",
                    loaded=False,
                    loaded_instance_count=0,
                ),
            ),
            model_workload_estimator=(
                Estimator()
            ),
            speech_workload_state=(
                speech_state(
                    RESIDENT
                )
            ),
        ),
        "companion_runtime",
    )

    result = (
        value.fitment_results[0]
    )

    assert (
        result.required_memory_bytes
        == 2 * GIB
    )

    assert (
        result.safety_margin_bytes
        == 0
    )

    assert (
        result.classification
        == FITS_NOW
    )



def test_companion_runtime_resident_speech_reports_measured_resource():
    from app.model_catalog import (
        AvailableModel,
    )
    from app.model_workload_estimator import (
        ModelWorkloadEstimate,
    )

    class Estimator:
        def estimate(
            self,
            selection,
        ):
            return ModelWorkloadEstimate(
                provider_id=(
                    selection.provider_id
                ),
                endpoint_url=(
                    selection.endpoint_url
                ),
                model_key=(
                    selection.model_key
                ),
                provider_resource_id=(
                    "chat-resource"
                ),
                estimated_accelerator_memory_bytes=(
                    2 * GIB
                ),
                estimated_total_memory_bytes=(
                    3 * GIB
                ),
                source="provider-estimate",
            )

    chat = model_selection(
        "chat-model"
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            ApplicationSettings(
                model_provider=(
                    ModelProviderSelection(
                        provider_id="lmstudio",
                        deployment="local",
                        endpoint_url=(
                            "http://models.test:1234"
                        ),
                    )
                ),
                chat_model=chat,
                speech_provider=(
                    SpeechProviderSelection(
                        provider_id="qwen",
                        deployment="local",
                        endpoint_url=(
                            "http://127.0.0.1:9000/"
                            "api/synthesize"
                        ),
                    )
                ),
            ),
            hardware(
                gpu_total_gib=8,
                gpu_free_gib=3,
            ),
            providers(),
            discovered_models=(
                AvailableModel(
                    provider_id="lmstudio",
                    endpoint_url=(
                        "http://models.test:1234"
                    ),
                    model_key="chat-model",
                    display_name="Chat Model",
                    loaded=False,
                    loaded_instance_count=0,
                ),
            ),
            model_workload_estimator=(
                Estimator()
            ),
            speech_workload_state=(
                speech_state(
                    RESIDENT,
                    resource_id=(
                        "nvidia:GPU-test"
                    ),
                )
            ),
        ),
        "companion_runtime",
    )

    assert (
        value.fitment_results[0]
        .required_memory_bytes
        == 2 * GIB
    )

    assert any(
        "Speech is resident on "
        "measured resource "
        "nvidia:GPU-test"
        in note
        for note
        in value.notes
    )

    assert any(
        "not added to free-memory "
        "demand again"
        in note
        for note
        in value.notes
    )


def test_companion_runtime_excludes_creator_workload():
    value = recommendation_for(
        build_system_fitment_recommendations(
            ApplicationSettings(
                model_provider=(
                    ModelProviderSelection(
                        provider_id="lmstudio",
                        deployment="local",
                        endpoint_url=(
                            "http://models.test:1234"
                        ),
                    )
                ),
                creator_model=(
                    model_selection(
                        "creator-model"
                    )
                ),
            ),
            hardware(),
            providers(),
        ),
        "companion_runtime",
    )

    assert (
        value.status
        == "not_configured"
    )

    assert (
        value.fitment_results
        == ()
    )

    assert any(
        "Creator"
        in note
        for note
        in value.notes
    )


def _vision_probe_settings_and_estimator():
    from app.model_workload_estimator import (
        ModelWorkloadEstimate,
    )

    class Estimator:
        def estimate(
            self,
            selection,
        ):
            return ModelWorkloadEstimate(
                provider_id=(
                    selection.provider_id
                ),
                endpoint_url=(
                    selection.endpoint_url
                ),
                model_key=(
                    selection.model_key
                ),
                provider_resource_id=(
                    "provider/model-a"
                ),
                estimated_accelerator_memory_bytes=(
                    2 * GIB
                ),
                estimated_total_memory_bytes=(
                    3 * GIB
                ),
                source="provider-estimate",
            )

    selected = ModelSelection(
        provider_id="llamacpp",
        endpoint_url=(
            "http://models.test:9931"
        ),
        model_key="model-a",
    )

    settings = ApplicationSettings(
        model_provider=(
            ModelProviderSelection(
                provider_id="llamacpp",
                deployment="local",
                endpoint_url=(
                    "http://models.test:9931"
                ),
            )
        ),
        chat_model=selected,
    )

    return settings, Estimator(), selected


def test_gap4_vision_projector_note_when_vision_active():
    from app.model_catalog import AvailableModel

    settings, estimator, selected = (
        _vision_probe_settings_and_estimator()
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            settings,
            hardware(),
            providers(),
            discovered_models=(
                AvailableModel(
                    provider_id="llamacpp",
                    endpoint_url=(
                        "http://models.test:9931"
                    ),
                    model_key="model-a",
                    display_name="Model A",
                    vision=True,
                    loaded=True,
                    loaded_instance_count=1,
                ),
            ),
            model_workload_estimator=estimator,
        ),
        "model_provider",
    )

    assert any(
        "vision projector active" in note
        for note in value.notes
    )


def test_gap4_no_vision_note_when_vision_off():
    from app.model_catalog import AvailableModel

    settings, estimator, selected = (
        _vision_probe_settings_and_estimator()
    )

    value = recommendation_for(
        build_system_fitment_recommendations(
            settings,
            hardware(),
            providers(),
            discovered_models=(
                AvailableModel(
                    provider_id="llamacpp",
                    endpoint_url=(
                        "http://models.test:9931"
                    ),
                    model_key="model-a",
                    display_name="Model A",
                    vision=False,
                    loaded=True,
                    loaded_instance_count=1,
                ),
            ),
            model_workload_estimator=estimator,
        ),
        "model_provider",
    )

    assert not any(
        "vision projector" in note
        for note in value.notes
    )
