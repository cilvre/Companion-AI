from pathlib import Path


ROOT = (
    Path(__file__)
    .resolve()
    .parents[1]
)


def system_settings_html():
    return (
        ROOT
        / "web"
        / "system_settings.html"
    ).read_text(
        encoding="utf-8"
    )


def system_settings_javascript():
    return (
        ROOT
        / "web"
        / "system_settings.js"
    ).read_text(
        encoding="utf-8"
    )


def creator_resource_renderer():
    javascript = (
        system_settings_javascript()
    )

    start = javascript.index(
        "function "
        "renderCreatorComputeResourceSelection()"
    )

    end = javascript.index(
        "\nfunction renderModelSelections()",
        start,
    )

    return javascript[start:end]


def test_system_setup_exposes_creator_compute_resource_control():
    html = system_settings_html()

    assert (
        'id="creator-compute-resource-field"'
        in html
    )

    assert (
        'id="creator-compute-resource"'
        in html
    )

    assert (
        'name="creator_compute_resource_id"'
        in html
    )

    assert (
        "Creator compute resource"
        in html
    )

    assert (
        "stable resource identity"
        in html
    )


def test_creator_resource_options_use_hardware_resource_identity():
    javascript = (
        system_settings_javascript()
    )

    assert (
        "discoveredAccelerators = accelerators"
        in javascript
    )

    renderer = creator_resource_renderer()

    assert (
        "accelerator.resource_id"
        in renderer
    )

    assert (
        "accelerator.display_name"
        in renderer
    )


def test_saved_creator_resource_is_restored_when_available():
    renderer = creator_resource_renderer()

    assert (
        "if (savedCreatorComputeResourceId)"
        in renderer
    )

    assert (
        "=== savedCreatorComputeResourceId"
        in renderer
    )

    assert (
        "creatorComputeResource.value = (\n"
        "        savedCreatorComputeResourceId"
        in renderer
    )


def test_missing_saved_creator_resource_remains_visible():
    renderer = creator_resource_renderer()

    assert (
        "(saved · unavailable)"
        in renderer
    )

    assert (
        "unavailable.value = (\n"
        "      savedCreatorComputeResourceId"
        in renderer
    )


def test_saved_creator_with_null_resource_preserves_unknown():
    renderer = creator_resource_renderer()

    saved_resource = renderer.index(
        "if (savedCreatorComputeResourceId)"
    )

    saved_model = renderer.index(
        "if (savedCreatorModel)",
        saved_resource,
    )

    single_accelerator = renderer.index(
        "if (discoveredAccelerators.length === 1)",
        saved_model,
    )

    assert (
        saved_resource
        < saved_model
        < single_accelerator
    )

    unknown_branch = renderer[
        saved_model:
        single_accelerator
    ]

    assert (
        'creatorComputeResource.value = "";'
        in unknown_branch
    )


def test_single_accelerator_is_only_an_initial_proposal():
    renderer = creator_resource_renderer()

    saved_model = renderer.index(
        "if (savedCreatorModel)"
    )

    proposal = renderer.index(
        "if (discoveredAccelerators.length === 1)"
    )

    assert saved_model < proposal

    proposal_branch = renderer[
        proposal:
        renderer.index(
            "if (!discoveredAccelerators.length)",
            proposal,
        )
    ]

    assert (
        "discoveredAccelerators["
        in proposal_branch
    )

    assert (
        "].resource_id"
        in proposal_branch
    )


def test_multiple_accelerators_leave_choice_unselected():
    renderer = creator_resource_renderer()

    final_assignment = (
        renderer.rfind(
            '"__unselected__"'
        )
    )

    assert final_assignment >= 0

    javascript = (
        system_settings_javascript()
    )

    assert (
        "Choose the compute resource intended "
        in javascript
    )

    assert (
        "choose no confirmed accelerator."
        in javascript
    )


def test_resource_control_only_applies_to_local_creator_model():
    renderer = creator_resource_renderer()

    assert (
        'modelDeployment.value === "local"'
        in renderer
    )

    assert (
        "&& creatorModel.value"
        in renderer
    )

    assert (
        "creatorComputeResourceField.hidden"
        in renderer
    )

    assert (
        "creatorComputeResource.disabled"
        in renderer
    )


def test_models_save_persists_creator_compute_resource():
    javascript = (
        system_settings_javascript()
    )

    assert (
        "let creatorComputeResourceId = null;"
        in javascript
    )

    assert (
        "creatorSelection\n"
        '        && modelDeployment.value === "local"'
        in javascript
    )

    assert (
        "creatorComputeResource.value"
        in javascript
    )

    assert (
        "creator_compute_resource_id: ("
        in javascript
    )


def test_models_save_uses_null_for_no_confirmed_resource():
    javascript = (
        system_settings_javascript()
    )

    assert (
        "creatorComputeResource.value\n"
        "          || null"
        in javascript
    )

    assert (
        "savedCreatorComputeResourceId = ("
        in javascript
    )

    assert (
        ".creator_compute_resource_id\n"
        "        || null"
        in javascript
    )



def test_qwen_voice_design_has_separate_placement_controls():
    html = system_settings_html()

    assert (
        'id="qwen-voice-design-placement-field"'
        in html
    )

    assert (
        'id="qwen-voice-design-deployment"'
        in html
    )

    assert (
        'id="qwen-voice-design-execution-target-field"'
        in html
    )

    assert (
        'id="qwen-voice-design-execution-target"'
        in html
    )

    assert (
        'id="qwen-voice-design-compute-resource"'
        in html
    )

    assert (
        'value="cpu"'
        in html
    )

    assert (
        'value="accelerator"'
        in html
    )

    normalized_html = " ".join(
        html.split()
    )

    assert (
        "Companion AI does not choose between them automatically."
        in normalized_html
    )

    assert (
        "Its location is not inferred from the normal"
        in normalized_html
    )


def test_qwen_voice_design_resource_selector_uses_supported_accelerators():
    javascript = system_settings_javascript()

    assert (
        "renderQwenVoiceDesignComputeResourceSelection"
        in javascript
    )

    assert (
        "function qwenVoiceDesignAccelerators()"
        in javascript
    )

    assert (
        'accelerator.backend === "nvidia"'
        in javascript
    )

    assert (
        "accelerator.resource_id"
        in javascript
    )

    assert (
        "accelerator.display_name"
        in javascript
    )

    assert (
        '"(saved · unavailable)"'
        in javascript
    )


def test_qwen_voice_design_accelerator_save_requires_supported_hardware():
    javascript = system_settings_javascript()

    assert (
        "const supportedAccelerator = ("
        in javascript
    )

    assert (
        "qwenVoiceDesignAccelerators().find("
        in javascript
    )

    assert (
        "if (!supportedAccelerator)"
        in javascript
    )

    assert (
        "Choose an available NVIDIA "
        in javascript
    )

    assert (
        "accelerator for Qwen Voice Design."
        in javascript
    )


def test_qwen_voice_design_ui_documents_current_nvidia_support():
    html = system_settings_html()

    normalized_html = " ".join(
        html.split()
    )

    assert (
        "Local Qwen Voice Design currently supports "
        "NVIDIA accelerators."
        in normalized_html
    )


def test_qwen_voice_design_save_persists_nested_placement():
    javascript = system_settings_javascript()

    assert (
        "config.voice_design.deployment = ("
        in javascript
    )

    assert (
        "config.voice_design.execution_target = ("
        in javascript
    )

    assert (
        "config.voice_design.resource_id = ("
        in javascript
    )

    assert (
        "Choose whether local Qwen Voice Design "
        in javascript
    )

    assert (
        "uses CPU, Apple GPU (MPS), or an "
        in javascript
    )

    assert (
        "Choose the accelerator intended "
        in javascript
    )

    assert (
        "for Qwen Voice Design."
        in javascript
    )


def test_qwen_voice_design_placement_is_not_speech_runtime_deployment():
    javascript = system_settings_javascript()

    assert (
        "qwenVoiceDesignDeployment.value"
        in javascript
    )

    assert (
        "speechDeployment.value"
        in javascript
    )

    assert (
        "config.voice_design.deployment"
        in javascript
    )



def test_qwen_voice_design_unsaved_placement_survives_rerenders():
    javascript = system_settings_javascript()

    assert (
        "qwenVoiceDesignDeploymentDraft"
        in javascript
    )

    assert (
        "qwenVoiceDesignDeploymentDirty"
        in javascript
    )

    assert (
        "qwenVoiceDesignExecutionTargetDraft"
        in javascript
    )

    assert (
        "qwenVoiceDesignExecutionTargetDirty"
        in javascript
    )

    assert (
        "qwenVoiceDesignResourceIdDraft"
        in javascript
    )

    assert (
        "qwenVoiceDesignResourceDirty"
        in javascript
    )

    assert (
        "if (qwenVoiceDesignDeploymentDirty)"
        in javascript
    )

    assert (
        "if (qwenVoiceDesignExecutionTargetDirty)"
        in javascript
    )

    assert (
        "if (qwenVoiceDesignResourceDirty)"
        in javascript
    )

    assert (
        "(selected · unavailable)"
        in javascript
    )


def test_qwen_voice_design_placement_draft_resets_at_state_boundaries():
    javascript = system_settings_javascript()

    assert (
        "function resetQwenVoiceDesignPlacementDraft()"
        in javascript
    )

    assert (
        "qwenVoiceDesignDeploymentDraft = ("
        in javascript
    )

    assert (
        "qwenVoiceDesignExecutionTargetDraft = ("
        in javascript
    )

    assert (
        "qwenVoiceDesignResourceIdDraft = ("
        in javascript
    )

    assert (
        javascript.count(
            "resetQwenVoiceDesignPlacementDraft();"
        )
        >= 2
    )



def test_qwen_voice_design_accelerator_selector_requires_explicit_target():
    javascript = system_settings_javascript()

    start = javascript.index(
        "function "
        "renderQwenVoiceDesignComputeResourceSelection()"
    )

    end = javascript.index(
        "\nfunction "
        "renderQwenVoiceDesignExecutionTargetSelection()",
        start,
    )

    renderer = javascript[
        start:end
    ]

    assert (
        'qwenVoiceDesignDeployment.value === "local"'
        in renderer
    )

    assert (
        "qwenVoiceDesignExecutionTarget.value "
        '=== "accelerator"'
        in renderer
    )

    assert (
        "discoveredAccelerators.length === 1"
        not in renderer
    )

    assert (
        "No confirmed accelerator"
        not in renderer
    )


def test_qwen_voice_design_local_save_requires_execution_target():
    javascript = system_settings_javascript()

    assert (
        "const executionTarget = ("
        in javascript
    )

    assert (
        "if (!executionTarget)"
        in javascript
    )

    assert (
        'executionTarget === "accelerator"'
        in javascript
    )

    assert (
        "config.voice_design.execution_target = null;"
        in javascript
    )

    assert (
        "config.voice_design.resource_id = null;"
        in javascript
    )

def test_model_server_setup_is_observational_not_operational():
    html = system_settings_html()
    javascript = system_settings_javascript()

    assert (
        "discover\n"
        "              and report on local language models"
        in html
    )

    assert 'id="model-provider-observation"' in html
    assert 'id="creator-model-observation"' in html
    assert 'id="chat-model-observation"' in html

    assert "Model server reachable at " in javascript
    assert "Could not query the model server at " in javascript


def test_provider_picker_lists_all_chat_providers():
    html = system_settings_html()
    javascript = system_settings_javascript()

    # M15 shipped lmstudio/llamacpp/vllm; the picker must offer all
    # three, and per-provider help copy must exist for each.
    assert '<option value="lmstudio">' in html
    assert '<option value="llamacpp">' in html
    assert '<option value="vllm">' in html
    assert 'id="model-provider-help"' in html

    for provider in ("lmstudio", "llamacpp", "vllm"):
        assert f"{provider}:" in javascript

    # A saved provider identity outside the list stays preserved.
    assert "(saved)" in javascript


def test_model_observations_report_visibility_and_loaded_state():
    javascript = system_settings_javascript()

    assert "model.loaded_instance_count" in javascript

    assert (
        "visible, but not loaded. "
        in javascript
    )

    # Router-mode advisory: registered-but-unloaded models lazy-load
    # on first message instead of requiring a manual load.
    assert "model.loadable === true" in javascript

    assert (
        "will load it automatically"
        in javascript
    )

    assert (
        "visible and loaded."
        in javascript
    )

    assert (
        "saved selection is not "
        in javascript
    )

    assert (
        "will not choose between "
        in javascript
    )


def test_system_setup_exposes_read_only_speech_provider_status():
    html = system_settings_html()
    javascript = (
        system_settings_javascript()
    )

    assert (
        'id="speech-provider-observation"'
        in html
    )

    assert (
        'id="refresh-speech-status"'
        in html
    )

    assert (
        "/api/speech/status"
        in javascript
    )

    assert (
        "speechProviderStatusLabel"
        in javascript
    )

    assert (
        "identity_mismatch"
        in javascript
    )

    assert (
        "Reachable · not ready"
        in javascript
    )

    assert (
        "Unreachable"
        in javascript
    )


def test_speech_status_ui_does_not_offer_runtime_control():
    html = system_settings_html()
    javascript = (
        system_settings_javascript()
    )

    assert (
        "Refresh status"
        in html
    )

    forbidden = (
        "Start Qwen",
        "Stop Qwen",
        "Load Qwen",
        "Unload Qwen",
        "/api/speech/start",
        "/api/speech/stop",
        "/api/speech/load",
        "/api/speech/unload",
    )

    for value in forbidden:
        assert value not in html
        assert value not in javascript
