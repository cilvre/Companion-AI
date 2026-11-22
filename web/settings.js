"use strict";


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


const portraitForm = document.querySelector(
  "#portrait-settings-form"
);

const portraitFile = document.querySelector(
  "#portrait-file"
);

const portraitPreview = document.querySelector(
  "#portrait-preview"
);

const savePortraitButton = document.querySelector(
  "#save-portrait"
);

const removePortraitButton = document.querySelector(
  "#remove-portrait"
);

const portraitSettingsStatus = document.querySelector(
  "#portrait-settings-status"
);

const portraitSettingsError = document.querySelector(
  "#portrait-settings-error"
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


function selectMicrophoneMode(mode) {
  const input = document.querySelector(
    `input[name="microphone_mode"]`
    + `[value="${mode}"]`
  );

  if (input) {
    input.checked = true;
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

    selectMicrophoneMode(
      settings.microphone_mode
    );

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



function showPortraitSettingsError(message) {
  portraitSettingsError.textContent = message;
  portraitSettingsError.hidden = false;
}


function clearPortraitSettingsError() {
  portraitSettingsError.textContent = "";
  portraitSettingsError.hidden = true;
}


function setPortraitSettingsStatus(message) {
  portraitSettingsStatus.textContent = message;
}


function showPortraitPreview(src) {
  portraitPreview.src = src;
  portraitPreview.hidden = false;
  removePortraitButton.hidden = false;
}


function hidePortraitPreview() {
  portraitPreview.removeAttribute("src");
  portraitPreview.hidden = true;
  removePortraitButton.hidden = true;
}


async function loadPortrait() {
  try {
    const payload = await fetchJSON(
      "/api/portrait"
    );

    if (payload.has_portrait) {
      // Cache-bust so a portrait saved in another tab shows up.
      showPortraitPreview(
        `${payload.avatar_url}?t=${Date.now()}`
      );
    } else {
      hidePortraitPreview();
    }
  } catch {
    // The card stays usable even if the status probe fails.
  }
}


portraitFile.addEventListener(
  "change",
  () => {
    clearPortraitSettingsError();
    setPortraitSettingsStatus("");

    const file = portraitFile.files[0];

    savePortraitButton.disabled = !file;

    if (file) {
      showPortraitPreview(
        URL.createObjectURL(file)
      );
    } else {
      loadPortrait();
    }
  }
);


portraitForm.addEventListener(
  "submit",
  async (event) => {
    event.preventDefault();

    clearPortraitSettingsError();
    setPortraitSettingsStatus("");

    const file = portraitFile.files[0];

    if (!file) {
      showPortraitSettingsError(
        "Choose an image first."
      );
      return;
    }

    savePortraitButton.disabled = true;

    try {
      const payload = await fetchJSON(
        "/api/portrait",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/octet-stream",
          },
          body: file,
        }
      );

      setPortraitSettingsStatus("Saved.");

      showPortraitPreview(
        `${payload.avatar_url}?t=${Date.now()}`
      );

      portraitFile.value = "";

    } catch (error) {
      showPortraitSettingsError(
        error.message
        || "Portrait upload failed."
      );

    } finally {
      savePortraitButton.disabled =
        !portraitFile.files[0];
    }
  }
);


removePortraitButton.addEventListener(
  "click",
  async () => {
    clearPortraitSettingsError();
    setPortraitSettingsStatus("");

    try {
      await fetchJSON(
        "/api/portrait/remove",
        { method: "POST" }
      );

      hidePortraitPreview();
      setPortraitSettingsStatus("Removed.");
    } catch (error) {
      showPortraitSettingsError(
        error.message
        || "Could not remove the portrait."
      );
    }
  }
);


loadSettings();
loadMemoryReview();
loadPortrait();
