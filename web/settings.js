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

const identityForm = document.querySelector(
  "#image-identity-form"
);

const identityLora = document.querySelector(
  "#identity-lora"
);

const identityLoraOptions = document.querySelector(
  "#identity-lora-options"
);

const identityTrigger = document.querySelector(
  "#identity-trigger"
);

const identityStrength = document.querySelector(
  "#identity-strength"
);

const identityHair = document.querySelector(
  "#identity-hair"
);

const identityWardrobe = document.querySelector(
  "#identity-wardrobe"
);

const saveIdentityButton = document.querySelector(
  "#save-identity"
);

const clearIdentityButton = document.querySelector(
  "#clear-identity"
);

const identitySettingsStatus = document.querySelector(
  "#identity-settings-status"
);

const identitySettingsError = document.querySelector(
  "#identity-settings-error"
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



const savedMemoriesList = document.querySelector(
  "#saved-memories-list"
);

const savedMemoriesEmpty = document.querySelector(
  "#saved-memories-empty"
);

const savedMemoriesStatus = document.querySelector(
  "#saved-memories-status"
);

const savedMemoriesError = document.querySelector(
  "#saved-memories-error"
);

const allMemoriesDialog = document.querySelector(
  "#all-memories-dialog"
);

const allMemoriesList = document.querySelector(
  "#all-memories-list"
);

const allMemoriesEmpty = document.querySelector(
  "#all-memories-empty"
);

const allMemoriesError = document.querySelector(
  "#all-memories-error"
);

const allMemoriesSearch = document.querySelector(
  "#all-memories-search"
);

const allMemoriesCategory = document.querySelector(
  "#all-memories-category"
);

const allMemoriesSort = document.querySelector(
  "#all-memories-sort"
);

const allMemoriesCount = document.querySelector(
  "#all-memories-count"
);
const memoryReviewStatus = document.querySelector(
  "#memory-review-status"
);

const memoryReviewError = document.querySelector(
  "#memory-review-error"
);


let pendingMemories = [];

let savedUserMemories = [];


let allMemories = [];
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
        (typeof microphoneAccessBlockReason === "function"
          && microphoneAccessBlockReason())
        || "Browser microphone access "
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

  if (source === "user") {
    return "About you";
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


function setSavedMemoriesStatus(text) {
  savedMemoriesStatus.textContent = text;
}


function showSavedMemoriesError(text) {
  savedMemoriesError.textContent = text;
  savedMemoriesError.hidden = false;
}


function clearSavedMemoriesError() {
  savedMemoriesError.textContent = "";
  savedMemoriesError.hidden = true;
}


function buildSavedMemoryRow(memory) {
  const row = document.createElement("div");
  row.className = "saved-memory-row";

  const meta = document.createElement("span");
  meta.className = "saved-memory-meta";
  meta.textContent = `${memory.category} / ${memory.key}`;

  const value = document.createElement("span");
  value.className = "saved-memory-value";
  value.textContent = memory.value;

  const actions = document.createElement("span");
  actions.className = "saved-memory-actions";

  if (memory.source) {
    const sourceBadge = document.createElement("span");
    sourceBadge.className = "settings-count-badge";
    sourceBadge.textContent = memory.source;
    actions.appendChild(sourceBadge);
  }

  if (memory.status === "PENDING") {
    const badge = document.createElement("span");
    badge.className = "settings-count-badge";
    badge.textContent = "pending";
    actions.appendChild(badge);
  }

  const del = document.createElement("button");
  del.type = "button";
  del.className = "secondary-button";
  del.textContent = "Delete";
  del.dataset.memoryId = String(memory.memory_id);

  if (memory.source) {
    del.dataset.memorySource = memory.source;
  }

  actions.appendChild(del);

  row.append(meta, value, actions);
  return row;
}


function renderSavedUserMemories() {
  // The settings section is a review queue: only facts that have
  // been saved but not gone over (PENDING). Full browsing lives
  // in the all-memories dialog.
  const unreviewed = savedUserMemories.filter(
    (memory) => memory.status === "PENDING"
  );

  savedMemoriesList.textContent = "";
  savedMemoriesEmpty.hidden = unreviewed.length > 0;

  for (const memory of unreviewed) {
    savedMemoriesList.appendChild(
      buildSavedMemoryRow(memory)
    );
  }
}


function populateAllMemoriesCategories() {
  // Rebuild the category filter from the loaded rows, keeping the
  // current selection when it still exists.
  const previous = allMemoriesCategory.value;
  const categories = [...new Set(
    allMemories.map((memory) => memory.category)
  )].sort((left, right) =>
    String(left).localeCompare(String(right))
  );

  allMemoriesCategory.textContent = "";

  const all = document.createElement("option");
  all.value = "";
  all.textContent = "All categories";
  allMemoriesCategory.appendChild(all);

  for (const category of categories) {
    const option = document.createElement("option");
    option.value = category;
    option.textContent = category;
    allMemoriesCategory.appendChild(option);
  }

  const stillExists = categories.includes(previous);
  allMemoriesCategory.value = stillExists ? previous : "";
}


function filteredSortedMemories() {
  const term = allMemoriesSearch.value.trim().toLowerCase();
  const category = allMemoriesCategory.value;

  let memories = allMemories.filter((memory) => {
    if (category && memory.category !== category) {
      return false;
    }

    if (!term) {
      return true;
    }

    const haystack = [
      memory.category,
      memory.key,
      memory.value,
    ]
      .join(" ")
      .toLowerCase();

    return haystack.includes(term);
  });

  const sort = allMemoriesSort.value;

  if (sort === "newest" || sort === "oldest") {
    memories = [...memories].sort((left, right) => {
      const leftTime = String(left.created_at || "");
      const rightTime = String(right.created_at || "");
      const order = leftTime.localeCompare(rightTime);
      return sort === "newest" ? -order : order;
    });
  } else if (sort === "source") {
    memories = [...memories].sort((left, right) => {
      const bySource = String(left.source).localeCompare(
        String(right.source)
      );
      if (bySource !== 0) {
        return bySource;
      }
      return String(right.created_at || "").localeCompare(
        String(left.created_at || "")
      );
    });
  } else if (sort === "category") {
    memories = [...memories].sort((left, right) => {
      const byCategory = String(left.category).localeCompare(
        String(right.category)
      );
      if (byCategory !== 0) {
        return byCategory;
      }
      return String(left.key).localeCompare(String(right.key));
    });
  } else if (sort === "value") {
    memories = [...memories].sort((left, right) =>
      String(left.value).localeCompare(String(right.value))
    );
  }

  return memories;
}


function renderAllMemories() {
  populateAllMemoriesCategories();

  const memories = filteredSortedMemories();

  allMemoriesList.textContent = "";
  allMemoriesEmpty.hidden = memories.length > 0;

  allMemoriesEmpty.textContent =
    allMemories.length === 0
      ? "No saved memories yet."
      : "No memories match the current search or filter.";

  if (allMemories.length === 0) {
    allMemoriesCount.textContent = "";
  } else if (memories.length === allMemories.length) {
    allMemoriesCount.textContent =
      `${allMemories.length} memories`;
  } else {
    allMemoriesCount.textContent =
      `Showing ${memories.length} of ` +
      `${allMemories.length} memories`;
  }

  for (const memory of memories) {
    allMemoriesList.appendChild(
      buildSavedMemoryRow(memory)
    );
  }
}


for (const control of [
  allMemoriesSearch,
  allMemoriesCategory,
  allMemoriesSort,
]) {
  control.addEventListener("input", () => {
    renderAllMemories();
  });
}


async function loadSavedUserMemories() {
  clearSavedMemoriesError();

  try {
    const payload = await fetchJSON(
      "/api/memory/user"
    );

    if (!Array.isArray(payload.memories)) {
      throw new Error(
        "Invalid saved memories response."
      );
    }

    savedUserMemories = payload.memories;
    renderSavedUserMemories();

  } catch (error) {
    savedUserMemories = [];
    renderSavedUserMemories();
    showSavedMemoriesError(
      error.message
      || "Saved memories could not be loaded."
    );
  }
}


async function loadAllMemories() {
  try {
    const payload = await fetchJSON(
      "/api/memory/all"
    );

    if (!Array.isArray(payload.memories)) {
      throw new Error(
        "Invalid saved memories response."
      );
    }

    allMemories = payload.memories;
  } catch (error) {
    allMemories = [];
    allMemoriesError.textContent =
      error.message
      || "Saved memories could not be loaded.";
    allMemoriesError.hidden = false;
  }
}


async function deleteSavedMemory(button) {
  const memoryId = Number(button.dataset.memoryId);

  clearSavedMemoriesError();
  allMemoriesError.hidden = true;
  setSavedMemoriesStatus("");
  button.disabled = true;

  const source = button.dataset.memorySource || null;

  try {
    if (source) {
      await fetchJSON(
        "/api/memory/delete",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            source: source,
            memory_id: memoryId,
          }),
        }
      );
    } else {
      await fetchJSON(
        "/api/memory/user/delete",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            memory_id: memoryId,
          }),
        }
      );
    }

    savedUserMemories = savedUserMemories.filter(
      (candidate) => candidate.memory_id !== memoryId
    );

    allMemories = allMemories.filter(
      (candidate) =>
        !(source && candidate.source === source
          && candidate.memory_id === memoryId)
    );

    renderSavedUserMemories();
    renderAllMemories();
    setSavedMemoriesStatus("Fact deleted.");

    // The deleted row may have been the pending item the
    // review queue is showing; refresh both views.
    await loadMemoryReview();

  } catch (error) {
    button.disabled = false;
    showSavedMemoriesError(
      error.message
      || "Delete failed."
    );
  }
}


function attachSavedMemoryDeleteHandler(list) {
  list.addEventListener(
    "click",
    (event) => {
      const button = event.target.closest(
        "button[data-memory-id]"
      );

      if (!button) {
        return;
      }

      deleteSavedMemory(button);
    }
  );
}


attachSavedMemoryDeleteHandler(savedMemoriesList);
attachSavedMemoryDeleteHandler(allMemoriesList);


document.querySelector(
  "#open-all-memories"
).addEventListener(
  "click",
  async () => {
    allMemoriesError.hidden = true;
    await loadAllMemories();
    renderAllMemories();
    allMemoriesDialog.showModal();
  }
);


document.querySelector(
  "#close-all-memories"
).addEventListener(
  "click",
  () => {
    allMemoriesDialog.close();
  }
);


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

    await loadSavedUserMemories();
    await loadAllMemories();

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


function showIdentitySettingsError(message) {
  identitySettingsError.textContent = message;
  identitySettingsError.hidden = false;
}


function clearIdentitySettingsError() {
  identitySettingsError.textContent = "";
  identitySettingsError.hidden = true;
}


function setIdentitySettingsStatus(message) {
  identitySettingsStatus.textContent = message;
}


async function loadImageIdentity() {
  try {
    const payload = await fetchJSON(
      "/api/image-identity"
    );

    identityLora.value = payload.lora || "";
    identityTrigger.value = payload.trigger || "";
    identityStrength.value =
      payload.strength == null ? "" : payload.strength;
    identityHair.value = payload.hair || "";
    identityWardrobe.value = payload.wardrobe || "";

    clearIdentityButton.hidden = !payload.configured;

    const options = payload.available_loras || [];

    identityLoraOptions.textContent = "";

    for (const name of options) {
      const option = document.createElement("option");
      option.value = name;
      identityLoraOptions.appendChild(option);
    }
  } catch {
    // The card stays usable even if the status probe fails.
  }
}


identityForm.addEventListener(
  "submit",
  async (event) => {
    event.preventDefault();

    clearIdentitySettingsError();
    setIdentitySettingsStatus("");

    if (!identityLora.value.trim()) {
      showIdentitySettingsError(
        "The image model file is required."
      );
      return;
    }

    if (!identityTrigger.value.trim()) {
      showIdentitySettingsError(
        "The trigger phrase is required."
      );
      return;
    }

    saveIdentityButton.disabled = true;

    try {
      await fetchJSON("/api/image-identity", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          lora: identityLora.value.trim(),
          trigger: identityTrigger.value.trim(),
          strength: identityStrength.value,
          hair: identityHair.value,
          wardrobe: identityWardrobe.value,
        }),
      });

      setIdentitySettingsStatus("Saved.");
      clearIdentityButton.hidden = false;
    } catch (error) {
      showIdentitySettingsError(
        error.message
        || "Could not save the photo identity."
      );
    } finally {
      saveIdentityButton.disabled = false;
    }
  }
);


clearIdentityButton.addEventListener(
  "click",
  async () => {
    clearIdentitySettingsError();
    setIdentitySettingsStatus("");

    try {
      await fetchJSON("/api/image-identity", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ clear: true }),
      });

      identityLora.value = "";
      identityTrigger.value = "";
      identityStrength.value = "";
      identityHair.value = "";
      identityWardrobe.value = "";
      clearIdentityButton.hidden = true;
      setIdentitySettingsStatus("Cleared.");
    } catch (error) {
      showIdentitySettingsError(
        error.message
        || "Could not clear the photo identity."
      );
    }
  }
);


/* T6: emotive photos. Each mood may have its own portrait variant;
   the chat fades to the matching photo while that emotion is active. */
const emotionForm = document.querySelector(
  "#emotion-variants-form"
);

const emotionSelect = document.querySelector(
  "#emotion-select"
);

const emotionFile = document.querySelector(
  "#emotion-file"
);

const emotionPreview = document.querySelector(
  "#emotion-preview"
);

const saveEmotionButton = document.querySelector(
  "#save-emotion"
);

const emotionSettingsStatus = document.querySelector(
  "#emotion-settings-status"
);

const emotionSettingsError = document.querySelector(
  "#emotion-settings-error"
);

const emotionVariantList = document.querySelector(
  "#emotion-variant-list"
);


function showEmotionSettingsError(message) {
  emotionSettingsError.textContent = message;
  emotionSettingsError.hidden = false;
}


function clearEmotionSettingsError() {
  emotionSettingsError.textContent = "";
  emotionSettingsError.hidden = true;
}


function setEmotionSettingsStatus(message) {
  emotionSettingsStatus.textContent = message;
}


function showEmotionPreview(src) {
  emotionPreview.src = src;
  emotionPreview.hidden = false;
}


function hideEmotionPreview() {
  emotionPreview.removeAttribute("src");
  emotionPreview.hidden = true;
}


function renderEmotionVariantList(emotions) {
  emotionVariantList.textContent = "";

  for (const [emotion, format] of Object.entries(emotions)) {
    const item = document.createElement("li");

    const label = document.createElement("span");
    label.textContent = emotion;

    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "\u00d7";
    remove.title = `Remove the ${emotion} photo`;
    remove.dataset.emotion = emotion;

    item.append(label, remove);
    emotionVariantList.append(item);
  }
}


async function loadEmotionVariants() {
  try {
    const payload = await fetchJSON("/api/portrait");

    const labels = payload.emotion_labels || [];

    emotionSelect.textContent = "";

    for (const label of labels) {
      const option = document.createElement("option");
      option.value = label;
      option.textContent = label;
      emotionSelect.append(option);
    }

    renderEmotionVariantList(payload.emotions || {});
    refreshEmotionPreview();
  } catch {
    // The card stays usable even if the status probe fails.
  }
}


function refreshEmotionPreview() {
  const emotion = emotionSelect.value;

  if (!emotion) {
    hideEmotionPreview();
    return;
  }

  // The avatar route serves the variant when one exists; a companion
  // without one just sees the canon photo, which is harmless here.
  showEmotionPreview(
    `/api/avatar?e=${encodeURIComponent(emotion)}&t=${Date.now()}`
  );
}


emotionSelect.addEventListener(
  "change",
  () => {
    clearEmotionSettingsError();
    setEmotionSettingsStatus("");

    emotionFile.value = "";
    saveEmotionButton.disabled = true;

    refreshEmotionPreview();
  }
);


emotionFile.addEventListener(
  "change",
  () => {
    clearEmotionSettingsError();
    setEmotionSettingsStatus("");

    const file = emotionFile.files[0];

    saveEmotionButton.disabled = !file;

    if (file) {
      showEmotionPreview(
        URL.createObjectURL(file)
      );
    } else {
      refreshEmotionPreview();
    }
  }
);


emotionForm.addEventListener(
  "submit",
  async (event) => {
    event.preventDefault();

    clearEmotionSettingsError();
    setEmotionSettingsStatus("");

    const emotion = emotionSelect.value;
    const file = emotionFile.files[0];

    if (!emotion || !file) {
      showEmotionSettingsError(
        "Pick a mood and choose an image first."
      );
      return;
    }

    saveEmotionButton.disabled = true;

    try {
      await fetchJSON(
        `/api/portrait/emotion?emotion=${encodeURIComponent(emotion)}`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/octet-stream",
          },
          body: file,
        }
      );

      setEmotionSettingsStatus("Saved.");

      emotionFile.value = "";

      const payload = await fetchJSON("/api/portrait");
      renderEmotionVariantList(payload.emotions || {});
      refreshEmotionPreview();

    } catch (error) {
      showEmotionSettingsError(
        error.message
        || "Could not save the mood photo."
      );
    } finally {
      saveEmotionButton.disabled = !emotionFile.files[0];
    }
  }
);


emotionVariantList.addEventListener(
  "click",
  async (event) => {
    const button = event.target.closest("button[data-emotion]");

    if (!button) {
      return;
    }

    clearEmotionSettingsError();
    setEmotionSettingsStatus("");

    const emotion = button.dataset.emotion;

    try {
      await fetchJSON("/api/portrait/emotion/remove", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ emotion }),
      });

      const payload = await fetchJSON("/api/portrait");
      renderEmotionVariantList(payload.emotions || {});

      if (emotionSelect.value === emotion) {
        refreshEmotionPreview();
      }

      setEmotionSettingsStatus("Removed.");
    } catch (error) {
      showEmotionSettingsError(
        error.message
        || "Could not remove the mood photo."
      );
    }
  }
);


loadSettings();
loadMemoryReview();
loadSavedUserMemories();
loadPortrait();
loadImageIdentity();
loadEmotionVariants();


// ---- Proactive messaging ("Reaching out") -------------------------

const proactiveForm = document.getElementById(
  "proactive-settings-form"
);
const proactiveFixedList = document.getElementById(
  "proactive-fixed-list"
);

function setProactiveError(message) {
  const box = document.getElementById("proactive-error");
  box.textContent = message || "";
  box.hidden = !message;
}

function setProactiveStatus(message) {
  document.getElementById(
    "proactive-status"
  ).textContent = message || "";
}

function renderProactiveFixedRow(entry) {
  const row = document.createElement("div");
  row.className = "settings-device-row";

  const time = document.createElement("input");
  time.type = "time";
  time.className = "proactive-fixed-time";
  time.value = entry.time || "";

  const prompt = document.createElement("input");
  prompt.type = "text";
  prompt.className = "proactive-fixed-prompt";
  prompt.placeholder = "optional prompt";
  prompt.value = entry.prompt || "";

  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "secondary-button";
  remove.textContent = "Remove";
  remove.addEventListener("click", () => row.remove());

  row.append(time, prompt, remove);
  proactiveFixedList.appendChild(row);
}

async function loadProactive() {
  try {
    const settings = await fetchJSON("/api/proactive");

    document.getElementById(
      "proactive-enabled"
    ).checked = settings.enabled === true;

    document.getElementById(
      "proactive-initiative"
    ).value = settings.initiative || "medium";

    document.getElementById(
      "proactive-window-start"
    ).value = settings.window_start || "09:00";

    document.getElementById(
      "proactive-window-end"
    ).value = settings.window_end || "22:00";

    document.getElementById(
      "proactive-min-idle"
    ).value = settings.min_idle_minutes ?? 30;

    document.getElementById(
      "proactive-max-day"
    ).value = settings.max_per_day ?? 3;

    proactiveFixedList.replaceChildren();
    for (const entry of settings.fixed_times || []) {
      renderProactiveFixedRow(entry);
    }
  } catch (error) {
    setProactiveError(error.message);
  }
}

document.getElementById(
  "proactive-add-fixed"
).addEventListener("click", () => {
  renderProactiveFixedRow({ time: "", prompt: "" });
});

proactiveForm.addEventListener(
  "submit",
  async (event) => {
    event.preventDefault();
    setProactiveError("");
    setProactiveStatus("Saving...");

    const fixedTimes = [];
    for (const row of proactiveFixedList.children) {
      const time = row.querySelector(
        ".proactive-fixed-time"
      ).value;
      if (!time) {
        continue;
      }
      fixedTimes.push({
        time,
        prompt: row.querySelector(
          ".proactive-fixed-prompt"
        ).value.trim() || null,
      });
    }

    try {
      await fetchJSON("/api/proactive", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          enabled: document.getElementById(
            "proactive-enabled"
          ).checked,
          initiative: document.getElementById(
            "proactive-initiative"
          ).value,
          window_start: document.getElementById(
            "proactive-window-start"
          ).value,
          window_end: document.getElementById(
            "proactive-window-end"
          ).value,
          min_idle_minutes: Number(
            document.getElementById(
              "proactive-min-idle"
            ).value || 30
          ),
          max_per_day: Number(
            document.getElementById(
              "proactive-max-day"
            ).value || 3
          ),
          fixed_times: fixedTimes,
        }),
      });

      setProactiveStatus("Saved.");
      loadProactive();
    } catch (error) {
      setProactiveError(error.message);
      setProactiveStatus("");
    }
  }
);

loadProactive();
