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


loadSettings();
