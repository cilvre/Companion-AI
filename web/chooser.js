const chooserGrid = document.querySelector(
  "#chooser-grid"
);

const meetSomeoneNewCard = document.querySelector(
  "#meet-someone-new"
);

const meetSomeoneNewButton = document.querySelector(
  "#meet-someone-new-button"
);

const chooserStatus = document.querySelector(
  "#chooser-status"
);

const chooserError = document.querySelector(
  "#chooser-error"
);


const modelStatusDot = document.querySelector(
  "#model-status-dot"
);

const modelStatusSummary = document.querySelector(
  "#model-status-summary"
);

const modelStatusHost = document.querySelector(
  "#model-status-host"
);

const modelStatusEndpoint = document.querySelector(
  "#model-status-endpoint"
);

const modelStatusRequested = document.querySelector(
  "#model-status-requested"
);

const modelStatusLoaded = document.querySelector(
  "#model-status-loaded"
);

const modelStatusMessage = document.querySelector(
  "#model-status-message"
);

const modelCheckButton = document.querySelector(
  "#model-check-button"
);


let chooserBusy = false;
let modelReady = false;


function showChooserError(message) {
  chooserError.textContent = message;
  chooserError.hidden = false;
}


function clearChooserError() {
  chooserError.textContent = "";
  chooserError.hidden = true;
}


function updateChooserButtons() {
  document
    .querySelectorAll(".chooser-button")
    .forEach((button) => {
      button.disabled = (
        chooserBusy
        || !modelReady
      );
    });
}


function setChooserBusy(busy) {
  chooserBusy = busy;
  updateChooserButtons();
}


function modelValue(value) {
  if (
    typeof value === "string"
    && value.trim()
  ) {
    return value;
  }

  return "—";
}


function renderModelStatus(model) {
  modelReady = (
    model.ready === true
  );

  modelStatusDot.dataset.state = (
    model.state
    || (
      modelReady
        ? "ready"
        : "unavailable"
    )
  );

  if (modelReady) {
    modelStatusSummary.textContent = (
      "Ready"
    );
  } else if (
    model.state === "unchecked"
  ) {
    modelStatusSummary.textContent = (
      "Not checked yet"
    );
  } else {
    modelStatusSummary.textContent = (
      "Model unavailable"
    );
  }

  modelStatusHost.textContent = (
    modelValue(
      model.host
    )
  );

  modelStatusEndpoint.textContent = (
    modelValue(
      model.endpoint
    )
  );

  modelStatusRequested.textContent = (
    modelValue(
      model.requested_model
    )
  );

  modelStatusLoaded.textContent = (
    modelValue(
      model.reported_model
    )
  );

  if (model.message) {
    modelStatusMessage.textContent = (
      model.message
    );

    modelStatusMessage.hidden = false;
  } else {
    modelStatusMessage.textContent = "";
    modelStatusMessage.hidden = true;
  }

  updateChooserButtons();
}


function setModelChecking() {
  modelReady = false;

  modelStatusDot.dataset.state = (
    "checking"
  );

  modelStatusSummary.textContent = (
    "Checking configured model…"
  );

  modelStatusMessage.textContent = "";
  modelStatusMessage.hidden = true;

  modelCheckButton.disabled = true;

  updateChooserButtons();
}


async function checkModelReadiness() {
  setModelChecking();

  try {
    const response = await fetch(
      "/api/model/check",
      {
        method: "POST",
      }
    );

    const payload = await response.json();

    if (!response.ok) {
      throw new Error(
        payload.error
        || "Could not check model readiness."
      );
    }

    renderModelStatus(
      payload.model
    );
  } catch (error) {
    modelReady = false;

    modelStatusDot.dataset.state = (
      "unavailable"
    );

    modelStatusSummary.textContent = (
      "Model check failed"
    );

    modelStatusMessage.textContent = (
      error.message
      || "Could not check model readiness."
    );

    modelStatusMessage.hidden = false;

    updateChooserButtons();
  } finally {
    modelCheckButton.disabled = false;
  }
}


async function initializeModelStatus() {
  try {
    const response = await fetch(
      "/api/model/status",
      {
        cache: "no-store",
      }
    );

    const payload = await response.json();

    if (response.ok) {
      renderModelStatus(
        payload.model
      );
    }
  } catch (_error) {
    // The active readiness check below owns user-visible errors.
  }

  await checkModelReadiness();
}


function companionInitial(name) {
  const value = (
    typeof name === "string"
      ? name.trim()
      : ""
  );

  return (
    value
      ? value.charAt(0).toUpperCase()
      : "C"
  );
}


function wait(milliseconds) {
  return new Promise(
    (resolve) => {
      window.setTimeout(
        resolve,
        milliseconds
      );
    }
  );
}


async function waitForCompanionRuntime() {
  /*
   * Selection causes the bootstrap chooser server to stop and the
   * companion runtime to bind the same address. During that brief
   * handoff requests may fail or still reach the chooser.
   */
  for (
    let attempt = 0;
    attempt < 60;
    attempt += 1
  ) {
    await wait(150);

    try {
      const response = await fetch(
        "/api/state",
        {
          cache: "no-store",
        }
      );

      if (response.ok) {
        window.location.replace("/");
        return;
      }
    } catch (_error) {
      // Expected while the chooser socket is being replaced.
    }
  }

  throw new Error(
    "The companion was selected, but the "
    + "conversation interface did not start."
  );
}


async function selectCompanion(companion) {
  clearChooserError();
  setChooserBusy(true);

  chooserStatus.textContent = (
    `Starting ${companion.display_name}…`
  );

  try {
    const response = await fetch(
      "/api/select",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(
          {
            companion_id: companion.id,
          }
        ),
      }
    );

    const payload = await response.json();

    if (!response.ok) {
      throw new Error(
        payload.error
        || "Could not select companion."
      );
    }

    chooserStatus.textContent = (
      `Starting ${payload.selected.display_name}…`
    );

    await waitForCompanionRuntime();
  } catch (error) {
    chooserStatus.textContent = "";
    showChooserError(
      error.message
      || "Could not select companion."
    );
    setChooserBusy(false);
  }
}


function buildCompanionCard(companion) {
  const card = document.createElement(
    "article"
  );

  card.className = "chooser-card";

  const portrait = document.createElement(
    "div"
  );

  portrait.className = "chooser-card-portrait";

  if (companion.has_avatar) {
    const image = document.createElement(
      "img"
    );

    image.src = (
      "/api/avatar?companion_id="
      + encodeURIComponent(
        companion.id
      )
    );

    image.alt = "";
    portrait.appendChild(image);
  } else {
    const placeholder = document.createElement(
      "div"
    );

    placeholder.className = (
      "chooser-card-placeholder"
    );

    placeholder.textContent = (
      companionInitial(
        companion.display_name
      )
    );

    portrait.appendChild(
      placeholder
    );
  }

  const copy = document.createElement(
    "div"
  );

  copy.className = "chooser-card-copy";

  const name = document.createElement(
    "h2"
  );

  name.textContent = (
    companion.display_name
  );

  const subtitle = document.createElement(
    "p"
  );

  subtitle.textContent = "Local companion";

  copy.append(
    name,
    subtitle
  );

  const button = document.createElement(
    "button"
  );

  button.className = (
    "primary-button chooser-button"
  );

  button.type = "button";
  button.textContent = (
    `Talk with ${companion.display_name}`
  );

  button.disabled = (
    chooserBusy
    || !modelReady
  );

  button.addEventListener(
    "click",
    () => selectCompanion(
      companion
    )
  );

  card.append(
    portrait,
    copy,
    button
  );

  return card;
}


function draftDisplayName(draft) {
  if (
    typeof draft.display_name === "string"
    && draft.display_name.trim()
  ) {
    return draft.display_name.trim();
  }

  return "Unnamed companion";
}


function draftProgressPercent(draft) {
  const raw = Number(
    draft.progress
  );

  if (!Number.isFinite(raw)) {
    return 0;
  }

  return Math.round(
    Math.max(
      0,
      Math.min(
        1,
        raw
      )
    ) * 100
  );
}


function draftSavedLabel(value) {
  const date = new Date(
    value
  );

  if (
    Number.isNaN(
      date.getTime()
    )
  ) {
    return "Saved recently";
  }

  return (
    "Saved "
    + date.toLocaleString(
      [],
      {
        dateStyle: "medium",
        timeStyle: "short",
      }
    )
  );
}


async function resumeCreatorDraft(draft) {
  clearChooserError();
  setChooserBusy(true);

  const displayName = draftDisplayName(
    draft
  );

  chooserStatus.textContent = (
    `Opening ${displayName}…`
  );

  try {
    const response = await fetch(
      "/api/creator/resume",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(
          {
            draft_id: draft.draft_id,
          }
        ),
      }
    );

    const payload = await response.json();

    if (!response.ok) {
      if (payload.model) {
        renderModelStatus(
          payload.model
        );
      }

      throw new Error(
        payload.error
        || "Could not continue companion creation."
      );
    }

    window.location.assign(
      "/creator"
    );
  } catch (error) {
    chooserStatus.textContent = "";

    showChooserError(
      error.message
      || "Could not continue companion creation."
    );

    setChooserBusy(false);
  }
}


function buildCreatorDraftCard(draft) {
  const card = document.createElement(
    "article"
  );

  card.className = (
    "chooser-card chooser-draft-card"
  );

  const portrait = document.createElement(
    "div"
  );

  portrait.className = "chooser-card-portrait";

  const placeholder = document.createElement(
    "div"
  );

  placeholder.className = (
    "chooser-card-placeholder"
  );

  const displayName = draftDisplayName(
    draft
  );

  placeholder.textContent = companionInitial(
    displayName
  );

  portrait.appendChild(
    placeholder
  );

  const copy = document.createElement(
    "div"
  );

  copy.className = "chooser-card-copy";

  const name = document.createElement(
    "h2"
  );

  name.textContent = displayName;

  const subtitle = document.createElement(
    "p"
  );

  subtitle.textContent = "Continue creating";

  const progress = document.createElement(
    "p"
  );

  progress.textContent = (
    `${draft.stage_title} · `
    + `${draftProgressPercent(draft)}% complete`
  );

  const saved = document.createElement(
    "p"
  );

  saved.textContent = draftSavedLabel(
    draft.updated_at
  );

  copy.append(
    name,
    subtitle,
    progress,
    saved
  );

  const button = document.createElement(
    "button"
  );

  button.className = (
    "secondary-button chooser-button"
  );

  button.type = "button";
  button.textContent = "Continue creating";

  button.disabled = (
    chooserBusy
    || !modelReady
  );

  button.addEventListener(
    "click",
    () => resumeCreatorDraft(
      draft
    )
  );

  card.append(
    portrait,
    copy,
    button
  );

  return card;
}


async function loadCreatorDrafts() {
  try {
    const response = await fetch(
      "/api/creator/drafts",
      {
        cache: "no-store",
      }
    );

    const payload = await response.json();

    if (!response.ok) {
      throw new Error(
        payload.error
        || "Could not load unfinished creations."
      );
    }

    for (
      const draft
      of payload.drafts
    ) {
      chooserGrid.insertBefore(
        buildCreatorDraftCard(
          draft
        ),
        meetSomeoneNewCard
      );
    }
  } catch (error) {
    showChooserError(
      error.message
      || "Could not load unfinished creations."
    );
  }
}


async function loadCompanions() {
  clearChooserError();

  try {
    const response = await fetch(
      "/api/companions"
    );

    const payload = await response.json();

    if (!response.ok) {
      throw new Error(
        payload.error
        || "Could not load companions."
      );
    }

    for (
      const companion
      of payload.companions
    ) {
      chooserGrid.insertBefore(
        buildCompanionCard(
          companion
        ),
        (
          chooserGrid.querySelector(
            ".chooser-draft-card"
          )
          || meetSomeoneNewCard
        )
      );
    }

    if (
      payload.companions.length === 0
    ) {
      chooserStatus.textContent = (
        "No companions have been created yet."
      );
    }
  } catch (error) {
    showChooserError(
      error.message
      || "Could not load companions."
    );
  }
}


async function startCreator() {
  clearChooserError();
  setChooserBusy(true);

  chooserStatus.textContent = (
    "Preparing companion creator…"
  );

  try {
    const response = await fetch(
      "/api/creator/start",
      {
        method: "POST",
      }
    );

    const payload = await response.json();

    if (!response.ok) {
      if (payload.model) {
        renderModelStatus(
          payload.model
        );
      }

      throw new Error(
        payload.error
        || "Could not start companion creation."
      );
    }

    window.location.assign(
      "/creator"
    );
  } catch (error) {
    chooserStatus.textContent = "";

    showChooserError(
      error.message
      || "Could not start companion creation."
    );

    setChooserBusy(false);
  }
}


meetSomeoneNewButton.addEventListener(
  "click",
  startCreator
);

modelCheckButton.addEventListener(
  "click",
  checkModelReadiness
);


loadCompanions();
loadCreatorDrafts();
initializeModelStatus();
