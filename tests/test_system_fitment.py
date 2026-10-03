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


def test_local_alltalk_does_not_receive_guessed_profile():
    settings = ApplicationSettings(
        speech_provider=(
            SpeechProviderSelection(
                provider_id="alltalk",
                deployment="local",
                endpoint_url=(
                    "http://127.0.0.1:7851/"
                    "api/tts-generate"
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
