"use strict";

let lastEntryId = 0;
let companionName = "Companion";
let submitting = false;

const transcript = document.querySelector(
  "#transcript"
);

const emptyState = document.querySelector(
  "#empty-state"
);

const thinkingRow = document.querySelector(
  "#thinking-row"
);

const thinkingName = document.querySelector(
  "#thinking-name"
);

const messageForm = document.querySelector(
  "#message-form"
);

const messageInput = document.querySelector(
  "#message-input"
);

const sendButton = document.querySelector(
  "#send-button"
);

const voiceToggle = document.querySelector(
  "#voice-toggle"
);

const volumeSlider = document.querySelector(
  "#volume-slider"
);

const volumeValue = document.querySelector(
  "#volume-value"
);

const onlineDot = document.querySelector(
  "#online-dot"
);

const uiError = document.querySelector(
  "#ui-error"
);


function showError(message) {
  uiError.textContent = message;
  uiError.hidden = false;
}


function clearError() {
  uiError.hidden = true;
  uiError.textContent = "";
}


function scrollTranscript() {
  transcript.scrollTop = transcript.scrollHeight;
}


function setThinking(enabled) {
  thinkingName.textContent = companionName;
  thinkingRow.hidden = !enabled;

  if (enabled) {
    emptyState.hidden = true;
    scrollTranscript();
  }
}


function updateVolumePresentation() {
  const value = Number(volumeSlider.value);

  volumeValue.textContent = `${value}%`;

  volumeSlider.disabled = !voiceToggle.checked;
}


function createMessageEntry(entry) {
  const row = document.createElement("div");
  row.className = `message-row ${entry.role}`;

  const column = document.createElement("div");
  column.className = "message-column";

  const name = document.createElement("div");
  name.className = "message-name";

  if (entry.role === "companion") {
    name.textContent = companionName;
  } else {
    name.textContent = "You";
  }

  const bubble = document.createElement("div");

  bubble.className = [
    "message-bubble",
    entry.role === "companion"
      ? "companion-bubble"
      : "user-bubble",
  ].join(" ");

  bubble.textContent = entry.text;

  column.appendChild(name);
  column.appendChild(bubble);
  row.appendChild(column);

  row.dataset.entryId = String(entry.id);

  return row;
}


function insertBeforeThinking(element) {
  transcript.insertBefore(
    element,
    thinkingRow
  );
}


function clearTemporaryMessages() {
  document
    .querySelectorAll("[data-temporary='true']")
    .forEach((node) => node.remove());
}


function addTemporaryUserMessage(text) {
  const entry = {
    role: "user",
    text,
    id: "temporary",
  };

  const row = createMessageEntry(entry);

  row.dataset.temporary = "true";

  insertBeforeThinking(row);

  emptyState.hidden = true;
  scrollTranscript();
}


async function fetchJSON(
  url,
  options = {}
) {
  const response = await fetch(
    url,
    options
  );

  let payload = null;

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


async function loadState() {
  try {
    const state = await fetchJSON(
      "/api/state"
    );

    onlineDot.classList.remove(
      "offline"
    );

    companionName = (
      state.companion.display_name
      || "Companion"
    );

    document.querySelector(
      "#sidebar-name"
    ).textContent = companionName;

    document.querySelector(
      "#header-name"
    ).textContent = companionName;

    thinkingName.textContent = (
      companionName
    );

    messageInput.placeholder = (
      `Type a message to ${companionName}…`
    );

    const avatar = document.querySelector(
      "#companion-avatar"
    );

    const placeholder = (
      document.querySelector(
        "#avatar-placeholder"
      )
    );

    if (state.companion.avatar_url) {
      if (
        avatar.getAttribute("src")
        !== state.companion.avatar_url
      ) {
        avatar.src = (
          state.companion.avatar_url
        );
      }

      avatar.alt = `${companionName} portrait`;
      avatar.hidden = false;
      placeholder.hidden = true;
    } else {
      avatar.hidden = true;
      placeholder.hidden = false;
      placeholder.textContent = (
        companionName.charAt(0).toUpperCase()
        || "C"
      );
    }

    voiceToggle.checked = (
      state.audio.voice_enabled
    );

    volumeSlider.value = String(
      Math.round(
        state.audio.volume * 100
      )
    );

    updateVolumePresentation();

  } catch {
    onlineDot.classList.add(
      "offline"
    );
  }
}


async function syncTranscript() {
  if (submitting) {
    return;
  }

  try {
    const payload = await fetchJSON(
      `/api/transcript?after=${lastEntryId}`
    );

    if (!payload.entries.length) {
      return;
    }

    for (const entry of payload.entries) {
      insertBeforeThinking(
        createMessageEntry(entry)
      );

      lastEntryId = Math.max(
        lastEntryId,
        entry.id
      );
    }

    emptyState.hidden = true;
    scrollTranscript();
  } catch (error) {
    showError(error.message);
  }
}


async function updateAudio(update) {
  const payload = await fetchJSON(
    "/api/audio",
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(update),
    }
  );

  voiceToggle.checked = (
    payload.audio.voice_enabled
  );

  volumeSlider.value = String(
    Math.round(
      payload.audio.volume * 100
    )
  );

  updateVolumePresentation();
}


messageForm.addEventListener(
  "submit",
  async (event) => {
    event.preventDefault();

    if (submitting) {
      return;
    }

    const text = messageInput.value.trim();

    if (!text) {
      return;
    }

    clearError();

    submitting = true;

    messageInput.value = "";
    messageInput.disabled = true;
    sendButton.disabled = true;

    addTemporaryUserMessage(text);
    setThinking(true);

    try {
      await fetchJSON(
        "/api/message",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            text,
          }),
        }
      );

      clearTemporaryMessages();
      setThinking(false);

      submitting = false;

      await syncTranscript();
    } catch (error) {
      clearTemporaryMessages();
      showError(error.message);
      submitting = false;
    } finally {
      setThinking(false);

      messageInput.disabled = false;
      sendButton.disabled = false;
      messageInput.focus();

      await loadState();
    }
  }
);


messageInput.addEventListener(
  "keydown",
  (event) => {
    if (
      event.key === "Enter"
      && !event.shiftKey
    ) {
      event.preventDefault();

      messageForm.requestSubmit();
    }
  }
);


messageInput.addEventListener(
  "input",
  () => {
    messageInput.style.height = "auto";

    messageInput.style.height = (
      `${Math.min(
        messageInput.scrollHeight,
        150
      )}px`
    );
  }
);


voiceToggle.addEventListener(
  "change",
  async () => {
    clearError();

    try {
      await updateAudio({
        voice_enabled: voiceToggle.checked,
      });
    } catch (error) {
      showError(error.message);
      await loadState();
    }
  }
);


volumeSlider.addEventListener(
  "input",
  updateVolumePresentation
);


volumeSlider.addEventListener(
  "change",
  async () => {
    clearError();

    try {
      await updateAudio({
        volume: (
          Number(volumeSlider.value)
          / 100
        ),
      });
    } catch (error) {
      showError(error.message);
      await loadState();
    }
  }
);


async function start() {
  await loadState();
  await syncTranscript();

  messageInput.focus();

  window.setInterval(
    loadState,
    600
  );

  window.setInterval(
    syncTranscript,
    1000
  );
}


start();
