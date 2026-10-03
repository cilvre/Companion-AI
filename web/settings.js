"use strict";


const modelForm = document.querySelector(
  "#model-settings-form"
);

const creatorModel = document.querySelector(
  "#creator-model"
);

const chatModel = document.querySelector(
  "#chat-model"
);

const refreshModelsButton = document.querySelector(
  "#refresh-models"
);

const modelSettingsStatus = document.querySelector(
  "#model-settings-status"
);

const modelSettingsError = document.querySelector(
  "#model-settings-error"
);


let discoveredModels = [];
let savedCreatorModel = null;
let savedChatModel = null;


const microphoneForm = document.querySelector(
  "#microphone-settings-form"
);

const microphoneDevice = document.querySelector(
  "#microphone-device"
);

const detectMicrophonesButton = (
  document.querySelector(
    "#detect-microphones"
  )
);

const settingsStatus = document.querySelector(
  "#settings-status"
);

const settingsError = document.querySelector(
  "#settings-error"
);


let savedMicrophoneDeviceId = null;
let savedOutputDeviceId = null;


const outputForm = document.querySelector(
  "#output-settings-form"
);

const outputDevice = document.querySelector(
  "#output-device"
);

const detectOutputsButton = document.querySelector(
  "#detect-outputs"
);

const outputSettingsStatus = document.querySelector(
  "#output-settings-status"
);

const outputSettingsError = document.querySelector(
  "#output-settings-error"
);


const startupForm = document.querySelector(
  "#startup-settings-form"
);

const defaultCompanion = document.querySelector(
  "#default-companion"
);

const startupDefaultField = document.querySelector(
  "#startup-default-field"
);

const startupSettingsStatus = document.querySelector(
  "#startup-settings-status"
);

const startupSettingsError = document.querySelector(
  "#startup-settings-error"
);


const pendingMemoryCount = document.querySelector(
  "#pending-memory-count"
);

const memoryReviewLoading = document.querySelector(
  "#memory-review-loading"
);

const memoryReviewEmpty = document.querySelector(
  "#memory-review-empty"
);

const memoryReviewCard = document.querySelector(
  "#memory-review-card"
);

const memoryReviewSource = document.querySelector(
  "#memory-review-source"
);

const memoryReviewCreated = document.querySelector(
  "#memory-review-created"
);

const memoryReviewCategory = document.querySelector(
  "#memory-review-category"
);

const memoryReviewKey = document.querySelector(
  "#memory-review-key"
);

const memoryReviewValue = document.querySelector(
  "#memory-review-value"
);

const memoryReviewEvidenceExchange = (
  document.querySelector(
    "#memory-review-evidence-exchange"
  )
);

const memoryReviewEvidenceUserTurn = (
  document.querySelector(
    "#memory-review-evidence-user-turn"
  )
);

const memoryReviewEvidenceCompanionTurn = (
  document.querySelector(
    "#memory-review-evidence-companion-turn"
  )
);

const memoryReviewEvidenceUser = (
  document.querySelector(
    "#memory-review-evidence-user"
  )
);

const memoryReviewEvidenceCompanion = (
  document.querySelector(
    "#memory-review-evidence-companion"
  )
);

const memoryReviewNoEvidence = (
  document.querySelector(
    "#memory-review-no-evidence"
  )
);

const rejectMemoryButton = document.querySelector(
  "#reject-memory"
);

const laterMemoryButton = document.querySelector(
  "#later-memory"
);

const rememberMemoryButton = document.querySelector(
  "#remember-memory"
);

const memoryReviewStatus = document.querySelector(
  "#memory-review-status"
);

const memoryReviewError = document.querySelector(
  "#memory-review-error"
);


let pendingMemories = [];
let memoryReviewBusy = false;


function showSettingsError(message) {
  settingsError.textContent = message;
  settingsError.hidden = false;
}


function clearSettingsError() {
  settingsError.textContent = "";
  settingsError.hidden = true;
}


function setSettingsStatus(message) {
  settingsStatus.textContent = message;
}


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

  return payload;
}


function showModelSettingsError(message) {
  modelSettingsError.textContent = message;
  modelSettingsError.hidden = false;
}


function clearModelSettingsError() {
  modelSettingsError.textContent = "";
  modelSettingsError.hidden = true;
}


function setModelSettingsStatus(message) {
  modelSettingsStatus.textContent = message;
}


function modelDiscoveryKey(model) {
  return JSON.stringify([
    model.provider_id,
    model.endpoint_url,
    model.model_key,
  ]);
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
  savedSelection,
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
      modelOptionLabel(
        model
      )
    );

    select.appendChild(
      option
    );
  });

  const savedDiscoveryKey = (
    savedSelection
    && savedSelection.provider_id
    && savedSelection.model_key
      ? modelDiscoveryKey(
        savedSelection
      )
      : null
  );

  if (
    savedDiscoveryKey
    && !models.some(
      (model) => (
        modelDiscoveryKey(
          model
        )
        === savedDiscoveryKey
      )
    )
  ) {
    const unavailable = document.createElement(
      "option"
    );

    unavailable.value = (
      savedDiscoveryKey
    );

    unavailable.textContent = (
      `${savedSelection.model_key} `
      + "· Previously selected "
      + "(unavailable)"
    );

    select.appendChild(
      unavailable
    );
  }

  select.value = (
    savedDiscoveryKey || ""
  );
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
}


function sameModelSelectionIdentity(
  model,
  savedSelection,
) {
  return Boolean(
    savedSelection
    && savedSelection.provider_id
    === model.provider_id
    && savedSelection.endpoint_url
    === model.endpoint_url
    && savedSelection.model_key
    === model.model_key
  );
}


function modelSelectionFor(
  discoveryKey,
  savedSelection,
) {
  if (!discoveryKey) {
    throw new Error(
      "Choose a model."
    );
  }

  const model = discoveredModels.find(
    (candidate) => (
      modelDiscoveryKey(
        candidate
      )
      === discoveryKey
    )
  );

  if (model) {
    const sameSavedModel = (
      sameModelSelectionIdentity(
        model,
        savedSelection
      )
    );

    return {
      provider_id: model.provider_id,
      endpoint_url: model.endpoint_url,
      model_key: model.model_key,
      instance_identifier: (
        model.loaded_instance_identifier
        || (
          sameSavedModel
            ? (
              savedSelection.instance_identifier
              || null
            )
            : null
        )
      ),
      load_config: (
        model.loaded_load_config
        || (
          sameSavedModel
            ? (
              savedSelection.load_config
              || null
            )
            : null
        )
      ),
    };
  }

  if (
    savedSelection
    && savedSelection.provider_id
    && savedSelection.model_key
    && modelDiscoveryKey(
      savedSelection
    )
    === discoveryKey
  ) {
    return savedSelection;
  }

  throw new Error(
    "The selected model is no longer available."
  );
}


async function loadModelSettings(
  settings,
) {
  clearModelSettingsError();
  setModelSettingsStatus("");

  savedCreatorModel = (
    settings.creator_model
    || null
  );

  savedChatModel = (
    settings.chat_model
    || null
  );

  const payload = await fetchJSON(
    "/api/models"
  );

  if (!Array.isArray(payload.models)) {
    throw new Error(
      "Invalid model list response."
    );
  }

  discoveredModels = (
    payload.models
  );

  renderModelSelections();

  if (
    savedCreatorModel === null
    && savedChatModel === null
  ) {
    setModelSettingsStatus(
      "No model selections have been saved yet."
    );
  }
}


function selectMicrophoneMode(mode) {
  const input = document.querySelector(
    `input[name="microphone_mode"]`
    + `[value="${mode}"]`
  );

  if (input) {
    input.checked = true;
  }
}


function showStartupSettingsError(message) {
  startupSettingsError.textContent = message;
  startupSettingsError.hidden = false;
}


function clearStartupSettingsError() {
  startupSettingsError.textContent = "";
  startupSettingsError.hidden = true;
}


function setStartupSettingsStatus(message) {
  startupSettingsStatus.textContent = message;
}


function selectedStartupMode() {
  const input = document.querySelector(
    'input[name="startup_companion_mode"]:checked'
  );

  return input ? input.value : null;
}


function updateStartupDefaultVisibility() {
  const usesDefault = (
    selectedStartupMode() === "default"
  );

  startupDefaultField.hidden = !usesDefault;
  defaultCompanion.disabled = !usesDefault;
}


function selectStartupMode(mode) {
  const input = document.querySelector(
    'input[name="startup_companion_mode"]'
    + `[value="${mode}"]`
  );

  if (input) {
    input.checked = true;
  }

  updateStartupDefaultVisibility();
}


function populateCompanions(
  companions,
  selectedCompanionId,
) {
  defaultCompanion.replaceChildren();

  const placeholder = document.createElement(
    "option"
  );

  placeholder.value = "";
  placeholder.textContent = "Choose a companion";

  defaultCompanion.appendChild(
    placeholder
  );

  companions.forEach((companion) => {
    const option = document.createElement(
      "option"
    );

    option.value = companion.id;
    option.textContent = companion.display_name;

    defaultCompanion.appendChild(
      option
    );
  });

  if (
    selectedCompanionId
    && !companions.some(
      (companion) => (
        companion.id === selectedCompanionId
      )
    )
  ) {
    const unavailable = document.createElement(
      "option"
    );

    unavailable.value = selectedCompanionId;

    unavailable.textContent = (
      "Previously selected companion "
      + "(unavailable)"
    );

    defaultCompanion.appendChild(
      unavailable
    );
  }

  defaultCompanion.value = (
    selectedCompanionId || ""
  );
}


async function loadStartupSettings(settings) {
  clearStartupSettingsError();
  setStartupSettingsStatus("");

  const payload = await fetchJSON(
    "/api/companions"
  );

  if (!Array.isArray(payload.companions)) {
    throw new Error(
      "Invalid companion list response."
    );
  }

  populateCompanions(
    payload.companions,
    settings.default_companion_id
  );

  selectStartupMode(
    settings.startup_companion_mode
  );

  if (
    settings.startup_companion_mode === "default"
    && settings.default_companion_id
    && !payload.companions.some(
      (companion) => (
        companion.id
        === settings.default_companion_id
      )
    )
  ) {
    setStartupSettingsStatus(
      "The saved default is unavailable. "
      + "The chooser will be shown at startup."
    );
  }
}


function populateMicrophones(
  devices,
  selectedDeviceId,
) {
  microphoneDevice.replaceChildren();

  const defaultOption = (
    document.createElement("option")
  );

  defaultOption.value = "";
  defaultOption.textContent = "System default";

  microphoneDevice.appendChild(
    defaultOption
  );

  const microphones = devices.filter(
    (device) => (
      device.kind === "audioinput"
      && device.deviceId !== "default"
    )
  );

  microphones.forEach(
    (device, index) => {
      const option = (
        document.createElement("option")
      );

      option.value = device.deviceId;

      option.textContent = (
        device.label
        || `Microphone ${index + 1}`
      );

      microphoneDevice.appendChild(
        option
      );
    }
  );

  if (
    selectedDeviceId
    && !microphones.some(
      (device) => (
        device.deviceId
        === selectedDeviceId
      )
    )
  ) {
    const unavailable = (
      document.createElement("option")
    );

    unavailable.value = selectedDeviceId;

    unavailable.textContent = (
      "Previously selected microphone "
      + "(unavailable)"
    );

    microphoneDevice.appendChild(
      unavailable
    );
  }

  microphoneDevice.value = (
    selectedDeviceId || ""
  );
}


async function enumerateMicrophones({
  requestPermission = false,
} = {}) {
  if (
    !navigator.mediaDevices
    || !navigator.mediaDevices.enumerateDevices
  ) {
    throw new Error(
      "Browser media-device discovery "
      + "is not available."
    );
  }

  if (requestPermission) {
    if (!navigator.mediaDevices.getUserMedia) {
      throw new Error(
        "Browser microphone access "
        + "is not available."
      );
    }

    const stream = (
      await navigator.mediaDevices.getUserMedia({
        audio: true,
      })
    );

    for (const track of stream.getTracks()) {
      track.stop();
    }
  }

  const devices = (
    await navigator.mediaDevices.enumerateDevices()
  );

  populateMicrophones(
    devices,
    savedMicrophoneDeviceId
  );
}


function showOutputSettingsError(message) {
  outputSettingsError.textContent = message;
  outputSettingsError.hidden = false;
}


function clearOutputSettingsError() {
  outputSettingsError.textContent = "";
  outputSettingsError.hidden = true;
}


function setOutputSettingsStatus(message) {
  outputSettingsStatus.textContent = message;
}


function populateOutputDevices(
  devices,
  selectedDeviceId,
) {
  outputDevice.replaceChildren();

  const defaultOption = (
    document.createElement("option")
  );

  defaultOption.value = "";
  defaultOption.textContent = "System default";

  outputDevice.appendChild(
    defaultOption
  );

  devices.forEach((device) => {
    const option = (
      document.createElement("option")
    );

    option.value = device.id;

    option.textContent = (
      device.is_virtual
        ? `${device.display_name} · Virtual`
        : device.display_name
    );

    outputDevice.appendChild(option);
  });

  if (
    selectedDeviceId
    && !devices.some(
      (device) => device.id === selectedDeviceId
    )
  ) {
    const unavailable = (
      document.createElement("option")
    );

    unavailable.value = selectedDeviceId;

    unavailable.textContent = (
      "Previously selected output "
      + "(unavailable)"
    );

    outputDevice.appendChild(
      unavailable
    );
  }

  outputDevice.value = (
    selectedDeviceId || ""
  );
}


async function enumerateOutputs() {
  const payload = await fetchJSON(
    "/api/audio/devices"
  );

  populateOutputDevices(
    payload.devices || [],
    savedOutputDeviceId
  );
}


function setMemoryReviewStatus(message) {
  memoryReviewStatus.textContent = message;
}


function showMemoryReviewError(message) {
  memoryReviewError.textContent = message;
  memoryReviewError.hidden = false;
}


function clearMemoryReviewError() {
  memoryReviewError.textContent = "";
  memoryReviewError.hidden = true;
}


function setMemoryReviewBusy(busy) {
  memoryReviewBusy = busy;

  rejectMemoryButton.disabled = busy;
  laterMemoryButton.disabled = busy;
  rememberMemoryButton.disabled = busy;
}


function memorySourceLabel(source) {
  if (source === "shared") {
    return "Shared experience";
  }

  return "Companion memory";
}


function formatMemoryCreatedAt(value) {
  if (!value) {
    return "";
  }

  const normalized = (
    value.includes("T")
      ? value
      : value.replace(" ", "T") + "Z"
  );

  const date = new Date(normalized);

  if (Number.isNaN(date.getTime())) {
    return value;
  }

  return date.toLocaleString(
    undefined,
    {
      dateStyle: "medium",
      timeStyle: "short",
    }
  );
}


function updatePendingMemoryCount() {
  const count = pendingMemories.length;

  pendingMemoryCount.textContent = (
    count === 1
      ? "1 pending"
      : `${count} pending`
  );
}


function renderMemoryReview() {
  updatePendingMemoryCount();

  if (!pendingMemories.length) {
    memoryReviewCard.hidden = true;
    memoryReviewEmpty.hidden = false;
    return;
  }

  memoryReviewEmpty.hidden = true;
  memoryReviewCard.hidden = false;

  const memory = pendingMemories[0];

  memoryReviewCard.classList.remove(
    "memory-review-card--companion",
    "memory-review-card--shared"
  );

  if (
    memory.source === "companion"
    || memory.source === "shared"
  ) {
    memoryReviewCard.classList.add(
      `memory-review-card--${memory.source}`
    );
  }

  memoryReviewSource.textContent = (
    memorySourceLabel(memory.source)
  );

  memoryReviewCreated.textContent = (
    formatMemoryCreatedAt(
      memory.created_at
    )
  );

  memoryReviewCategory.textContent = (
    memory.category
  );

  memoryReviewKey.textContent = (
    memory.key
  );

  memoryReviewValue.textContent = (
    memory.value
  );

  const userEvidence = (
    typeof memory.evidence_user_text === "string"
      ? memory.evidence_user_text.trim()
      : ""
  );

  const companionEvidence = (
    typeof memory.evidence_companion_text === "string"
      ? memory.evidence_companion_text.trim()
      : ""
  );

  const hasEvidence = Boolean(
    userEvidence || companionEvidence
  );

  memoryReviewEvidenceExchange.hidden = (
    !hasEvidence
  );

  memoryReviewNoEvidence.hidden = (
    hasEvidence
  );

  memoryReviewEvidenceUserTurn.hidden = (
    !userEvidence
  );

  memoryReviewEvidenceCompanionTurn.hidden = (
    !companionEvidence
  );

  memoryReviewEvidenceUser.textContent = (
    userEvidence
  );

  memoryReviewEvidenceCompanion.textContent = (
    companionEvidence
  );
}


async function loadMemoryReview() {
  clearMemoryReviewError();
  setMemoryReviewStatus("");

  memoryReviewLoading.hidden = false;
  memoryReviewCard.hidden = true;
  memoryReviewEmpty.hidden = true;

  try {
    const payload = await fetchJSON(
      "/api/memory/pending"
    );

    if (!Array.isArray(payload.pending)) {
      throw new Error(
        "Invalid pending memory response."
      );
    }

    pendingMemories = payload.pending;

    renderMemoryReview();

  } catch (error) {
    pendingMemories = [];
    updatePendingMemoryCount();

    showMemoryReviewError(
      error.message
      || "Pending memories could not be loaded."
    );

  } finally {
    memoryReviewLoading.hidden = true;
  }
}


function deferCurrentMemory() {
  if (
    memoryReviewBusy
    || !pendingMemories.length
  ) {
    return;
  }

  clearMemoryReviewError();

  if (pendingMemories.length === 1) {
    setMemoryReviewStatus(
      "Kept for later. It will remain pending."
    );
    return;
  }

  const memory = pendingMemories.shift();

  pendingMemories.push(memory);

  renderMemoryReview();

  setMemoryReviewStatus(
    "Kept for later."
  );
}


async function resolveCurrentMemory(action) {
  if (
    memoryReviewBusy
    || !pendingMemories.length
  ) {
    return;
  }

  clearMemoryReviewError();
  setMemoryReviewStatus("");

  const memory = pendingMemories[0];

  setMemoryReviewBusy(true);

  try {
    const payload = await fetchJSON(
      `/api/memory/pending/${action}`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          source: memory.source,
          memory_id: memory.memory_id,
        }),
      }
    );

    pendingMemories = pendingMemories.filter(
      (candidate) => !(
        candidate.source === memory.source
        && candidate.memory_id
        === memory.memory_id
      )
    );

    renderMemoryReview();

    setMemoryReviewStatus(
      action === "approve"
        ? "Memory approved."
        : "Memory rejected."
    );

    if (
      Number.isInteger(payload.pending_count)
      && payload.pending_count
      !== pendingMemories.length
    ) {
      await loadMemoryReview();
    }

  } catch (error) {
    showMemoryReviewError(
      error.message
      || "Memory review action failed."
    );

  } finally {
    setMemoryReviewBusy(false);
  }
}


async function loadSettings() {
  clearSettingsError();
  setSettingsStatus("");

  try {
    const payload = await fetchJSON(
      "/api/settings"
    );

    const settings = payload.settings;

    savedMicrophoneDeviceId = (
      settings.microphone_device_id
      || null
    );

    savedOutputDeviceId = (
      settings.output_device_id
      || null
    );

    selectMicrophoneMode(
      settings.microphone_mode
    );

    try {
      await loadModelSettings(
        settings
      );
    } catch (error) {
      discoveredModels = [];

      renderModelSelections();

      showModelSettingsError(
        error.message
        || "Models could not be discovered."
      );
    }

    try {
      await loadStartupSettings(
        settings
      );
    } catch (error) {
      showStartupSettingsError(
        error.message
        || "Companion startup settings "
        + "could not be loaded."
      );
    }

    try {
      await enumerateMicrophones();
    } catch {
      populateMicrophones(
        [],
        savedMicrophoneDeviceId
      );
    }

  } catch (error) {
    showSettingsError(error.message);
  }
}


refreshModelsButton.addEventListener(
  "click",
  async () => {
    clearModelSettingsError();
    setModelSettingsStatus("");

    refreshModelsButton.disabled = true;
    refreshModelsButton.textContent = (
      "Refreshing…"
    );

    try {
      const payload = await fetchJSON(
        "/api/models"
      );

      if (!Array.isArray(payload.models)) {
        throw new Error(
          "Invalid model list response."
        );
      }

      discoveredModels = (
        payload.models
      );

      renderModelSelections();

      setModelSettingsStatus(
        "Model list refreshed."
      );

    } catch (error) {
      showModelSettingsError(
        error.message
        || "Models could not be discovered."
      );

    } finally {
      refreshModelsButton.disabled = false;
      refreshModelsButton.textContent = (
        "Refresh models"
      );
    }
  }
);


modelForm.addEventListener(
  "submit",
  async (event) => {
    event.preventDefault();

    clearModelSettingsError();
    setModelSettingsStatus("");

    const saveButton = document.querySelector(
      "#save-model-settings"
    );

    saveButton.disabled = true;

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

      const payload = await fetchJSON(
        "/api/settings",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            creator_model: (
              creatorSelection
            ),
            chat_model: (
              chatSelection
            ),
          }),
        }
      );

      savedCreatorModel = (
        payload.settings.creator_model
        || null
      );

      savedChatModel = (
        payload.settings.chat_model
        || null
      );

      renderModelSelections();

      setModelSettingsStatus(
        "Saved."
      );

    } catch (error) {
      showModelSettingsError(
        error.message
        || "Model settings could not be saved."
      );

    } finally {
      saveButton.disabled = false;
    }
  }
);


detectMicrophonesButton.addEventListener(
  "click",
  async () => {
    clearSettingsError();
    setSettingsStatus("");

    detectMicrophonesButton.disabled = true;
    detectMicrophonesButton.textContent = (
      "Detecting…"
    );

    try {
      await enumerateMicrophones({
        requestPermission: true,
      });

      setSettingsStatus(
        "Microphones detected."
      );

    } catch (error) {
      showSettingsError(
        error.message
        || "Microphone detection failed."
      );

    } finally {
      detectMicrophonesButton.disabled = false;
      detectMicrophonesButton.textContent = (
        "Detect microphones"
      );
    }
  }
);


microphoneForm.addEventListener(
  "submit",
  async (event) => {
    event.preventDefault();

    clearSettingsError();
    setSettingsStatus("");

    const modeInput = document.querySelector(
      'input[name="microphone_mode"]:checked'
    );

    if (!modeInput) {
      showSettingsError(
        "Choose a microphone input mode."
      );
      return;
    }

    const saveButton = document.querySelector(
      "#save-microphone-settings"
    );

    saveButton.disabled = true;

    try {
      const payload = await fetchJSON(
        "/api/settings",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            microphone_mode: modeInput.value,
            microphone_device_id: (
              microphoneDevice.value || null
            ),
          }),
        }
      );

      savedMicrophoneDeviceId = (
        payload.settings.microphone_device_id
        || null
      );

      setSettingsStatus("Saved.");

    } catch (error) {
      showSettingsError(error.message);

    } finally {
      saveButton.disabled = false;
    }
  }
);


if (
  navigator.mediaDevices
  && navigator.mediaDevices.addEventListener
) {
  navigator.mediaDevices.addEventListener(
    "devicechange",
    async () => {
      try {
        await enumerateMicrophones();
      } catch {
        // Keep the last known selection visible.
      }
    }
  );
}


detectOutputsButton.addEventListener(
  "click",
  async () => {
    clearOutputSettingsError();
    setOutputSettingsStatus("");

    detectOutputsButton.disabled = true;
    detectOutputsButton.textContent = (
      "Detecting…"
    );

    try {
      await enumerateOutputs();

      setOutputSettingsStatus(
        "Outputs detected."
      );

    } catch (error) {
      showOutputSettingsError(
        error.message
        || "Output detection failed."
      );

    } finally {
      detectOutputsButton.disabled = false;
      detectOutputsButton.textContent = (
        "Detect outputs"
      );
    }
  }
);


outputForm.addEventListener(
  "submit",
  async (event) => {
    event.preventDefault();

    clearOutputSettingsError();
    setOutputSettingsStatus("");

    const saveButton = document.querySelector(
      "#save-output-settings"
    );

    saveButton.disabled = true;

    try {
      const payload = await fetchJSON(
        "/api/settings",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            output_device_id: (
              outputDevice.value || null
            ),
          }),
        }
      );

      savedOutputDeviceId = (
        payload.settings.output_device_id
        || null
      );

      setOutputSettingsStatus("Saved.");

    } catch (error) {
      showOutputSettingsError(
        error.message
      );

    } finally {
      saveButton.disabled = false;
    }
  }
);


rejectMemoryButton.addEventListener(
  "click",
  async () => {
    await resolveCurrentMemory(
      "reject"
    );
  }
);


laterMemoryButton.addEventListener(
  "click",
  deferCurrentMemory
);


rememberMemoryButton.addEventListener(
  "click",
  async () => {
    await resolveCurrentMemory(
      "approve"
    );
  }
);


document
  .querySelectorAll(
    'input[name="startup_companion_mode"]'
  )
  .forEach((input) => {
    input.addEventListener(
      "change",
      updateStartupDefaultVisibility
    );
  });


startupForm.addEventListener(
  "submit",
  async (event) => {
    event.preventDefault();

    clearStartupSettingsError();
    setStartupSettingsStatus("");

    const startupMode = selectedStartupMode();

    if (
      startupMode !== "choose"
      && startupMode !== "default"
    ) {
      showStartupSettingsError(
        "Choose a companion startup mode."
      );
      return;
    }

    const defaultCompanionId = (
      startupMode === "default"
        ? defaultCompanion.value || null
        : null
    );

    if (
      startupMode === "default"
      && !defaultCompanionId
    ) {
      showStartupSettingsError(
        "Choose a default companion."
      );
      return;
    }

    const saveButton = document.querySelector(
      "#save-startup-settings"
    );

    saveButton.disabled = true;

    try {
      const payload = await fetchJSON(
        "/api/settings",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            startup_companion_mode: startupMode,
            default_companion_id: (
              defaultCompanionId
            ),
          }),
        }
      );

      selectStartupMode(
        payload.settings.startup_companion_mode
      );

      defaultCompanion.value = (
        payload.settings.default_companion_id
        || ""
      );

      setStartupSettingsStatus(
        "Saved. This will take effect the next "
        + "time Companion AI starts."
      );

    } catch (error) {
      showStartupSettingsError(
        error.message
        || "Startup settings could not be saved."
      );

    } finally {
      saveButton.disabled = false;
    }
  }
);


loadSettings();
loadMemoryReview();
