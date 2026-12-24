"use strict";


const modelProviderForm = document.querySelector(
  "#model-provider-form"
);

const modelProvider = document.querySelector(
  "#model-provider"
);

const modelDeployment = document.querySelector(
  "#model-deployment"
);

const modelEndpoint = document.querySelector(
  "#model-endpoint"
);

const modelProviderConfig = document.querySelector(
  "#model-provider-config"
);

const modelProviderStatus = document.querySelector(
  "#model-provider-status"
);

const modelProviderHelp = document.querySelector(
  "#model-provider-help"
);

const modelProviderError = document.querySelector(
  "#model-provider-error"
);

const modelProviderObservation = document.querySelector(
  "#model-provider-observation"
);



const modelForm = document.querySelector(
  "#model-settings-form"
);

const creatorModel = document.querySelector(
  "#creator-model"
);

const creatorModelObservation = document.querySelector(
  "#creator-model-observation"
);


const creatorComputeResourceField = document.querySelector(
  "#creator-compute-resource-field"
);

const creatorComputeResource = document.querySelector(
  "#creator-compute-resource"
);

const chatModel = document.querySelector(
  "#chat-model"
);

const chatModelObservation = document.querySelector(
  "#chat-model-observation"
);

const visionStatus = document.querySelector(
  "#chat-model-vision-status"
);

const visionTestButton = document.querySelector(
  "#vision-test"
);

const visionConfirmYesButton = document.querySelector(
  "#vision-confirm-yes"
);

const visionConfirmNoButton = document.querySelector(
  "#vision-confirm-no"
);

const visionClearButton = document.querySelector(
  "#vision-clear"
);

// M14 F2: last synchronous probe verdict for the active chat model,
// kept only to offer one-click confirmation. The stored setting -
// never this verdict - is what gates attachment (approved design).
let visionProbeVerdict = null;


const refreshModelsButton = document.querySelector(
  "#refresh-models"
);

const modelSettingsStatus = document.querySelector(
  "#model-settings-status"
);

const modelSettingsError = document.querySelector(
  "#model-settings-error"
);


const speechProviderForm = document.querySelector(
  "#speech-provider-form"
);

const speechProvider = document.querySelector(
  "#speech-provider"
);

const speechDeployment = document.querySelector(
  "#speech-deployment"
);

const qwenVoiceDesignPlacementField = document.querySelector(
  "#qwen-voice-design-placement-field"
);

const qwenVoiceDesignDeployment = document.querySelector(
  "#qwen-voice-design-deployment"
);

const qwenVoiceDesignExecutionTargetField = document.querySelector(
  "#qwen-voice-design-execution-target-field"
);

const qwenVoiceDesignExecutionTarget = document.querySelector(
  "#qwen-voice-design-execution-target"
);

const qwenVoiceDesignComputeResourceField = document.querySelector(
  "#qwen-voice-design-compute-resource-field"
);

const qwenVoiceDesignComputeResource = document.querySelector(
  "#qwen-voice-design-compute-resource"
);

const speechEndpoint = document.querySelector(
  "#speech-endpoint"
);

const speechProviderConfig = document.querySelector(
  "#speech-provider-config"
);

const speechProviderStatus = document.querySelector(
  "#speech-provider-status"
);

const speechProviderError = document.querySelector(
  "#speech-provider-error"
);

const speechProviderObservation = document.querySelector(
  "#speech-provider-observation"
);

const refreshSpeechStatusButton = document.querySelector(
  "#refresh-speech-status"
);


const systemMemorySummary = document.querySelector(
  "#system-memory-summary"
);

const acceleratorSummary = document.querySelector(
  "#accelerator-summary"
);

const refreshHardwareButton = document.querySelector(
  "#refresh-hardware"
);

const hardwareStatus = document.querySelector(
  "#hardware-status"
);

const hardwareError = document.querySelector(
  "#hardware-error"
);

const deploymentProfile = document.querySelector(
  "#deployment-profile"
);

const capabilitySummary = document.querySelector(
  "#capability-summary"
);

const deploymentProfileStatus = document.querySelector(
  "#deployment-profile-status"
);


const performanceRecommendations = document.querySelector(
  "#performance-recommendations"
);

const refreshRecommendationsButton = document.querySelector(
  "#refresh-recommendations"
);

const recommendationsStatus = document.querySelector(
  "#recommendations-status"
);

const recommendationsError = document.querySelector(
  "#recommendations-error"
);


let discoveredModels = [];
let discoveredAccelerators = [];
let savedCreatorModel = null;
let savedCreatorComputeResourceId = null;
let savedChatModel = null;
let savedModelProvider = null;
let savedSpeechProvider = null;
let availableSpeechProviders = [];

let qwenVoiceDesignDeploymentDraft = null;
let qwenVoiceDesignDeploymentDirty = false;
let qwenVoiceDesignExecutionTargetDraft = null;
let qwenVoiceDesignExecutionTargetDirty = false;
let qwenVoiceDesignResourceIdDraft = null;
let qwenVoiceDesignResourceDirty = false;


async function fetchJSON(
  url,
  options = {}
) {
  const response = await fetch(
    url,
    options
  );

  let payload = {};

  try {
    payload = await response.json();
  } catch {
    payload = {};
  }

  if (!response.ok) {
    throw new Error(
      payload.error
      || `Request failed (${response.status})`
    );
  }

  if (
    url === "/api/settings"
    && options.method === "POST"
  ) {
    queueMicrotask(
      () => {
        refreshPerformanceRecommendationsSoft();
      }
    );
  }

  return payload;
}


function showError(
  element,
  message
) {
  element.textContent = message;
  element.hidden = false;
}


function clearError(element) {
  element.textContent = "";
  element.hidden = true;
}


function prettyJSON(value) {
  return JSON.stringify(
    value || {},
    null,
    2
  );
}


function parseJSONObject(
  text,
  fieldName
) {
  const trimmed = text.trim();

  if (!trimmed) {
    return {};
  }

  let value;

  try {
    value = JSON.parse(trimmed);
  } catch {
    throw new Error(
      `${fieldName} must be valid JSON.`
    );
  }

  if (
    value === null
    || Array.isArray(value)
    || typeof value !== "object"
  ) {
    throw new Error(
      `${fieldName} must be a JSON object.`
    );
  }

  return value;
}


function formatBytes(value) {
  if (
    typeof value !== "number"
    || !Number.isFinite(value)
    || value < 0
  ) {
    return "Unknown";
  }

  const gib = (
    value
    / (1024 * 1024 * 1024)
  );

  return `${gib.toFixed(1)} GiB`;
}


function renderCapability(report) {
  if (!capabilitySummary) {
    return;
  }

  if (!report) {
    capabilitySummary.textContent = "Probe not available.";
    return;
  }

  const profile = report.profile || {};
  const services = report.services || {};

  const serviceLabel = (name) => {
    const status = (services[name] || {}).status || "unknown";
    return `${name}: ${status}`;
  };

  capabilitySummary.textContent =
    `Detected ${report.hardware} - profile ${profile.effective} ` +
    `(${profile.source}). ` +
    `${serviceLabel("chat")}, ${serviceLabel("voice")}, ` +
    `${serviceLabel("image")}.`;
}


async function refreshCapability() {
  const payload = await fetchJSON(
    "/api/capability"
  );

  renderCapability(payload.capability);
}


function renderHardwareSnapshot(hardware) {
  const systemMemory = (
    hardware
    && hardware.system_memory
      ? hardware.system_memory
      : null
  );

  if (!systemMemory) {
    systemMemorySummary.textContent = (
      "System memory telemetry unavailable."
    );
  } else {
    systemMemorySummary.textContent = (
      `${formatBytes(systemMemory.available_ram_bytes)} `
      + "available of "
      + `${formatBytes(systemMemory.total_ram_bytes)}`
    );
  }

  acceleratorSummary.replaceChildren();

  const accelerators = (
    hardware
    && Array.isArray(hardware.accelerators)
      ? hardware.accelerators
      : []
  );

  discoveredAccelerators = accelerators;

  renderCreatorComputeResourceSelection();
  renderQwenVoiceDesignComputeResourceSelection();

  if (!accelerators.length) {
    const message = document.createElement(
      "p"
    );

    message.textContent = (
      "No accelerator telemetry is available."
    );

    acceleratorSummary.appendChild(
      message
    );

    return;
  }

  accelerators.forEach(
    (accelerator) => {
      const item = document.createElement(
        "p"
      );

      item.textContent = (
        `${accelerator.display_name}: `
        + `${formatBytes(accelerator.free_vram_bytes)} `
        + "free of "
        + `${formatBytes(accelerator.total_vram_bytes)}`
      );

      acceleratorSummary.appendChild(
        item
      );
    }
  );
}


async function refreshHardware() {
  clearError(
    hardwareError
  );

  hardwareStatus.textContent = "";

  const payload = await fetchJSON(
    "/api/system/hardware"
  );

  if (
    !payload.hardware
    || typeof payload.hardware !== "object"
  ) {
    throw new Error(
      "Invalid hardware telemetry response."
    );
  }

  renderHardwareSnapshot(
    payload.hardware
  );
}


function fitmentClassificationLabel(
  classification
) {
  const labels = {
    fits_now: (
      "Fits current headroom"
    ),
    capacity_fit_headroom_low: (
      "Capacity fits, current headroom is tight"
    ),
    insufficient_capacity: (
      "Detected capacity is below estimate"
    ),
    unknown: (
      "Fitment unavailable"
    ),
  };

  return (
    labels[classification]
    || classification
    || "Unknown"
  );
}


function recommendationStatusLabel(status) {
  const labels = {
    not_configured: "Not configured",
    deployment_unspecified: (
      "Location not declared"
    ),
    remote_not_evaluated: (
      "Remote · local hardware not evaluated"
    ),
    local_profile_unavailable: (
      "Local · fitment profile unavailable"
    ),
    fitment_available: (
      "Local · fitment available"
    ),
  };

  return (
    labels[status]
    || status
    || "Unknown"
  );
}


function renderPerformanceRecommendations(
  recommendations
) {
  performanceRecommendations.replaceChildren();

  if (
    !Array.isArray(recommendations)
    || !recommendations.length
  ) {
    const message = document.createElement(
      "p"
    );

    message.className = "settings-help";
    message.textContent = (
      "No performance suggestions are available."
    );

    performanceRecommendations.appendChild(
      message
    );

    return;
  }

  recommendations.forEach(
    (recommendation) => {
      const section = document.createElement(
        "div"
      );

      section.className = "settings-field";

      const heading = document.createElement(
        "strong"
      );

      heading.textContent = (
        recommendation.title
      );

      section.appendChild(
        heading
      );

      const status = document.createElement(
        "p"
      );

      status.className = "settings-help";
      status.textContent = (
        recommendationStatusLabel(
          recommendation.status
        )
      );

      section.appendChild(
        status
      );

      const message = document.createElement(
        "p"
      );

      message.className = "settings-help";
      message.textContent = (
        recommendation.message
      );

      section.appendChild(
        message
      );

      const results = (
        Array.isArray(
          recommendation.fitment_results
        )
          ? recommendation.fitment_results
          : []
      );

      results.forEach(
        (result) => {
          const resultLine = document.createElement(
            "p"
          );

          resultLine.className = "settings-help";

          const required = (
            result.required_memory_bytes
            + result.safety_margin_bytes
          );

          const resource = (
            result.resource_display_name
            || result.resource_id
            || "Compatible resource"
          );

          let detail = (
            `${fitmentClassificationLabel(
              result.classification
            )}: ${resource}. `
            + `Estimated headroom `
            + `${formatBytes(required)}.`
          );

          if (
            result.available_memory_bytes
            !== null
            && result.available_memory_bytes
            !== undefined
          ) {
            detail += (
              " Currently available "
              + `${formatBytes(
                result.available_memory_bytes
              )}.`
            );
          }

          resultLine.textContent = detail;

          section.appendChild(
            resultLine
          );
        }
      );

      const notes = (
        Array.isArray(
          recommendation.notes
        )
          ? recommendation.notes
          : []
      );

      notes.forEach(
        (note) => {
          const noteLine = document.createElement(
            "p"
          );

          noteLine.className = "settings-help";
          noteLine.textContent = note;

          section.appendChild(
            noteLine
          );
        }
      );

      performanceRecommendations.appendChild(
        section
      );
    }
  );
}


async function refreshPerformanceRecommendations() {
  clearError(
    recommendationsError
  );

  recommendationsStatus.textContent = "";

  const payload = await fetchJSON(
    "/api/system/recommendations"
  );

  if (
    !Array.isArray(
      payload.recommendations
    )
  ) {
    throw new Error(
      "Invalid performance recommendation response."
    );
  }

  renderPerformanceRecommendations(
    payload.recommendations
  );
}


async function refreshPerformanceRecommendationsSoft() {
  try {
    await refreshPerformanceRecommendations();

    recommendationsStatus.textContent = (
      "Suggestions refreshed."
    );

  } catch (error) {
    showError(
      recommendationsError,
      error.message
      || "Performance suggestions "
      + "could not be refreshed."
    );
  }
}


function modelDiscoveryKey(model) {
  return JSON.stringify([
    model.provider_id,
    model.endpoint_url,
    model.model_key,
  ]);
}


function sameModelSelectionIdentity(
  selection,
  model
) {
  return Boolean(
    selection
    && selection.provider_id
    === model.provider_id
    && selection.endpoint_url
    === model.endpoint_url
    && selection.model_key
    === model.model_key
  );
}


function modelServerEndpointLabel() {
  const savedEndpoint = (
    savedModelProvider
    && savedModelProvider.endpoint_url
  );

  return (
    savedEndpoint
    || modelEndpoint.value.trim()
    || "the configured endpoint"
  );
}


function discoveredModelForSelect(
  select
) {
  if (!select.value) {
    return null;
  }

  return (
    discoveredModels.find(
      (model) => (
        modelDiscoveryKey(model)
        === select.value
      )
    )
    || null
  );
}


function renderRoleModelObservation(
  select,
  element,
  roleLabel
) {
  if (!select.value) {
    element.textContent = (
      `${roleLabel} model: not selected.`
    );
    return;
  }

  const model = discoveredModelForSelect(
    select
  );

  if (!model) {
    element.textContent = (
      `${roleLabel} model: saved selection is not `
      + "visible from the configured model server."
    );
    return;
  }

  const loadedCount = Number(
    model.loaded_instance_count
    || 0
  );

  if (loadedCount === 0) {
    if (model.loadable === true) {
      element.textContent = (
        `${roleLabel} model: registered with the `
        + "model server, but not loaded. The first "
        + "message will load it automatically, which "
        + "can take up to a minute."
      );
      return;
    }

    element.textContent = (
      `${roleLabel} model: visible, but not loaded. `
      + "Load it in the model server before use."
    );
    return;
  }

  if (loadedCount === 1) {
    element.textContent = (
      `${roleLabel} model: visible and loaded.`
    );
    return;
  }

  element.textContent = (
    `${roleLabel} model: visible with `
    + `${loadedCount} loaded instances. `
    + "Companion AI will not choose between "
    + "multiple instances automatically."
  );
}


function renderModelObservations() {
  renderRoleModelObservation(
    creatorModel,
    creatorModelObservation,
    "Creator"
  );

  renderRoleModelObservation(
    chatModel,
    chatModelObservation,
    "Chat"
  );
}


function renderModelProviderObservation() {
  const modelCount = (
    discoveredModels.length
  );

  const loadedCount = (
    discoveredModels.filter(
      (model) => model.loaded
    ).length
  );

  modelProviderObservation.textContent = (
    "Model server reachable at "
    + modelServerEndpointLabel()
    + `. ${modelCount} model`
    + (modelCount === 1 ? "" : "s")
    + " discovered; "
    + `${loadedCount} currently loaded.`
  );
}


function renderModelDiscoveryFailure(
  error
) {
  const detail = (
    error
    && error.message
      ? error.message
      : "Model discovery failed."
  );

  modelProviderObservation.textContent = (
    "Could not query the model server at "
    + modelServerEndpointLabel()
    + `. ${detail}`
  );

  renderModelObservations();
}


function modelOptionLabel(model) {
  const details = [];

  if (model.params_string) {
    details.push(
      model.params_string
    );
  }

  if (model.architecture) {
    details.push(
      model.architecture
    );
  }

  if (model.loaded) {
    details.push(
      "Loaded"
    );
  }

  if (!details.length) {
    return model.display_name;
  }

  return (
    model.display_name
    + " · "
    + details.join(" · ")
  );
}


function populateModelSelect(
  select,
  models,
  savedSelection
) {
  select.replaceChildren();

  const placeholder = document.createElement(
    "option"
  );

  placeholder.value = "";
  placeholder.textContent = "Choose a model";

  select.appendChild(
    placeholder
  );

  models.forEach((model) => {
    const option = document.createElement(
      "option"
    );

    option.value = modelDiscoveryKey(
      model
    );

    option.textContent = (
      modelOptionLabel(model)
    );

    select.appendChild(
      option
    );
  });

  if (!savedSelection) {
    select.value = "";
    return;
  }

  const found = models.find(
    (model) => (
      sameModelSelectionIdentity(
        savedSelection,
        model
      )
    )
  );

  if (found) {
    select.value = modelDiscoveryKey(
      found
    );
    return;
  }

  const unavailable = document.createElement(
    "option"
  );

  unavailable.value = JSON.stringify([
    savedSelection.provider_id,
    savedSelection.endpoint_url,
    savedSelection.model_key,
  ]);

  unavailable.textContent = (
    `${savedSelection.model_key} `
    + "(saved · unavailable)"
  );

  select.appendChild(
    unavailable
  );

  select.value = unavailable.value;
}


function renderCreatorComputeResourceSelection() {
  const applicable = Boolean(
    modelDeployment.value === "local"
    && creatorModel.value
  );

  creatorComputeResourceField.hidden = (
    !applicable
  );

  creatorComputeResource.disabled = (
    !applicable
  );

  creatorComputeResource.replaceChildren();

  const placeholder = document.createElement(
    "option"
  );

  placeholder.value = "__unselected__";
  placeholder.textContent = "Choose placement";

  creatorComputeResource.appendChild(
    placeholder
  );

  const noConfirmedResource = (
    document.createElement(
      "option"
    )
  );

  noConfirmedResource.value = "";
  noConfirmedResource.textContent = (
    "No confirmed accelerator "
    + "(CPU-only or unknown placement)"
  );

  creatorComputeResource.appendChild(
    noConfirmedResource
  );

  discoveredAccelerators.forEach(
    (accelerator) => {
      const option = document.createElement(
        "option"
      );

      option.value = accelerator.resource_id;

      option.textContent = (
        accelerator.display_name
        || accelerator.resource_id
      );

      creatorComputeResource.appendChild(
        option
      );
    }
  );

  if (!applicable) {
    creatorComputeResource.value = (
      "__unselected__"
    );
    return;
  }

  if (savedCreatorComputeResourceId) {
    const found = (
      discoveredAccelerators.find(
        (accelerator) => (
          accelerator.resource_id
          === savedCreatorComputeResourceId
        )
      )
    );

    if (found) {
      creatorComputeResource.value = (
        savedCreatorComputeResourceId
      );
      return;
    }

    const unavailable = (
      document.createElement(
        "option"
      )
    );

    unavailable.value = (
      savedCreatorComputeResourceId
    );

    unavailable.textContent = (
      `${savedCreatorComputeResourceId} `
      + "(saved · unavailable)"
    );

    creatorComputeResource.appendChild(
      unavailable
    );

    creatorComputeResource.value = (
      savedCreatorComputeResourceId
    );

    return;
  }

  if (savedCreatorModel) {
    creatorComputeResource.value = "";
    return;
  }

  if (discoveredAccelerators.length === 1) {
    creatorComputeResource.value = (
      discoveredAccelerators[
        0
      ].resource_id
    );
    return;
  }

  if (!discoveredAccelerators.length) {
    creatorComputeResource.value = "";
    return;
  }

  creatorComputeResource.value = (
    "__unselected__"
  );
}


function resetQwenVoiceDesignPlacementDraft() {
  qwenVoiceDesignDeploymentDraft = null;
  qwenVoiceDesignDeploymentDirty = false;
  qwenVoiceDesignExecutionTargetDraft = null;
  qwenVoiceDesignExecutionTargetDirty = false;
  qwenVoiceDesignResourceIdDraft = null;
  qwenVoiceDesignResourceDirty = false;
}


function currentQwenVoiceDesignConfig() {
  if (speechProvider.value !== "qwen") {
    return null;
  }

  const text = speechProviderConfig.value.trim();

  if (!text) {
    return null;
  }

  let config;

  try {
    config = JSON.parse(text);
  } catch {
    return null;
  }

  if (
    config === null
    || Array.isArray(config)
    || typeof config !== "object"
  ) {
    return null;
  }

  const voiceDesign = config.voice_design;

  if (
    voiceDesign === null
    || Array.isArray(voiceDesign)
    || typeof voiceDesign !== "object"
  ) {
    return null;
  }

  return voiceDesign;
}


function qwenVoiceDesignAccelerators() {
  return discoveredAccelerators.filter(
    (accelerator) => (
      accelerator
      && accelerator.backend === "nvidia"
    )
  );
}


function renderQwenVoiceDesignComputeResourceSelection() {
  const config = currentQwenVoiceDesignConfig();

  const compatibleAccelerators = (
    qwenVoiceDesignAccelerators()
  );

  const applicable = Boolean(
    config
    && qwenVoiceDesignDeployment.value === "local"
    && qwenVoiceDesignExecutionTarget.value === "accelerator"
  );

  qwenVoiceDesignComputeResourceField.hidden = (
    !applicable
  );

  qwenVoiceDesignComputeResource.disabled = (
    !applicable
  );

  qwenVoiceDesignComputeResource.replaceChildren();

  const placeholder = document.createElement(
    "option"
  );

  placeholder.value = "__unselected__";
  placeholder.textContent = "Choose accelerator";

  qwenVoiceDesignComputeResource.appendChild(
    placeholder
  );

  compatibleAccelerators.forEach(
    (accelerator) => {
      const option = document.createElement(
        "option"
      );

      option.value = accelerator.resource_id;

      option.textContent = (
        accelerator.display_name
        || accelerator.resource_id
      );

      qwenVoiceDesignComputeResource.appendChild(
        option
      );
    }
  );

  if (!applicable) {
    qwenVoiceDesignComputeResource.value = (
      "__unselected__"
    );
    return;
  }

  if (qwenVoiceDesignResourceDirty) {
    const draftResourceId = (
      qwenVoiceDesignResourceIdDraft
    );

    if (
      draftResourceId
      && draftResourceId !== "__unselected__"
      && !compatibleAccelerators.some(
        (accelerator) => (
          accelerator.resource_id
          === draftResourceId
        )
      )
    ) {
      const unavailable = document.createElement(
        "option"
      );

      unavailable.value = draftResourceId;
      unavailable.textContent = (
        `${draftResourceId} `
        + "(selected · unavailable)"
      );

      qwenVoiceDesignComputeResource.appendChild(
        unavailable
      );
    }

    qwenVoiceDesignComputeResource.value = (
      draftResourceId
      || "__unselected__"
    );

    return;
  }

  const configuredResourceId = (
    typeof config.resource_id === "string"
      ? config.resource_id.trim()
      : null
  );

  if (configuredResourceId) {
    const found = compatibleAccelerators.find(
      (accelerator) => (
        accelerator.resource_id
        === configuredResourceId
      )
    );

    if (found) {
      qwenVoiceDesignComputeResource.value = (
        configuredResourceId
      );
      return;
    }

    const unavailable = document.createElement(
      "option"
    );

    unavailable.value = configuredResourceId;
    unavailable.textContent = (
      `${configuredResourceId} `
      + "(saved · unavailable)"
    );

    qwenVoiceDesignComputeResource.appendChild(
      unavailable
    );

    qwenVoiceDesignComputeResource.value = (
      configuredResourceId
    );

    return;
  }

  qwenVoiceDesignComputeResource.value = (
    "__unselected__"
  );
}


function renderQwenVoiceDesignExecutionTargetSelection() {
  const config = currentQwenVoiceDesignConfig();

  const applicable = Boolean(
    config
    && qwenVoiceDesignDeployment.value === "local"
  );

  qwenVoiceDesignExecutionTargetField.hidden = (
    !applicable
  );

  qwenVoiceDesignExecutionTarget.disabled = (
    !applicable
  );

  if (!applicable) {
    qwenVoiceDesignExecutionTarget.value = "";
    renderQwenVoiceDesignComputeResourceSelection();
    return;
  }

  if (qwenVoiceDesignExecutionTargetDirty) {
    qwenVoiceDesignExecutionTarget.value = (
      qwenVoiceDesignExecutionTargetDraft
    );
  } else {
    qwenVoiceDesignExecutionTarget.value = (
      config.execution_target === "cpu"
      || config.execution_target === "mps"
      || config.execution_target === "accelerator"
        ? config.execution_target
        : ""
    );
  }

  renderQwenVoiceDesignComputeResourceSelection();
}


function renderQwenVoiceDesignPlacementSelection() {
  const config = currentQwenVoiceDesignConfig();

  const applicable = Boolean(
    config
  );

  qwenVoiceDesignPlacementField.hidden = (
    !applicable
  );

  qwenVoiceDesignDeployment.disabled = (
    !applicable
  );

  if (!applicable) {
    qwenVoiceDesignDeployment.value = "";
    renderQwenVoiceDesignExecutionTargetSelection();
    return;
  }

  if (qwenVoiceDesignDeploymentDirty) {
    qwenVoiceDesignDeployment.value = (
      qwenVoiceDesignDeploymentDraft
    );
  } else {
    qwenVoiceDesignDeployment.value = (
      config.deployment === "local"
      || config.deployment === "remote"
        ? config.deployment
        : ""
    );
  }

  renderQwenVoiceDesignExecutionTargetSelection();
}

function renderModelSelections() {
  populateModelSelect(
    creatorModel,
    discoveredModels,
    savedCreatorModel
  );

  populateModelSelect(
    chatModel,
    discoveredModels,
    savedChatModel
  );

  renderCreatorComputeResourceSelection();
  renderChatModelVisionRow();
}


function renderChatModelVisionRow() {
  // M14 F2: the stored chat_model.accepts_images setting is the
  // single source of truth for image attachment. A probe verdict
  // only offers one-click confirmation; nothing is stored without
  // the user pressing a confirm button.
  if (!visionStatus) {
    return;
  }

  const accepts = (
    savedChatModel
    ? savedChatModel.accepts_images
    : null
  );

  if (accepts === true) {
    visionStatus.textContent = (
      "Image attachment is enabled for this model."
    );
  } else if (accepts === false) {
    visionStatus.textContent = (
      "This model is confirmed text-only: attached images"
      + " are kept in the transcript but never sent."
    );
  } else {
    visionStatus.textContent = (
      "Image attachment has not been confirmed for"
      + " this model."
    );
  }

  visionClearButton.hidden = accepts === null;

  const verdict = visionProbeVerdict;

  visionConfirmYesButton.hidden = !(
    accepts !== true && verdict === "yes"
  );
  visionConfirmNoButton.hidden = !(
    accepts !== false && verdict === "no"
  );
}


async function saveChatModelVisionSetting(acceptsImages) {
  if (!savedChatModel) {
    throw new Error(
      "Choose and save a chat model first."
    );
  }

  const payload = await fetchJSON(
    "/api/settings",
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        chat_model: {
          ...savedChatModel,
          accepts_images: acceptsImages,
        },
      }),
    }
  );

  savedChatModel = (
    payload.settings.chat_model
    || savedChatModel
  );

  renderChatModelVisionRow();
}


function modelSelectionFor(
  discoveryKey,
  savedSelection
) {
  if (!discoveryKey) {
    return null;
  }

  const model = discoveredModels.find(
    (candidate) => (
      modelDiscoveryKey(candidate)
      === discoveryKey
    )
  );

  if (model) {
    const selection = {
      provider_id: model.provider_id,
      endpoint_url: model.endpoint_url,
      model_key: model.model_key,
    };

    // M14 F2: re-saving model selections must never silently wipe
    // a confirmed vision setting for the same model.
    if (
      savedSelection
      && sameModelSelectionIdentity(
        savedSelection,
        model
      )
      && savedSelection.accepts_images !== undefined
    ) {
      selection.accepts_images = (
        savedSelection.accepts_images
      );
    }

    if (
      model.loaded_instance_identifier
      !== null
      && model.loaded_instance_identifier
      !== undefined
    ) {
      selection.instance_identifier = (
        model.loaded_instance_identifier
      );
    }

    if (
      model.loaded_load_config
      !== null
      && model.loaded_load_config
      !== undefined
    ) {
      selection.load_config = (
        model.loaded_load_config
      );
    }

    return selection;
  }

  if (
    savedSelection
    && JSON.stringify([
      savedSelection.provider_id,
      savedSelection.endpoint_url,
      savedSelection.model_key,
    ]) === discoveryKey
  ) {
    return savedSelection;
  }

  throw new Error(
    "The selected model is no longer available."
  );
}


async function refreshModels() {
  clearError(
    modelSettingsError
  );

  modelSettingsStatus.textContent = "";

  try {
    const payload = await fetchJSON(
      "/api/models"
    );

    if (!Array.isArray(payload.models)) {
      throw new Error(
        "Invalid model discovery response."
      );
    }

    discoveredModels = payload.models;

    renderModelSelections();
    renderModelProviderObservation();
    renderModelObservations();

  } catch (error) {
    discoveredModels = [];
    renderModelSelections();
    renderModelDiscoveryFailure(
      error
    );
    throw error;
  }
}


function speechProviderStatusLabel(
  status
) {
  const labels = {
    not_configured: "Not configured",
    unavailable: "Unreachable",
    not_ready: "Reachable · not ready",
    identity_mismatch: "Reachable · identity mismatch",
    ready: "Ready",
    invalid_configuration: "Configuration incomplete",
    invalid_response: "Reachable · invalid health response",
    status_unavailable: "Status unavailable",
  };

  return (
    labels[status]
    || status
    || "Unknown"
  );
}


function renderSpeechProviderObservation(
  status
) {
  if (
    !status
    || typeof status !== "object"
  ) {
    speechProviderObservation.textContent = (
      "Speech provider status is unavailable."
    );
    return;
  }

  const parts = [
    speechProviderStatusLabel(
      status.status
    ),
  ];

  if (status.endpoint_url) {
    parts.push(
      `Endpoint: ${status.endpoint_url}.`
    );
  }

  if (status.configured_model) {
    parts.push(
      `Configured model: ${status.configured_model}.`
    );
  }

  if (
    status.reported_model
    && status.reported_model
    !== status.configured_model
  ) {
    parts.push(
      `Reported model: ${status.reported_model}.`
    );
  }

  if (status.resource_id) {
    parts.push(
      `Resource: ${status.resource_id}.`
    );
  }

  const notes = (
    Array.isArray(status.notes)
      ? status.notes
      : []
  );

  notes.forEach(
    (note) => {
      if (
        typeof note === "string"
        && note.trim()
      ) {
        parts.push(
          note.trim()
        );
      }
    }
  );

  speechProviderObservation.textContent = (
    parts.join(" ")
  );
}


async function refreshSpeechProviderStatus() {
  const payload = await fetchJSON(
    "/api/speech/status"
  );

  if (
    !payload.speech
    || typeof payload.speech !== "object"
  ) {
    throw new Error(
      "Invalid speech provider status response."
    );
  }

  renderSpeechProviderObservation(
    payload.speech
  );
}


async function refreshSpeechProviderStatusSoft() {
  try {
    await refreshSpeechProviderStatus();
  } catch {
    speechProviderObservation.textContent = (
      "Speech provider status could not be checked."
    );
  }
}


function descriptorForSpeechProvider(
  providerId
) {
  return (
    availableSpeechProviders.find(
      (provider) => (
        provider.provider_id
        === providerId
      )
    )
    || null
  );
}


function populateSpeechProviders() {
  speechProvider.replaceChildren();

  const none = document.createElement(
    "option"
  );

  none.value = "";
  none.textContent = "Not configured";

  speechProvider.appendChild(
    none
  );

  availableSpeechProviders.forEach(
    (provider) => {
      const option = document.createElement(
        "option"
      );

      option.value = provider.provider_id;
      option.textContent = provider.display_name;

      speechProvider.appendChild(
        option
      );
    }
  );

  if (savedSpeechProvider) {
    speechProvider.value = (
      savedSpeechProvider.provider_id
    );
  }
}


function renderSpeechProviderSelection() {
  if (!savedSpeechProvider) {
    speechProvider.value = "";
    speechDeployment.value = "";
    speechEndpoint.value = "";
    speechProviderConfig.value = "{}";
    return;
  }

  speechProvider.value = (
    savedSpeechProvider.provider_id
  );

  speechDeployment.value = (
    savedSpeechProvider.deployment
    || ""
  );

  speechEndpoint.value = (
    savedSpeechProvider.endpoint_url
    || ""
  );

  speechProviderConfig.value = prettyJSON(
    savedSpeechProvider.config
  );
}


function applySpeechProviderDefault() {
  const providerId = speechProvider.value;

  if (!providerId) {
    speechDeployment.value = "";
    speechEndpoint.value = "";
    speechProviderConfig.value = "{}";
    return;
  }

  if (
    savedSpeechProvider
    && savedSpeechProvider.provider_id
    === providerId
  ) {
    renderSpeechProviderSelection();
    return;
  }

  const descriptor = (
    descriptorForSpeechProvider(
      providerId
    )
  );

  if (
    !descriptor
    || !descriptor.default_selection
  ) {
    speechDeployment.value = "";
    speechEndpoint.value = "";
    speechProviderConfig.value = "{}";
    return;
  }

  speechDeployment.value = (
    descriptor
    .default_selection
    .deployment
    || ""
  );

  speechEndpoint.value = (
    descriptor
    .default_selection
    .endpoint_url
    || ""
  );

  speechProviderConfig.value = prettyJSON(
    descriptor
    .default_selection
    .config
  );
}


async function loadSystemSetup() {
  clearError(
    modelProviderError
  );

  clearError(
    modelSettingsError
  );

  clearError(
    speechProviderError
  );

  const settingsPayload = await fetchJSON(
    "/api/settings"
  );

  const settings = (
    settingsPayload.settings
    || {}
  );

  savedModelProvider = (
    settings.model_provider
    || null
  );

  savedCreatorModel = (
    settings.creator_model
    || null
  );

  savedCreatorComputeResourceId = (
    settings.creator_compute_resource_id
    || null
  );

  savedChatModel = (
    settings.chat_model
    || null
  );

  savedSpeechProvider = (
    settings.speech_provider
    || null
  );

  fastSpeechToggle.checked = Boolean(
    settings.fast_speech
  );

  if (deploymentProfile) {
    deploymentProfile.value = (
      settings.deployment_profile
      || "auto"
    );
  }

const PROVIDER_HELP = {
  lmstudio: (
    "LM Studio serves models it has loaded locally. Discovery and "
    + "residency come from the LM Studio server, so the model must "
    + "be loaded in LM Studio before it can be selected."
  ),

  llamacpp: (
    "llama.cpp (llama-server) serves exactly one model per "
    + "endpoint. Discovery reads the served model and its context "
    + "window from the server; start llama-server yourself with "
    + "the model you want to use."
  ),

  vllm: (
    "vLLM serves one or more models from its endpoint. Discovery "
    + "lists what vLLM reports; the model must be loaded by vLLM "
    + "before it can be selected."
  ),
};


const PROVIDER_ENDPOINT_PLACEHOLDERS = {
  lmstudio: "http://127.0.0.1:1234",
  llamacpp: "http://127.0.0.1:8080",
  vllm: "http://127.0.0.1:8000",
};


function applyProviderHelp(providerId) {
  modelProviderHelp.textContent = (
    PROVIDER_HELP[providerId]
    || (
      "Custom OpenAI-compatible model server. Discovery speaks "
      + "the OpenAI-compatible API, so any server that serves it "
      + "works; the saved provider identity is preserved as-is."
    )
  );

  modelEndpoint.placeholder = (
    PROVIDER_ENDPOINT_PLACEHOLDERS[providerId]
    || "http://127.0.0.1:8000"
  );
}


  const savedProviderId = (
    savedModelProvider
      ? savedModelProvider.provider_id
      : "lmstudio"
  );

  // A saved provider identity with no matching option would be
  // silently dropped by the select and re-saved empty. Admit it
  // as its own option so the value round-trips honestly until
  // the picker lists it (M15 follow-up: expose llamacpp/vllm).
  if (
    savedProviderId
    && !modelProvider.querySelector(
      `option[value="${savedProviderId}"]`,
    )
  ) {
    const preserved = document.createElement("option");
    preserved.value = savedProviderId;
    preserved.textContent = `${savedProviderId} (saved)`;
    modelProvider.appendChild(preserved);
  }

  modelProvider.value = savedProviderId;

  applyProviderHelp(savedProviderId);

  modelDeployment.value = (
    savedModelProvider
      ? savedModelProvider.deployment || ""
      : ""
  );

  modelEndpoint.value = (
    savedModelProvider
      ? savedModelProvider.endpoint_url || ""
      : "http://127.0.0.1:1234"
  );

  modelProviderConfig.value = prettyJSON(
    savedModelProvider
      ? savedModelProvider.config
      : {}
  );

  const speechPayload = await fetchJSON(
    "/api/speech/providers"
  );

  if (
    !Array.isArray(
      speechPayload.providers
    )
  ) {
    throw new Error(
      "Invalid speech provider response."
    );
  }

  availableSpeechProviders = (
    speechPayload.providers
  );

  populateSpeechProviders();
  renderSpeechProviderSelection();
  renderQwenVoiceDesignPlacementSelection();

  await refreshSpeechProviderStatusSoft();

  try {
    await refreshHardware();
    hardwareStatus.textContent = (
      "Hardware refreshed."
    );
  } catch (error) {
    renderHardwareSnapshot(
      {
        system_memory: null,
        accelerators: [],
      }
    );

    showError(
      hardwareError,
      error.message
      || "Local hardware could not be checked."
    );
  }

  await refreshPerformanceRecommendationsSoft();

  try {
    await refreshModels();

    if (
      !savedCreatorModel
      && !savedChatModel
    ) {
      modelSettingsStatus.textContent = (
        "No model selections have been "
        + "saved yet."
      );
    }
  } catch (error) {
    discoveredModels = [];
    renderModelSelections();

    showError(
      modelSettingsError,
      error.message
      || "Models could not be discovered."
    );
  }
}


visionTestButton.addEventListener(
  "click",
  async () => {
    clearError(modelSettingsError);
    visionTestButton.disabled = true;
    visionTestButton.textContent = "Testing...";

    try {
      const result = await fetchJSON(
        "/api/vision-probe",
        { method: "POST" }
      );

      visionProbeVerdict = result.verdict || null;

      if (visionProbeVerdict === "yes") {
        visionStatus.textContent = (
          "Probe: this model accepted an image. Confirm to"
          + " enable image attachment."
        );
      } else if (visionProbeVerdict === "no") {
        visionStatus.textContent = (
          "Probe: this model rejected an image. Confirm to"
          + " keep it text-only."
        );
      } else {
        visionStatus.textContent = (
          "Probe inconclusive: the endpoint did not answer"
          + " clearly. Try again when the model is loaded."
        );
      }

      renderChatModelVisionRow();
    } catch (error) {
      showError(
        modelSettingsError,
        error.message
        || "The image-support test could not run."
      );
    } finally {
      visionTestButton.disabled = false;
      visionTestButton.textContent = "Test image support now";
    }
  }
);


visionConfirmYesButton.addEventListener(
  "click",
  async () => {
    clearError(modelSettingsError);

    try {
      await saveChatModelVisionSetting(true);
    } catch (error) {
      showError(
        modelSettingsError,
        error.message
        || "The vision setting could not be saved."
      );
    }
  }
);


visionConfirmNoButton.addEventListener(
  "click",
  async () => {
    clearError(modelSettingsError);

    try {
      await saveChatModelVisionSetting(false);
    } catch (error) {
      showError(
        modelSettingsError,
        error.message
        || "The vision setting could not be saved."
      );
    }
  }
);


visionClearButton.addEventListener(
  "click",
  async () => {
    clearError(modelSettingsError);

    try {
      await saveChatModelVisionSetting(null);
      visionProbeVerdict = null;
      renderChatModelVisionRow();
    } catch (error) {
      showError(
        modelSettingsError,
        error.message
        || "The vision setting could not be reset."
      );
    }
  }
);


modelProviderForm.addEventListener(
  "submit",
  async (event) => {
    event.preventDefault();

    clearError(
      modelProviderError
    );

    modelProviderStatus.textContent = "";

    const endpoint = (
      modelEndpoint.value.trim()
    );

    if (!endpoint) {
      showError(
        modelProviderError,
        "Enter the model server URL."
      );
      return;
    }

    let config;

    try {
      config = parseJSONObject(
        modelProviderConfig.value,
        "Model provider configuration"
      );
    } catch (error) {
      showError(
        modelProviderError,
        error.message
      );
      return;
    }

    const button = document.querySelector(
      "#save-model-provider"
    );

    button.disabled = true;

    try {
      const payload = await fetchJSON(
        "/api/settings",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            model_provider: {
              provider_id: modelProvider.value,
              deployment: (
                modelDeployment.value
                || null
              ),
              endpoint_url: endpoint,
              config,
            },
          }),
        }
      );

      savedModelProvider = (
        payload.settings.model_provider
      );

      modelProviderStatus.textContent = (
        "Saved."
      );

      try {
        await refreshModels();

        modelSettingsStatus.textContent = (
          "Model list refreshed from the "
          + "saved server."
        );
      } catch (error) {
        showError(
          modelSettingsError,
          error.message
          || "The saved model server could "
          + "not be queried."
        );
      }

    } catch (error) {
      showError(
        modelProviderError,
        error.message
        || "Model server settings could "
        + "not be saved."
      );

    } finally {
      button.disabled = false;
    }
  }
);


modelProvider.addEventListener(
  "change",
  () => {
    applyProviderHelp(modelProvider.value);
  },
);


modelDeployment.addEventListener(
  "change",
  () => {
    renderCreatorComputeResourceSelection();
  }
);


if (deploymentProfile) {
  deploymentProfile.addEventListener(
    "change",
    async () => {
      if (deploymentProfileStatus) {
        deploymentProfileStatus.textContent = "Saving...";
      }

      try {
        await fetchJSON(
          "/api/settings",
          {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
            },
            body: JSON.stringify({
              deployment_profile: deploymentProfile.value,
            }),
          }
        );

        if (deploymentProfileStatus) {
          deploymentProfileStatus.textContent = "Saved.";
        }

        await refreshCapability();
      } catch (error) {
        if (deploymentProfileStatus) {
          deploymentProfileStatus.textContent =
            error.message
            || "Could not save the deployment profile.";
        }
      }
    }
  );
}


creatorModel.addEventListener(
  "change",
  () => {
    renderCreatorComputeResourceSelection();
    renderModelObservations();
  }
);


chatModel.addEventListener(
  "change",
  () => {
    renderModelObservations();
  }
);


refreshModelsButton.addEventListener(
  "click",
  async () => {
    clearError(
      modelSettingsError
    );

    modelSettingsStatus.textContent = "";

    refreshModelsButton.disabled = true;

    try {
      await refreshModels();

      modelSettingsStatus.textContent = (
        "Model list refreshed."
      );

    } catch (error) {
      showError(
        modelSettingsError,
        error.message
        || "Models could not be discovered."
      );

    } finally {
      refreshModelsButton.disabled = false;
    }
  }
);


modelForm.addEventListener(
  "submit",
  async (event) => {
    event.preventDefault();

    clearError(
      modelSettingsError
    );

    modelSettingsStatus.textContent = "";

    const button = document.querySelector(
      "#save-model-settings"
    );

    button.disabled = true;

    try {
      const creatorSelection = (
        modelSelectionFor(
          creatorModel.value,
          savedCreatorModel
        )
      );

      const chatSelection = (
        modelSelectionFor(
          chatModel.value,
          savedChatModel
        )
      );

      let creatorComputeResourceId = null;

      if (
        creatorSelection
        && modelDeployment.value === "local"
      ) {
        if (
          creatorComputeResource.value
          === "__unselected__"
        ) {
          throw new Error(
            "Choose the compute resource intended "
            + "for the Creator model, or explicitly "
            + "choose no confirmed accelerator."
          );
        }

        creatorComputeResourceId = (
          creatorComputeResource.value
          || null
        );
      }

      const payload = await fetchJSON(
        "/api/settings",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            creator_model: creatorSelection,
            creator_compute_resource_id: (
              creatorComputeResourceId
            ),
            chat_model: chatSelection,
          }),
        }
      );

      savedCreatorModel = (
        payload.settings.creator_model
        || null
      );

      savedCreatorComputeResourceId = (
        payload
        .settings
        .creator_compute_resource_id
        || null
      );

      savedChatModel = (
        payload.settings.chat_model
        || null
      );

      renderModelSelections();

      modelSettingsStatus.textContent = (
        "Saved."
      );

    } catch (error) {
      showError(
        modelSettingsError,
        error.message
        || "Model selections could not "
        + "be saved."
      );

    } finally {
      button.disabled = false;
    }
  }
);


speechProvider.addEventListener(
  "change",
  () => {
    clearError(
      speechProviderError
    );

    speechProviderStatus.textContent = "";

    speechProviderObservation.textContent = (
      "Save these speech settings to check "
      + "the configured provider."
    );

    resetQwenVoiceDesignPlacementDraft();
    applySpeechProviderDefault();
    renderQwenVoiceDesignPlacementSelection();
  }
);


speechProviderConfig.addEventListener(
  "input",
  () => {
    speechProviderObservation.textContent = (
      "Save these speech settings to check "
      + "the configured provider."
    );

    renderQwenVoiceDesignPlacementSelection();
  }
);


speechEndpoint.addEventListener(
  "input",
  () => {
    speechProviderObservation.textContent = (
      "Save these speech settings to check "
      + "the configured provider."
    );
  }
);


speechDeployment.addEventListener(
  "change",
  () => {
    speechProviderObservation.textContent = (
      "Save these speech settings to check "
      + "the configured provider."
    );
  }
);


qwenVoiceDesignDeployment.addEventListener(
  "change",
  () => {
    qwenVoiceDesignDeploymentDraft = (
      qwenVoiceDesignDeployment.value
    );

    qwenVoiceDesignDeploymentDirty = true;

    renderQwenVoiceDesignExecutionTargetSelection();
  }
);


qwenVoiceDesignExecutionTarget.addEventListener(
  "change",
  () => {
    qwenVoiceDesignExecutionTargetDraft = (
      qwenVoiceDesignExecutionTarget.value
    );

    qwenVoiceDesignExecutionTargetDirty = true;

    renderQwenVoiceDesignComputeResourceSelection();
  }
);


qwenVoiceDesignComputeResource.addEventListener(
  "change",
  () => {
    qwenVoiceDesignResourceIdDraft = (
      qwenVoiceDesignComputeResource.value
    );

    qwenVoiceDesignResourceDirty = true;
  }
);


speechProviderForm.addEventListener(
  "submit",
  async (event) => {
    event.preventDefault();

    clearError(
      speechProviderError
    );

    speechProviderStatus.textContent = "";

    const button = document.querySelector(
      "#save-speech-provider"
    );

    button.disabled = true;

    try {
      let selection = null;

      if (speechProvider.value) {
        const descriptor = (
          descriptorForSpeechProvider(
            speechProvider.value
          )
        );

        if (!descriptor) {
          throw new Error(
            "The selected speech provider "
            + "is no longer available."
          );
        }

        const endpoint = (
          speechEndpoint.value.trim()
        );

        if (
          descriptor.endpoint_required
          && !endpoint
        ) {
          throw new Error(
            "Enter the speech provider "
            + "server URL."
          );
        }

        const config = parseJSONObject(
          speechProviderConfig.value,
          "Speech provider configuration"
        );

        if (
          speechProvider.value === "qwen"
          && config.voice_design
          && !Array.isArray(config.voice_design)
          && typeof config.voice_design === "object"
        ) {
          const configuredDeployment = (
            config.voice_design.deployment
          );

          if (
            configuredDeployment !== undefined
            && configuredDeployment !== null
            && configuredDeployment !== "local"
            && configuredDeployment !== "remote"
          ) {
            throw new Error(
              "Qwen Voice Design deployment must be "
              + "local, remote, or not declared."
            );
          }

          const configuredExecutionTarget = (
            config.voice_design.execution_target
          );

          if (
            configuredExecutionTarget !== undefined
            && configuredExecutionTarget !== null
            && configuredExecutionTarget !== "cpu"
            && configuredExecutionTarget !== "mps"
            && configuredExecutionTarget !== "accelerator"
          ) {
            throw new Error(
              "Qwen Voice Design execution target must "
              + "be CPU, Apple GPU (MPS), accelerator, "
              + "or not declared."
            );
          }

          const configuredResourceId = (
            config.voice_design.resource_id
          );

          if (
            configuredResourceId !== undefined
            && configuredResourceId !== null
            && (
              typeof configuredResourceId !== "string"
              || !configuredResourceId.trim()
            )
          ) {
            throw new Error(
              "Qwen Voice Design resource identity "
              + "must be a non-empty string or null."
            );
          }

          const voiceDesignDeployment = (
            qwenVoiceDesignDeployment.value
            || null
          );

          config.voice_design.deployment = (
            voiceDesignDeployment
          );

          if (voiceDesignDeployment === "local") {
            const executionTarget = (
              qwenVoiceDesignExecutionTarget.value
              || null
            );

            if (!executionTarget) {
              throw new Error(
                "Choose whether local Qwen Voice Design "
                + "uses CPU, Apple GPU (MPS), or an "
                + "accelerator."
              );
            }

            config.voice_design.execution_target = (
              executionTarget
            );

            if (executionTarget === "accelerator") {
              const resourceId = (
                qwenVoiceDesignComputeResource.value
              );

              if (
                !resourceId
                || resourceId === "__unselected__"
              ) {
                throw new Error(
                  "Choose the accelerator intended "
                  + "for Qwen Voice Design."
                );
              }

              const supportedAccelerator = (
                qwenVoiceDesignAccelerators().find(
                  (accelerator) => (
                    accelerator.resource_id
                    === resourceId
                  )
                )
              );

              if (!supportedAccelerator) {
                throw new Error(
                  "Choose an available NVIDIA "
                  + "accelerator for Qwen Voice Design."
                );
              }

              config.voice_design.resource_id = (
                resourceId
              );

            } else {
              config.voice_design.resource_id = null;
            }

          } else {
            config.voice_design.execution_target = null;
            config.voice_design.resource_id = null;
          }
        }

        selection = {
          provider_id: speechProvider.value,
          deployment: (
            speechDeployment.value
            || null
          ),
          endpoint_url: endpoint || null,
          config,
        };
      }

      const payload = await fetchJSON(
        "/api/settings",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            speech_provider: selection,
          }),
        }
      );

      savedSpeechProvider = (
        payload.settings.speech_provider
        || null
      );

      resetQwenVoiceDesignPlacementDraft();
      renderSpeechProviderSelection();
      renderQwenVoiceDesignPlacementSelection();

      speechProviderStatus.textContent = (
        "Saved."
      );

      await refreshSpeechProviderStatus();

    } catch (error) {
      showError(
        speechProviderError,
        error.message
        || "Speech provider settings "
        + "could not be saved."
      );

    } finally {
      button.disabled = false;
    }
  }
);


refreshHardwareButton.addEventListener(
  "click",
  async () => {
    clearError(
      hardwareError
    );

    hardwareStatus.textContent = "";
    refreshHardwareButton.disabled = true;

    try {
      await refreshHardware();

      hardwareStatus.textContent = (
        "Hardware refreshed."
      );

    } catch (error) {
      showError(
        hardwareError,
        error.message
        || "Local hardware could not be checked."
      );

    } finally {
      refreshHardwareButton.disabled = false;
    }
  }
);


refreshSpeechStatusButton.addEventListener(
  "click",
  async () => {
    clearError(
      speechProviderError
    );

    refreshSpeechStatusButton.disabled = true;

    try {
      await refreshSpeechProviderStatus();

    } catch (error) {
      showError(
        speechProviderError,
        error.message
        || "Speech provider status could not "
        + "be checked."
      );

    } finally {
      refreshSpeechStatusButton.disabled = false;
    }
  }
);


refreshRecommendationsButton.addEventListener(
  "click",
  async () => {
    refreshRecommendationsButton.disabled = true;

    try {
      await refreshPerformanceRecommendations();

      recommendationsStatus.textContent = (
        "Suggestions refreshed."
      );

    } catch (error) {
      showError(
        recommendationsError,
        error.message
        || "Performance suggestions "
        + "could not be refreshed."
      );

    } finally {
      refreshRecommendationsButton.disabled = false;
    }
  }
);


loadSystemSetup().catch(
  (error) => {
    showError(
      modelProviderError,
      error.message
      || "System Setup could not be loaded."
    );
  }
);


// ---- Fast speech (sentence-level chunking) ----

const fastSpeechToggle = document.querySelector(
  "#fast-speech-enabled"
);

fastSpeechToggle.addEventListener(
  "change",
  async () => {
    try {
      await fetchJSON(
        "/api/settings",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            fast_speech: fastSpeechToggle.checked,
          }),
        }
      );
    } catch (error) {
      fastSpeechToggle.checked = !fastSpeechToggle.checked;
      showError(
        speechProviderStatus,
        error.message
        || "Fast speech setting could not be saved."
      );
    }
  }
);


// ---- Network access (LAN gate) ----

const lanAccessToggle = document.querySelector(
  "#lan-access-enabled"
);

const networkAccessStatus = document.querySelector(
  "#network-access-status"
);

const networkAccessError = document.querySelector(
  "#network-access-error"
);

const networkAccessTokenDisplay = document.querySelector(
  "#network-access-token-display"
);

const generateTokenButton = document.querySelector(
  "#generate-access-token"
);

const revokeTokenButton = document.querySelector(
  "#revoke-access-token"
);


function setNetworkAccessStatus(text) {
  networkAccessStatus.textContent = text;
}


async function loadNetworkAccess() {
  try {
    const payload = await fetchJSON(
      "/api/network-access"
    );

    lanAccessToggle.checked = Boolean(
      payload.enabled
    );

    setNetworkAccessStatus(
      payload.has_token
        ? "An access token is active."
        : "No access token yet."
    );
  } catch (error) {
    showError(
      networkAccessError,
      error.message
      || "Network access status could not be loaded."
    );
  }
}


lanAccessToggle.addEventListener(
  "change",
  async () => {
    clearError(networkAccessError);
    setNetworkAccessStatus("");

    try {
      await fetchJSON(
        "/api/settings",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            lan_access_enabled: lanAccessToggle.checked,
          }),
        }
      );

      setNetworkAccessStatus(
        lanAccessToggle.checked
          ? "Network access will be allowed after the next start."
          : "Network access will stop after the next start."
      );
    } catch (error) {
      lanAccessToggle.checked = !lanAccessToggle.checked;
      showError(
        networkAccessError,
        error.message
        || "The network access setting could not be saved."
      );
    }
  }
);


generateTokenButton.addEventListener(
  "click",
  async () => {
    clearError(networkAccessError);
    setNetworkAccessStatus("");
    generateTokenButton.disabled = true;

    try {
      const payload = await fetchJSON(
        "/api/network-access/generate",
        { method: "POST" }
      );

      networkAccessTokenDisplay.textContent =
        "Access token (shown once): " + payload.token;
      networkAccessTokenDisplay.hidden = false;
      setNetworkAccessStatus("Token generated.");
    } catch (error) {
      showError(
        networkAccessError,
        error.message
        || "The access token could not be generated."
      );
    } finally {
      generateTokenButton.disabled = false;
    }
  }
);


revokeTokenButton.addEventListener(
  "click",
  async () => {
    clearError(networkAccessError);
    setNetworkAccessStatus("");
    revokeTokenButton.disabled = true;

    try {
      await fetchJSON(
        "/api/network-access/revoke",
        { method: "POST" }
      );

      networkAccessTokenDisplay.hidden = true;
      networkAccessTokenDisplay.textContent = "";
      setNetworkAccessStatus(
        "Access revoked. Existing devices are signed out."
      );
    } catch (error) {
      showError(
        networkAccessError,
        error.message
        || "Access could not be revoked."
      );
    } finally {
      revokeTokenButton.disabled = false;
    }
  }
);


const httpsEnabledToggle = document.querySelector(
  "#https-enabled"
);

const httpsCertHostsInput = document.querySelector(
  "#https-cert-hosts"
);

const generateCertButton = document.querySelector(
  "#generate-https-cert"
);

const revokeCertButton = document.querySelector(
  "#revoke-https-cert"
);

const downloadCaLink = document.querySelector(
  "#download-ca-cert"
);

const httpsAccessStatus = document.querySelector(
  "#https-access-status"
);

const httpsAccessInfo = document.querySelector(
  "#https-access-info"
);


function setHttpsStatus(text) {
  httpsAccessStatus.textContent = text;
}


function renderHttpsInfo(payload) {
  if (payload.has_cert && payload.hosts && payload.hosts.length) {
    httpsAccessInfo.hidden = false;
    httpsAccessInfo.textContent =
      "Certificate covers: "
      + payload.hosts.join(", ")
      + (payload.expires_at
        ? " (expires "
          + payload.expires_at.slice(0, 10)
          + ")"
        : "");
  } else {
    httpsAccessInfo.hidden = true;
    httpsAccessInfo.textContent = "";
  }

  downloadCaLink.hidden = !payload.has_ca;
}


async function loadHttpsAccess() {
  try {
    const payload = await fetchJSON(
      "/api/https-access"
    );

    httpsEnabledToggle.checked = Boolean(
      payload.enabled
    );

    if (payload.hosts && payload.hosts.length) {
      httpsCertHostsInput.value = payload.hosts
        .filter((host) => host !== "localhost" && host !== "127.0.0.1")
        .join(" ");
    }

    renderHttpsInfo(payload);
  } catch (error) {
    showError(
      networkAccessError,
      error.message
      || "HTTPS status could not be loaded."
    );
  }
}


httpsEnabledToggle.addEventListener(
  "change",
  async () => {
    clearError(networkAccessError);
    setHttpsStatus("");

    try {
      await fetchJSON(
        "/api/settings",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            https_enabled: httpsEnabledToggle.checked,
          }),
        }
      );

      setHttpsStatus(
        httpsEnabledToggle.checked
          ? "HTTPS will be served after the next start."
          : "HTTPS will stop after the next start."
      );
    } catch (error) {
      httpsEnabledToggle.checked = !httpsEnabledToggle.checked;
      showError(
        networkAccessError,
        error.message
        || "The HTTPS setting could not be saved."
      );
    }
  }
);


generateCertButton.addEventListener(
  "click",
  async () => {
    clearError(networkAccessError);
    setHttpsStatus("");
    generateCertButton.disabled = true;

    try {
      const payload = await fetchJSON(
        "/api/https-access/generate",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            hosts: httpsCertHostsInput.value,
          }),
        }
      );

      httpsCertHostsInput.value = payload.hosts
        .filter((host) => host !== "localhost" && host !== "127.0.0.1")
        .join(" ");

      setHttpsStatus(
        "Certificate generated. Download the device certificate "
        + "and install it on each device, then enable HTTPS above."
      );
      await loadHttpsAccess();
    } catch (error) {
      showError(
        networkAccessError,
        error.message
        || "The certificate could not be generated."
      );
    } finally {
      generateCertButton.disabled = false;
    }
  }
);


revokeCertButton.addEventListener(
  "click",
  async () => {
    clearError(networkAccessError);
    setHttpsStatus("");
    revokeCertButton.disabled = true;

    try {
      await fetchJSON(
        "/api/https-access/revoke",
        { method: "POST" }
      );

      setHttpsStatus("Certificates removed.");
      await loadHttpsAccess();
    } catch (error) {
      showError(
        networkAccessError,
        error.message
        || "The certificates could not be removed."
      );
    } finally {
      revokeCertButton.disabled = false;
    }
  }
);


loadNetworkAccess();
loadHttpsAccess();
