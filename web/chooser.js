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

const chooserTrash = document.querySelector(
  "#chooser-trash"
);

const chooserTrashToggle = document.querySelector(
  "#chooser-trash-toggle"
);

const chooserTrashList = document.querySelector(
  "#chooser-trash-list"
);

const chooserManageButton = document.querySelector(
  "#chooser-manage"
);

const chooserImportButton = document.querySelector(
  "#chooser-import"
);

let manageMode = false;

const bundleImportDialog = document.querySelector(
  "#bundle-import-dialog"
);

const bundleImportFile = document.querySelector(
  "#bundle-import-file"
);

const bundleImportFileInfo = document.querySelector(
  "#bundle-import-file-info"
);

const bundleImportPassphraseRow = document.querySelector(
  "#bundle-import-passphrase-row"
);

const bundleImportPassphrase = document.querySelector(
  "#bundle-import-passphrase"
);

const bundleImportStatus = document.querySelector(
  "#bundle-import-status"
);

const bundleImportCancelButton = document.querySelector(
  "#bundle-import-cancel"
);

const bundleImportConfirmButton = document.querySelector(
  "#bundle-import-confirm"
);

const bundleExportDialog = document.querySelector(
  "#bundle-export-dialog"
);

const bundleExportName = document.querySelector(
  "#bundle-export-name"
);

const bundleExportScopeBase = document.querySelector(
  "#bundle-export-scope-base"
);

const bundleExportScopeFull = document.querySelector(
  "#bundle-export-scope-full"
);

const bundleExportPassphraseRow = document.querySelector(
  "#bundle-export-passphrase-row"
);

const bundleExportPassphrase = document.querySelector(
  "#bundle-export-passphrase"
);

const bundleExportStatus = document.querySelector(
  "#bundle-export-status"
);

const bundleExportCancelButton = document.querySelector(
  "#bundle-export-cancel"
);

const bundleExportConfirmButton = document.querySelector(
  "#bundle-export-confirm"
);

const deleteDraftDialog = document.querySelector(
  "#creator-draft-delete-dialog"
);

const deleteDraftMessage = document.querySelector(
  "#creator-draft-delete-message"
);

const keepDraftButton = document.querySelector(
  "#creator-draft-delete-cancel"
);

const confirmDeleteDraftButton = document.querySelector(
  "#creator-draft-delete-confirm"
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
let pendingDeleteDraft = null;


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

  const remove = document.createElement(
    "button"
  );

  remove.className = "chooser-card-delete";
  remove.type = "button";
  remove.textContent = "Delete";
  remove.title = (
    "Move "
    + companion.display_name
    + " to the trash (recoverable)"
  );
  remove.disabled = chooserBusy;
  remove.hidden = !manageMode;
  remove.addEventListener(
    "click",
    () => deleteCompanion(companion, card)
  );

  const exportButton = document.createElement(
    "button"
  );

  exportButton.className = "chooser-card-export";
  exportButton.type = "button";
  exportButton.textContent = "Export";
  exportButton.title = (
    "Download "
    + companion.display_name
    + " as a bundle file"
  );
  exportButton.disabled = chooserBusy;
  exportButton.hidden = !manageMode;
  exportButton.addEventListener(
    "click",
    () => openExportDialog(companion)
  );

  // Manage-mode actions sit side by side under the main button.
  const actionsRow = document.createElement(
    "div"
  );

  actionsRow.className = "chooser-card-actions";
  actionsRow.hidden = !manageMode;
  actionsRow.append(
    remove,
    exportButton
  );

  // The per-button hidden flags are superseded by the row's.
  remove.hidden = false;
  exportButton.hidden = false;

  card.append(
    portrait,
    copy,
    button,
    actionsRow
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


function closeDeleteDraftDialog() {
  pendingDeleteDraft = null;

  if (deleteDraftDialog.open) {
    deleteDraftDialog.close();
  }
}


function requestDeleteCreatorDraft(
  draft,
  card
) {
  clearChooserError();

  const named = (
    typeof draft.display_name === "string"
    && draft.display_name.trim()
  );

  if (named) {
    deleteDraftMessage.textContent = (
      "Deleting permanently removes the unfinished "
      + `creation for “${draft.display_name.trim()}”. `
      + "You won’t be able to continue from where "
      + "you left off."
    );
  } else {
    deleteDraftMessage.textContent = (
      "Deleting permanently removes this unfinished "
      + "companion. You won’t be able to continue "
      + "from where you left off."
    );
  }

  pendingDeleteDraft = {
    draft,
    card,
  };

  confirmDeleteDraftButton.disabled = false;

  deleteDraftDialog.showModal();
}


async function deleteCreatorDraft() {
  if (!pendingDeleteDraft) {
    return;
  }

  const pending = pendingDeleteDraft;

  confirmDeleteDraftButton.disabled = true;

  try {
    const response = await fetch(
      "/api/creator/drafts/delete",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(
          {
            draft_id: pending.draft.draft_id,
          }
        ),
      }
    );

    const payload = await response.json();

    if (!response.ok) {
      throw new Error(
        payload.error
        || "Could not delete unfinished creation."
      );
    }

    if (
      !payload.deleted
      || payload.deleted.draft_id
      !== pending.draft.draft_id
    ) {
      throw new Error(
        "Draft deletion returned an unexpected result."
      );
    }

    pending.card.remove();

    closeDeleteDraftDialog();

    chooserStatus.textContent = (
      "Unfinished creation deleted."
    );
  } catch (error) {
    confirmDeleteDraftButton.disabled = false;

    showChooserError(
      error.message
      || "Could not delete unfinished creation."
    );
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

  const actions = document.createElement(
    "div"
  );

  actions.className = "chooser-draft-actions";

  const continueButton = document.createElement(
    "button"
  );

  continueButton.className = (
    "secondary-button chooser-button"
  );

  continueButton.type = "button";
  continueButton.textContent = "Continue creating";

  continueButton.disabled = (
    chooserBusy
    || !modelReady
  );

  continueButton.addEventListener(
    "click",
    () => resumeCreatorDraft(
      draft
    )
  );

  const deleteButton = document.createElement(
    "button"
  );

  deleteButton.className = (
    "chooser-draft-delete"
  );

  deleteButton.type = "button";
  deleteButton.textContent = "Delete draft";

  deleteButton.addEventListener(
    "click",
    () => requestDeleteCreatorDraft(
      draft,
      card
    )
  );

  actions.append(
    continueButton,
    deleteButton
  );

  card.append(
    portrait,
    copy,
    actions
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

  // This may run again after a restore, so drop the previously
  // rendered companion cards first (the new-companion card and
  // draft cards are positioned separately and stay).
  document.querySelectorAll(
    "#chooser-grid .chooser-card:not(.chooser-new-card):not(.chooser-draft-card)"
  ).forEach((card) => card.remove());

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


keepDraftButton.addEventListener(
  "click",
  closeDeleteDraftDialog
);

confirmDeleteDraftButton.addEventListener(
  "click",
  deleteCreatorDraft
);

deleteDraftDialog.addEventListener(
  "cancel",
  () => {
    pendingDeleteDraft = null;
  }
);


meetSomeoneNewButton.addEventListener(
  "click",
  startCreator
);

modelCheckButton.addEventListener(
  "click",
  checkModelReadiness
);

const modelDetailsToggle = document.querySelector(
  "#model-details-toggle"
);

if (modelDetailsToggle) {
  // Touch devices have no hover, so the Details button is their
  // route to the host/endpoint fields. Pointer devices reveal the
  // same fields on hover and never see this button.
  modelDetailsToggle.addEventListener(
    "click",
    () => {
      const panel = modelDetailsToggle.closest(
        ".model-status-panel"
      );

      if (!panel) {
        return;
      }

      const open = panel.classList.toggle(
        "details-open"
      );

      modelDetailsToggle.setAttribute(
        "aria-expanded",
        open ? "true" : "false"
      );

      modelDetailsToggle.textContent = open
        ? "Hide details"
        : "Details";
    }
  );
}


const rememberLastCheckbox = document.querySelector(
  "#remember-last-companion"
);

async function loadStartupPreference() {
  if (!rememberLastCheckbox) {
    return;
  }
  try {
    const response = await fetch(
      "/api/startup-preference",
      { cache: "no-store" }
    );
    if (!response.ok) {
      return;
    }
    const payload = await response.json();
    rememberLastCheckbox.checked = Boolean(
      payload.remember_last_companion
    );
  } catch (_error) {
    // Preference lookup is cosmetic on the chooser; a failure just
    // leaves the checkbox unchecked.
  }
}

if (rememberLastCheckbox) {
  rememberLastCheckbox.addEventListener(
    "change",
    async () => {
      try {
        const response = await fetch(
          "/api/startup-preference",
          {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
            },
            body: JSON.stringify({
              remember_last_companion:
                rememberLastCheckbox.checked,
            }),
          }
        );
        if (!response.ok) {
          throw new Error("could not save");
        }
      } catch (_error) {
        rememberLastCheckbox.checked =
          !rememberLastCheckbox.checked;
      }
    }
  );
}

async function deleteCompanion(companion, card) {
  // Companion deletion is recoverable from the trash, so a light
  // confirm is enough (no typed-name gate).
  const ok = window.confirm(
    `Move ${companion.display_name} to the trash? `
    + "You can restore them from the trash later."
  );
  if (!ok) {
    return;
  }

  clearChooserError();
  chooserBusy = true;

  try {
    const response = await fetch(
      "/api/companion/delete",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ companion_id: companion.id }),
      }
    );

    const payload = await response.json();

    if (!response.ok) {
      throw new Error(
        payload.error || "Could not delete the companion."
      );
    }

    card.remove();

    if (payload.was_selected) {
      // The active companion is gone; the page has no chat to
      // return to, so a reload lands cleanly on the chooser.
      window.location.reload();
      return;
    }

    chooserStatus.textContent = (
      `${companion.display_name} moved to the trash.`
    );

    loadTrash();
  } catch (error) {
    showChooserError(
      error.message || "Could not delete the companion."
    );
  } finally {
    chooserBusy = false;
  }
}


function buildTrashRow(entry) {
  const row = document.createElement("div");
  row.className = "chooser-trash-row";
  let pendingTrashNote = null;

  const label = document.createElement("span");
  label.className = "chooser-trash-name";
  label.textContent = entry.display_name || entry.id;

  const restore = document.createElement("button");
  restore.className = "chooser-trash-action";
  restore.type = "button";
  restore.textContent = "Restore";
  restore.addEventListener("click", async () => {
    restore.disabled = true;
    try {
      const response = await fetch(
        "/api/companion/restore",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ companion_id: entry.id }),
        }
      );
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(
          payload.error || "Could not restore the companion."
        );
      }
      row.remove();
      loadCompanions();
      loadTrash();
      chooserStatus.textContent = (
        `${entry.display_name || entry.id} restored.`
      );
    } catch (error) {
      restore.disabled = false;
      showChooserError(
        error.message || "Could not restore the companion."
      );
    }
  });

  const purge = document.createElement("button");
  purge.className = "chooser-trash-action chooser-trash-purge";
  purge.type = "button";
  purge.textContent = "Delete forever";

  if (!entry.purge_available) {
    // The 30-day recovery window is enforced server-side too;
    // the UI just makes the wait visible instead of failing.
    purge.disabled = true;
    purge.title = (
      "Permanent deletion unlocks in "
      + (entry.purge_available_in_days ?? 30)
      + " day(s)"
    );

    const note = document.createElement("span");
    note.className = "chooser-trash-note";
    note.textContent =
      "recoverable for "
      + (entry.purge_available_in_days ?? 30)
      + " more day(s)";
    pendingTrashNote = note;
  }

  purge.addEventListener("click", async () => {
    const ok = window.confirm(
      `Delete ${entry.display_name || entry.id} forever? `
      + "This cannot be undone."
    );
    if (!ok) {
      return;
    }
    purge.disabled = true;
    try {
      const response = await fetch(
        "/api/companion/purge",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ companion_id: entry.id }),
        }
      );
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(
          payload.error || "Could not delete forever."
        );
      }
      row.remove();
      if (!chooserTrashList.querySelector(".chooser-trash-row")) {
        chooserTrash.hidden = true;
      }
    } catch (error) {
      purge.disabled = false;
      showChooserError(
        error.message || "Could not delete forever."
      );
    }
  });

  row.append(label, restore, purge);

  if (pendingTrashNote) {
    row.append(pendingTrashNote);
  }

  return row;
}


async function loadTrash() {
  if (!chooserTrash || !chooserTrashList) {
    return;
  }

  try {
    const response = await fetch("/api/trash");
    const payload = await response.json();
    if (!response.ok) {
      return;
    }

    const rows = Array.isArray(payload.trash)
      ? payload.trash
      : [];

    chooserTrashList.replaceChildren();

    for (const entry of rows) {
      chooserTrashList.appendChild(
        buildTrashRow(entry)
      );
    }

    if (rows.length === 0) {
      chooserTrash.hidden = true;
      return;
    }

    chooserTrash.hidden = false;
    chooserTrashToggle.textContent = (
      `Trash (${rows.length})`
    );
  } catch (_error) {
    // Trash listing is auxiliary; a failure hides the panel.
    chooserTrash.hidden = true;
  }
}


function setManageMode(on) {
  manageMode = on;

  if (chooserManageButton) {
    chooserManageButton.setAttribute(
      "aria-pressed",
      on ? "true" : "false"
    );
    chooserManageButton.textContent = on ? "Done" : "Manage";
  }

  document.querySelectorAll(
    ".chooser-card-actions"
  ).forEach((row) => {
    row.hidden = !on;
  });

  if (chooserImportButton) {
    chooserImportButton.hidden = !on;
  }

  if (on && chooserTrashList && chooserTrash
      && !chooserTrash.hidden) {
    // Entering manage mode opens the trash panel when entries
    // exist, so restore is one click away.
    chooserTrashList.hidden = false;
    if (chooserTrashToggle) {
      chooserTrashToggle.setAttribute(
        "aria-expanded",
        "true"
      );
    }
  }

  if (!on && chooserTrashList) {
    // Leaving manage mode collapses the trash panel again.
    chooserTrashList.hidden = true;
    if (chooserTrashToggle) {
      chooserTrashToggle.setAttribute(
        "aria-expanded",
        "false"
      );
    }
  }
}


if (chooserManageButton) {
  chooserManageButton.addEventListener(
    "click",
    () => setManageMode(!manageMode)
  );
}

if (chooserTrashToggle && chooserTrashList) {
  chooserTrashToggle.addEventListener(
    "click",
    () => {
      const open = chooserTrashList.hidden;
      chooserTrashList.hidden = !open;
      chooserTrashToggle.setAttribute(
        "aria-expanded",
        open ? "true" : "false"
      );
    }
  );
}

// ---- first-run setup guide (P1 wizard) ----

let setupGuideDismissed = false;

function setupGuideItemNode(item) {
  const li = document.createElement("li");
  li.className = `setup-guide-item setup-guide-${item.status}`;

  const marker = document.createElement("span");
  marker.className = "setup-guide-marker";
  marker.textContent =
    item.status === "done"
      ? "\u2713"
      : item.status === "skipped"
        ? "\u2013"
        : "\u25CB";
  li.appendChild(marker);

  const body = document.createElement("div");
  body.className = "setup-guide-item-body";

  const label = document.createElement("span");
  label.className = "setup-guide-label";
  label.textContent = item.label;
  body.appendChild(label);

  const remediation = item.remediation;

  if (remediation && item.status !== "done") {
    const text = document.createElement("p");
    text.className = "setup-guide-remediation";
    text.textContent = remediation.text || "";
    body.appendChild(text);

    if (remediation.command) {
      const code = document.createElement("code");
      code.className = "setup-guide-command";
      code.textContent = remediation.command;
      body.appendChild(code);
    }

    if (remediation.url) {
      const link = document.createElement("a");
      link.className = "setup-guide-link";
      link.href = remediation.url;
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = remediation.url;
      body.appendChild(link);
    }

    if (remediation.route) {
      const route = document.createElement("a");
      route.className = "setup-guide-route";
      route.href = remediation.route;
      route.textContent = "Open System Setup";
      body.appendChild(route);
    }
  }

  li.appendChild(body);
  return li;
}

async function loadSetupGuide({ force = false } = {}) {
  const panel = document.getElementById("setup-guide");
  const list = document.getElementById("setup-guide-items");

  if (!panel || !list) {
    return;
  }

  try {
    const response = await fetch(
      force ? "/api/setup/status?recheck=1" : "/api/setup/status"
    );

    const payload = await response.json();

    if (!response.ok) {
      throw new Error(payload.error || "setup status failed");
    }

    const pending = payload.items.filter(
      (item) => item.status !== "done" && item.status !== "skipped"
    );

    // A healthy setup collapses the panel entirely; dismissal is
    // per-session only so a broken setup reappears next launch.
    if (payload.ready && pending.length === 0) {
      panel.hidden = true;
      return;
    }

    if (setupGuideDismissed) {
      return;
    }

    list.replaceChildren(
      ...payload.items.map(setupGuideItemNode)
    );

    panel.hidden = false;
  } catch (error) {
    // The guide is advisory: a failed probe must never break the
    // chooser itself.
    panel.hidden = true;
  }
}

const setupGuideDismissButton = document.getElementById(
  "setup-guide-dismiss"
);

if (setupGuideDismissButton) {
  setupGuideDismissButton.addEventListener("click", () => {
    setupGuideDismissed = true;
    document.getElementById("setup-guide").hidden = true;
  });
}

const setupGuideRecheckButton = document.getElementById(
  "setup-guide-recheck"
);

if (setupGuideRecheckButton) {
  setupGuideRecheckButton.addEventListener("click", () => {
    setupGuideDismissed = false;
    loadSetupGuide({ force: true });
  });
}

loadCompanions();
loadCreatorDrafts();
initializeModelStatus();
loadStartupPreference();
loadTrash();
loadSetupGuide();


// ---- bundle import/export (milestone 16) ----

let bundleUpload = null;
let bundleImportConflict = false;
let bundleExportCompanion = null;

function formatBundleSize(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) {
    return "";
  }
  if (bytes < 1024 * 1024) {
    return `${Math.round(bytes / 1024)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function resetImportDialog() {
  bundleUpload = null;
  bundleImportConflict = false;
  if (bundleImportFile) {
    bundleImportFile.value = "";
  }
  if (bundleImportFileInfo) {
    bundleImportFileInfo.hidden = true;
    bundleImportFileInfo.textContent = "";
  }
  if (bundleImportPassphraseRow) {
    bundleImportPassphraseRow.hidden = true;
  }
  if (bundleImportPassphrase) {
    bundleImportPassphrase.value = "";
  }
  if (bundleImportStatus) {
    bundleImportStatus.textContent = "";
  }
  if (bundleImportConfirmButton) {
    bundleImportConfirmButton.disabled = true;
    bundleImportConfirmButton.textContent = "Import";
  }
}

function openImportDialog() {
  if (!bundleImportDialog) {
    return;
  }
  resetImportDialog();
  bundleImportDialog.showModal();
}

async function uploadBundleFile(file) {
  clearChooserError();
  bundleUpload = null;
  bundleImportConflict = false;
  bundleImportConfirmButton.disabled = true;
  bundleImportConfirmButton.textContent = "Import";
  bundleImportStatus.textContent = "Uploading bundle...";

  try {
    const response = await fetch("/api/bundles/upload", {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: file,
    });

    const payload = await response.json();

    if (!response.ok) {
      throw new Error(payload.error || "Could not upload the bundle.");
    }

    bundleUpload = payload;
    bundleImportFileInfo.textContent = (
      `${file.name} (${formatBundleSize(payload.size)})`
      + (payload.encrypted ? " - encrypted" : "")
    );
    bundleImportFileInfo.hidden = false;
    bundleImportPassphraseRow.hidden = !payload.encrypted;
    bundleImportConfirmButton.disabled = false;
    bundleImportStatus.textContent = "";
  } catch (error) {
    bundleImportStatus.textContent = (
      error.message || "Could not upload the bundle."
    );
  }
}

async function runBundleImport(force) {
  if (!bundleUpload) {
    return;
  }

  const passphrase = bundleImportPassphrase
    ? bundleImportPassphrase.value
    : "";

  if (bundleUpload.encrypted && !passphrase && !force) {
    bundleImportStatus.textContent = "This bundle needs its passphrase.";
    return;
  }

  clearChooserError();
  chooserBusy = true;
  bundleImportConfirmButton.disabled = true;
  bundleImportStatus.textContent = "Importing bundle...";

  try {
    const response = await fetch("/api/bundles/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        upload_id: bundleUpload.upload_id,
        passphrase: passphrase || undefined,
        force: Boolean(force),
      }),
    });

    const payload = await response.json();

    if (response.status === 409) {
      bundleImportConflict = true;
      bundleImportStatus.textContent = (
        (payload.error || "This companion already exists.")
        + " Import again to replace it."
      );
      bundleImportConfirmButton.disabled = false;
      bundleImportConfirmButton.textContent = "Replace and import";
      return;
    }

    if (!response.ok) {
      throw new Error(payload.error || "Could not import the bundle.");
    }

    bundleImportDialog.close();
    await loadCompanions();
    chooserStatus.textContent = (
      `${payload.companion_id} imported.`
    );
  } catch (error) {
    bundleImportStatus.textContent = (
      error.message || "Could not import the bundle."
    );
    bundleImportConfirmButton.disabled = false;
  } finally {
    chooserBusy = false;
  }
}

if (chooserImportButton) {
  chooserImportButton.addEventListener(
    "click",
    openImportDialog
  );
}

if (bundleImportFile) {
  bundleImportFile.addEventListener(
    "change",
    () => {
      const file = bundleImportFile.files[0];
      if (file) {
        uploadBundleFile(file);
      }
    }
  );
}

if (bundleImportCancelButton) {
  bundleImportCancelButton.addEventListener(
    "click",
    () => bundleImportDialog.close()
  );
}

if (bundleImportConfirmButton) {
  bundleImportConfirmButton.addEventListener(
    "click",
    () => runBundleImport(bundleImportConflict)
  );
}

function openExportDialog(companion) {
  if (!bundleExportDialog) {
    return;
  }
  bundleExportCompanion = companion;
  bundleExportName.textContent = companion.display_name;
  bundleExportScopeBase.checked = true;
  bundleExportPassphrase.value = "";
  bundleExportStatus.textContent = "";
  bundleExportConfirmButton.disabled = false;
  bundleExportDialog.showModal();
}

if (bundleExportCancelButton) {
  bundleExportCancelButton.addEventListener(
    "click",
    () => bundleExportDialog.close()
  );
}

if (bundleExportConfirmButton) {
  bundleExportConfirmButton.addEventListener(
    "click",
    async () => {
      if (!bundleExportCompanion) {
        return;
      }

      const scope = bundleExportScopeFull.checked
        ? "full"
        : "base";
      const passphrase = bundleExportPassphrase
        ? bundleExportPassphrase.value
        : "";

      if (scope === "full" && !passphrase) {
        bundleExportStatus.textContent =
          "Full exports must be encrypted; choose a passphrase.";
        return;
      }

      clearChooserError();
      chooserBusy = true;
      bundleExportConfirmButton.disabled = true;
      bundleExportStatus.textContent = "Building bundle...";

      try {
        const response = await fetch("/api/bundles/export", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            companion_id: bundleExportCompanion.id,
            scope,
            passphrase: passphrase || undefined,
          }),
        });

        if (!response.ok) {
          let message = "Could not export the companion.";
          try {
            const payload = await response.json();
            message = payload.error || message;
          } catch (ignored) {
            // non-JSON error body: keep the default message
          }
          throw new Error(message);
        }

        const disposition =
          response.headers.get("content-disposition") || "";
        const match = disposition.match(
          /filename="([^"]+)"/
        );
        const filename = match
          ? match[1]
          : `${bundleExportCompanion.id}-${scope}.cabundle`;

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = filename;
        document.body.append(anchor);
        anchor.click();
        anchor.remove();
        URL.revokeObjectURL(url);

        bundleExportDialog.close();
        chooserStatus.textContent =
          "Bundle downloaded.";
      } catch (error) {
        bundleExportStatus.textContent = (
          error.message || "Could not export the companion."
        );
        bundleExportConfirmButton.disabled = false;
      } finally {
        chooserBusy = false;
      }
    }
  );
}
