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
