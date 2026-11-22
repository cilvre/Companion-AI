// Creator voice setup: hub, design subflow, candidates, swap banner, delivery, greeting.
// Split from creator.js on 2026-11-07 (pure motion; loaded as ordered
// classic scripts by creator.html; shared global scope by design).
// Expectation-setting copy for the voice-preparation progress note.
// Measured on reference hardware (warm caches): full flow ~20s
// (stop 3s, extract 7s, restart+health 10s); cold caches can run
// longer, so the note rounds up to a minute.
const VOICE_PREPARATION_EXPECTED_NOTE = "a minute.";

// VoiceDesign GPU swap expectation. Measured on the Dell (RTX 2000
// Ada): stop + VoiceDesign load + health-wait runs ~15-20 s warm,
// longer cold, so the same rounded-up note as voice preparation.
const VOICE_SWAP_EXPECTED_NOTE = "a minute.";

// Measured on the Dell (live VoiceDesign service): 1.9-2.7s per variant,
// ~9s for a 4-variant batch. The note rounds up generously for cold
// starts and slower hardware.
const VOICE_GENERATION_EXPECTED_NOTE = "under a minute.";

// Preserved across the 700ms re-renders while a generation batch runs,
// so polling never wipes what the creator typed.
let voiceDesignDraftText = "";

// Last rendered designed-candidate list, kept so a poll-driven rebuild
// of the design subflow paints the known rows immediately instead of
// blanking until the next fetch returns (UX checklist #14).
let voiceDesignCandidatesCache = [];


async function playCreatorReadyGreetingAudio(
  status
) {
  status.textContent = (
    "Playing their greeting…"
  );

  const response = await fetch(
    "/api/creator/ready-audio",
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({}),
    }
  );

  if (!response.ok) {
    let message = (
      "The greeting audio could not be played."
    );

    try {
      const payload = await response.json();

      if (
        payload
        && payload.error
      ) {
        message = payload.error;
      }
    } catch (_error) {
      // Keep the stable user-facing fallback.
    }

    throw new Error(
      message
    );
  }

  const audioBlob = await response.blob();

  if (
    !audioBlob
    || audioBlob.size <= 0
  ) {
    throw new Error(
      "The greeting audio returned no audio."
    );
  }

  const objectUrl = URL.createObjectURL(
    audioBlob
  );

  const audio = new Audio(
    objectUrl
  );

  let cleanedUp = false;

  const cleanup = () => {
    if (cleanedUp) {
      return;
    }

    cleanedUp = true;

    URL.revokeObjectURL(
      objectUrl
    );
  };

  audio.addEventListener(
    "ended",
    cleanup,
    {
      once: true,
    }
  );

  audio.addEventListener(
    "error",
    cleanup,
    {
      once: true,
    }
  );

  try {
    await audio.play();

    status.textContent = (
      "Greeting played."
    );
  } catch (error) {
    cleanup();
    throw error;
  }
}


async function resolveCreatorVoiceSetup(
  endpoint,
  button,
  status
) {
  clearCreatorError();

  button.disabled = true;

  status.textContent = (
    "Saving your Voice Setup choice…"
  );

  try {
    const creator = await creatorPost(
      endpoint,
      {}
    );

    updateStopForNow(
      creator
    );

    if (
      creator.draft
      && creator.draft.saved === false
    ) {
      status.textContent = (
        "Your Voice Setup choice is active, "
        + "but the draft could not be saved."
      );

      showCreatorError(
        "Your Voice Setup choice is active for this session, "
        + "but it could not be autosaved"
        + (
          creator.draft.error_message
            ? `: ${creator.draft.error_message}`
            : "."
        )
      );

      return;
    }

    renderCreatorState(
      creator
    );
  } catch (error) {
    status.textContent = (
      error.message
      || "Could not save the Voice Setup choice."
    );

    button.disabled = false;
  }
}


async function setCreatorVoiceSetupFlow(
  flow,
  button,
  status
) {
  clearCreatorError();

  button.disabled = true;

  status.textContent = (
    "Opening Voice Setup…"
  );

  try {
    const creator = await creatorPost(
      "/api/creator/voice-setup/flow",
      {
        flow,
      }
    );

    updateStopForNow(
      creator
    );

    if (
      creator.draft
      && creator.draft.saved === false
    ) {
      status.textContent = (
        "The Voice Setup workspace changed, "
        + "but the draft could not be saved."
      );

      showCreatorError(
        "Your Voice Setup workspace is active for this session, "
        + "but it could not be autosaved"
        + (
          creator.draft.error_message
            ? `: ${creator.draft.error_message}`
            : "."
        )
      );

      return;
    }

    renderCreatorState(
      creator
    );
  } catch (error) {
    status.textContent = (
      error.message
      || "Could not open that Voice Setup option."
    );

    button.disabled = false;
  }
}


function buildVoiceSetupHub() {
  const section = document.createElement(
    "section"
  );

  section.className = (
    "settings-card creator-voice-selection"
  );

  const heading = document.createElement(
    "h3"
  );

  heading.textContent = (
    "How should they find their voice?"
  );

  const guidance = document.createElement(
    "p"
  );

  guidance.textContent = (
    "Create a new voice, clone one from a recording "
    + "you have permission to use, postpone Voice Setup, "
    + "or choose for this companion to have no speech voice."
  );

  const status = document.createElement(
    "p"
  );

  status.className = (
    "creator-review-saved"
  );

  const designButton = document.createElement(
    "button"
  );

  designButton.type = "button";
  designButton.className = "secondary-button";
  designButton.textContent = "Create a voice";

  designButton.addEventListener(
    "click",
    () => {
      setCreatorVoiceSetupFlow(
        "design",
        designButton,
        status
      );
    }
  );

  const cloneButton = document.createElement(
    "button"
  );

  cloneButton.type = "button";
  cloneButton.className = "secondary-button";
  cloneButton.textContent = (
    "Clone from a voice clip (coming soon)"
  );

  cloneButton.addEventListener(
    "click",
    () => {
      setCreatorVoiceSetupFlow(
        "clone",
        cloneButton,
        status
      );
    }
  );

  const deferButton = document.createElement(
    "button"
  );

  deferButton.type = "button";
  deferButton.className = "secondary-button";
  deferButton.textContent = (
    "Not now — add a voice later"
  );

  deferButton.addEventListener(
    "click",
    () => {
      resolveCreatorVoiceSetup(
        "/api/creator/voice/defer",
        deferButton,
        status
      );
    }
  );

  const noVoiceButton = document.createElement(
    "button"
  );

  noVoiceButton.type = "button";
  noVoiceButton.className = "secondary-button";
  noVoiceButton.textContent = (
    "No voice"
  );

  noVoiceButton.addEventListener(
    "click",
    () => {
      resolveCreatorVoiceSetup(
        "/api/creator/voice/no-voice",
        noVoiceButton,
        status
      );
    }
  );

  const hubGrid = document.createElement(
    "div"
  );

  hubGrid.className = (
    "creator-voice-hub-grid"
  );

  hubGrid.append(
    designButton,
    cloneButton,
    deferButton,
    noVoiceButton
  );

  section.append(
    heading,
    guidance,
    hubGrid,
    status
  );

  return section;
}


async function creatorVoiceJson(
  path,
  {
    method = "GET",
    payload = null,
  } = {}
) {
  clearCreatorError();

  const options = {
    method,
    cache: "no-store",
  };

  if (payload !== null) {
    options.headers = {
      "Content-Type": "application/json",
    };

    options.body = JSON.stringify(
      payload
    );
  }

  const response = await fetch(
    path,
    options
  );

  const responseText = await response.text();

  let result;

  try {
    result = (
      responseText
        ? JSON.parse(
            responseText
          )
        : {}
    );
  } catch (_error) {
    throw new Error(
      "The creator server returned an unexpected "
      + `response (HTTP ${response.status}).`
    );
  }

  if (!response.ok) {
    throw new Error(
      result.error
      || "Could not update Voice Setup."
    );
  }

  return result;
}


async function loadCreatorVoiceCandidates() {
  const payload = await creatorVoiceJson(
    "/api/creator/voice-candidates"
  );

  if (
    !Array.isArray(
      payload.candidates
    )
  ) {
    throw new Error(
      "The creator server returned an invalid "
      + "voice candidate list."
    );
  }

  return payload.candidates;
}


async function startCreatorVoiceDesignGeneration(
  description
) {
  const payload = await creatorVoiceJson(
    "/api/creator/voice-design",
    {
      method: "POST",
      payload: {
        description,
      },
    }
  );

  if (
    !payload.generation
    || typeof payload.generation.status
      !== "string"
  ) {
    throw new Error(
      "The creator server returned an invalid "
      + "Voice Design result."
    );
  }

  return payload.generation;
}


async function setCreatorVoiceCandidateKeep(
  candidateId,
  keep
) {
  return creatorVoiceJson(
    "/api/creator/voice-candidates/keep",
    {
      method: "POST",
      payload: {
        candidate_id: candidateId,
        keep,
      },
    }
  );
}


async function discardCreatorVoiceCandidate(
  candidateId
) {
  return creatorVoiceJson(
    "/api/creator/voice-candidates/discard",
    {
      method: "POST",
      payload: {
        candidate_id: candidateId,
      },
    }
  );
}


async function playCreatorVoiceCandidate(
  candidateId
) {
  clearCreatorError();

  const response = await fetch(
    "/api/creator/voice-candidates/audition",
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(
        {
          candidate_id: candidateId,
        }
      ),
      cache: "no-store",
    }
  );

  if (!response.ok) {
    const responseText = await response.text();

    let message = (
      "Could not audition this voice."
    );

    if (responseText) {
      try {
        const payload = JSON.parse(
          responseText
        );

        if (
          payload
          && typeof payload.error === "string"
          && payload.error
        ) {
          message = payload.error;
        }
      } catch (_error) {
        // Keep the stable user-facing fallback above.
      }
    }

    throw new Error(
      message
    );
  }

  const audioBlob = await response.blob();

  if (
    !audioBlob
    || audioBlob.size <= 0
  ) {
    throw new Error(
      "The voice audition returned no audio."
    );
  }

  const objectUrl = URL.createObjectURL(
    audioBlob
  );

  const audio = new Audio(
    objectUrl
  );

  let cleanedUp = false;

  const cleanup = () => {
    if (cleanedUp) {
      return;
    }

    cleanedUp = true;

    URL.revokeObjectURL(
      objectUrl
    );
  };

  audio.addEventListener(
    "ended",
    cleanup,
    {
      once: true,
    }
  );

  audio.addEventListener(
    "error",
    cleanup,
    {
      once: true,
    }
  );

  try {
    await audio.play();
  } catch (error) {
    cleanup();
    throw error;
  }
}


async function acceptCreatorVoiceCandidate(
  candidateId,
  button,
  status
) {
  clearCreatorError();

  button.disabled = true;

  status.textContent = (
    "Accepting this voice…"
  );

  try {
    const creator = await creatorPost(
      "/api/creator/voice-candidates/accept",
      {
        candidate_id: candidateId,
      }
    );

    updateStopForNow(
      creator
    );

    if (
      creator.draft
      && creator.draft.saved === false
    ) {
      status.textContent = (
        "The voice is accepted for this session, "
        + "but the draft could not be saved."
      );

      showCreatorError(
        "The canonical voice was accepted, "
        + "but it could not be autosaved"
        + (
          creator.draft.error_message
            ? `: ${creator.draft.error_message}`
            : "."
        )
      );

      button.disabled = false;
      return;
    }

    renderCreatorState(
      creator
    );
  } catch (error) {
    status.textContent = (
      error.message
      || "Could not accept this voice."
    );

    showCreatorError(
      error.message
      || "Could not accept this voice."
    );

    button.disabled = false;
  }
}


function voiceDesignCandidateSignature(
  candidate
) {
  return [
    candidate.id,
    candidate.label || "",
    candidate.keep ? "kept" : "open",
    candidate.description || "",
  ].join("|");
}


function buildVoiceDesignCandidateRow(
  candidate,
  root,
  status
) {
  const row = document.createElement(
    "div"
  );

  row.className = (
    "creator-review-section"
  );

  row.dataset.candidateId = candidate.id;
  row.dataset.signature = (
    voiceDesignCandidateSignature(candidate)
  );

  // Hovering a row shows the description that produced it, so
  // regenerate batches stay distinguishable (#15).
  if (candidate.description) {
    row.title = candidate.description;
  }

  const name = document.createElement(
    "strong"
  );

  name.textContent = (
    candidate.label
    || "Designed voice"
  );

  if (candidate.keep) {
    const badge = document.createElement("span");

    badge.textContent = " \u2605 kept";

    name.appendChild(badge);
  }

  const actions = document.createElement(
    "div"
  );

  actions.className = (
    "creator-review-actions"
  );

  const keepButton = document.createElement(
    "button"
  );

  keepButton.type = "button";
  keepButton.className = "secondary-button";
  keepButton.textContent = (
    candidate.keep
      ? "Unkeep"
      : "Keep"
  );

  keepButton.title = (
    "Kept previews are never removed automatically when "
    + "the list fills up."
  );

  keepButton.addEventListener(
    "click",
    async () => {
      clearCreatorError();

      keepButton.disabled = true;

      try {
        await setCreatorVoiceCandidateKeep(
          candidate.id,
          !candidate.keep
        );

        await refreshCreatorVoiceDesignCandidates(
          root,
          status
        );
      } catch (error) {
        status.textContent = (
          error.message
          || "Could not update this preview."
        );

        keepButton.disabled = false;
      }
    }
  );

  const auditionButton = (
    document.createElement(
      "button"
    )
  );

  auditionButton.type = "button";
  auditionButton.className = "secondary-button";
  auditionButton.textContent = (
    "Audition"
  );

  auditionButton.addEventListener(
    "click",
    async () => {
      clearCreatorError();

      auditionButton.disabled = true;

      status.textContent = (
        "Playing voice preview\u2026"
      );

      try {
        await playCreatorVoiceCandidate(
          candidate.id
        );

        status.textContent = (
          "Voice preview is playing."
        );
      } catch (error) {
        status.textContent = (
          error.message
          || "Could not audition this voice."
        );

        showCreatorError(
          error.message
          || "Could not audition this voice."
        );
      } finally {
        auditionButton.disabled = false;
      }
    }
  );

  const acceptButton = (
    document.createElement(
      "button"
    )
  );

  acceptButton.type = "button";
  acceptButton.className = (
    "primary-button"
  );

  acceptButton.textContent = (
    "Use this voice"
  );

  acceptButton.addEventListener(
    "click",
    () => {
      acceptCreatorVoiceCandidate(
        candidate.id,
        acceptButton,
        status
      );
    }
  );

  const discardButton = (
    document.createElement(
      "button"
    )
  );

  discardButton.type = "button";
  discardButton.className = "secondary-button";
  discardButton.textContent = (
    "Discard"
  );

  discardButton.title = (
    "Delete this preview now. This cannot be undone."
  );

  discardButton.addEventListener(
    "click",
    async () => {
      clearCreatorError();

      discardButton.disabled = true;

      try {
        await discardCreatorVoiceCandidate(
          candidate.id
        );

        await refreshCreatorVoiceDesignCandidates(
          root,
          status
        );
      } catch (error) {
        status.textContent = (
          error.message
          || "Could not discard this preview."
        );

        discardButton.disabled = false;
      }
    }
  );

  actions.append(
    auditionButton,
    keepButton,
    acceptButton,
    discardButton
  );

  row.append(
    name,
    actions
  );

  return row;
}


function renderCreatorVoiceDesignCandidates(
  root,
  candidates,
  status
) {
  const designedCandidates = (
    candidates.filter(
      (candidate) => (
        candidate
        && candidate.kind === "designed"
      )
    )
  );

  voiceDesignCandidatesCache = designedCandidates;

  const staleEmpty = root.querySelector(
    ".creator-voice-empty"
  );

  if (staleEmpty) {
    staleEmpty.remove();
  }

  if (
    designedCandidates.length === 0
  ) {
    root.replaceChildren();

    const empty = document.createElement(
      "p"
    );

    empty.className = "creator-voice-empty";

    empty.textContent = (
      "No designed voice previews yet."
    );

    root.appendChild(
      empty
    );

    return;
  }

  // In-place diff keyed by candidate id: rows whose label or keep
  // state is unchanged keep their DOM node, so poll refreshes append
  // new candidates instead of blanking and redrawing the list
  // (UX checklist #14).
  const existing = new Map();

  for (
    const child
    of Array.from(root.children)
  ) {
    if (
      child.dataset
      && child.dataset.candidateId
    ) {
      existing.set(
        child.dataset.candidateId,
        child
      );
    }
  }

  let previous = null;

  for (
    const candidate
    of designedCandidates
  ) {
    const signature = (
      voiceDesignCandidateSignature(candidate)
    );

    let row = existing.get(candidate.id);

    if (
      row
      && row.dataset.signature === signature
    ) {
      existing.delete(candidate.id);
    } else {
      // A changed row stays in the map so the stale pass below
      // removes its old DOM node after the new one is placed.
      row = buildVoiceDesignCandidateRow(
        candidate,
        root,
        status
      );
    }

    const desiredNext = (
      previous
        ? previous.nextSibling
        : root.firstChild
    );

    if (row !== desiredNext) {
      root.insertBefore(
        row,
        desiredNext
      );
    }

    previous = row;
  }

  for (
    const stale
    of existing.values()
  ) {
    stale.remove();
  }
}


async function refreshCreatorVoiceDesignCandidates(
  root,
  status
) {
  try {
    const candidates = (
      await loadCreatorVoiceCandidates()
    );

    renderCreatorVoiceDesignCandidates(
      root,
      candidates,
      status
    );
  } catch (error) {
    root.replaceChildren();

    status.textContent = (
      error.message
      || "Could not load voice previews."
    );

    showCreatorError(
      error.message
      || "Could not load voice previews."
    );
  }
}


function buildVoiceDesignSubflow(
  generation,
  voiceDescriptionPrefill,
  generationLimits
) {
  const section = document.createElement(
    "section"
  );

  section.className = (
    "settings-card creator-voice-selection"
  );

  const heading = document.createElement(
    "h3"
  );

  heading.textContent = (
    "Create a voice"
  );

  const guidance = document.createElement(
    "p"
  );

  guidance.textContent = (
    "Describe the voice you want. You can generate "
    + "a preview, audition it, and explicitly accept "
    + "the voice that feels right."
  );

  const label = document.createElement(
    "label"
  );

  // The label wraps the textarea; the header span sits above it
  // (UX checklist #16).
  label.className = (
    "creator-field-label"
  );

  const labelText = document.createElement(
    "span"
  );

  labelText.textContent = (
    "Describe the voice"
  );

  label.appendChild(labelText);

  const description = document.createElement(
    "textarea"
  );

  description.rows = 5;
  description.maxLength = 500;

  // The 700ms poll re-renders this subflow while a batch runs;
  // restore the draft so polling never wipes what was typed.
  // Seed the draft from the generated voice presentation so the box
  // starts from what the persona already says about their voice;
  // the user edits freely from there. Never overwrites typed text.
  if (
    !voiceDesignDraftText
    && voiceDescriptionPrefill
  ) {
    voiceDesignDraftText = (
      voiceDescriptionPrefill.length > 500
        ? voiceDescriptionPrefill
            .slice(0, 500)
            .replace(/\s\S*$/, "")
        : voiceDescriptionPrefill
    );
  }

  description.value = voiceDesignDraftText;

  description.addEventListener(
    "input",
    () => {
      voiceDesignDraftText = description.value;
    }
  );

  description.placeholder = (
    "For example: warm, natural adult voice "
    + "with calm conversational delivery."
  );

  const generateButton = (
    document.createElement(
      "button"
    )
  );

  generateButton.type = "button";
  generateButton.className = (
    "primary-button"
  );

  generateButton.textContent = (
    "Generate voice preview"
  );

  const candidatesRoot = (
    document.createElement(
      "div"
    )
  );

  const candidatesNote = document.createElement(
    "p"
  );

  candidatesNote.className = (
    "creator-candidates-note"
  );

  candidatesNote.textContent = (
    "Previews are temporary. Mark the ones you like with "
    + "Keep, discard the ones you dislike, and when you "
    + "accept a voice the remaining previews are removed."
  );

  const status = document.createElement(
    "p"
  );

  status.className = (
    "creator-review-saved"
  );

  const generating = Boolean(
    generation
    && generation.status === "generating"
  );

  if (generating) {
    const index = Number(
      generation.variant_index || 0
    );
    const total = Number(
      generation.variant_total || 0
    );

    generateButton.disabled = true;

    status.textContent = (
      total > 1
        ? `Shaping their voice… (${index || 1} of ${total}) `
        : "Shaping their voice… "
    )
      + "This usually takes "
      + VOICE_GENERATION_EXPECTED_NOTE;
  } else if (
    generation
    && generation.status === "failed"
  ) {
    status.textContent = (
      generation.error
      || "Their voice could not be shaped right now."
    );

    showCreatorError(
      generation.error
      || "Could not create a voice preview."
    );
  }

  generateButton.addEventListener(
    "click",
    async () => {
      clearCreatorError();

      const value = (
        description.value.trim()
      );

      if (!value) {
        status.textContent = (
          "Describe the voice before generating a preview."
        );

        showCreatorError(
          "Describe the voice before generating a preview."
        );

        return;
      }

      // A batch that pushes the list past the cap culls the oldest
      // unkept previews; warn first so keeps can be marked (#15).
      const variants = (
        generationLimits
        && generationLimits.variants_per_generation
      ) || 1;
      const threshold = (
        generationLimits
        && generationLimits.cull_threshold
      ) || 0;

      if (
        threshold > 0
        && voiceDesignCandidatesCache.length
          + variants > threshold
        && !window.confirm(
          "Generating another batch will remove the oldest "
          + "previews you have not marked Keep. Mark any you "
          + "want to keep first. Generate anyway?"
        )
      ) {
        return;
      }

      generateButton.disabled = true;

      status.textContent = (
        "Starting voice generation…"
      );

      try {
        await startCreatorVoiceDesignGeneration(
          value
        );

        // The poll takes over: state carries the generating status,
        // and the final re-render refreshes the candidate list.
        loadCreatorState({
          preserveError: true,
        });
      } catch (error) {
        status.textContent = (
          error.message
          || "Could not create a voice preview."
        );

        showCreatorError(
          error.message
          || "Could not create a voice preview."
        );

        generateButton.disabled = false;
      }
    }
  );

  const backButton = document.createElement(
    "button"
  );

  backButton.type = "button";
  backButton.className = "secondary-button";

  backButton.textContent = (
    "Back to Voice Setup"
  );

  backButton.addEventListener(
    "click",
    () => {
      setCreatorVoiceSetupFlow(
        null,
        backButton,
        status
      );
    }
  );

  label.appendChild(
    description
  );

  section.append(
    heading,
    guidance,
    label,
    generateButton,
    candidatesRoot,
    candidatesNote,
    backButton,
    status
  );

  // Paint the last known candidates synchronously before the async
  // refresh, so poll-driven rebuilds never blank the list (#14).
  if (voiceDesignCandidatesCache.length > 0) {
    renderCreatorVoiceDesignCandidates(
      candidatesRoot,
      voiceDesignCandidatesCache,
      status
    );
  }

  refreshCreatorVoiceDesignCandidates(
    candidatesRoot,
    status
  );

  return section;
}


function buildVoiceGpuSwapBanner(gpuSwap) {
  if (!gpuSwap) {
    return null;
  }

  const banner = document.createElement("p");

  banner.className = "creator-review-saved";

  if (gpuSwap.failed) {
    banner.textContent =
      "Their voice studio could not get ready. "
      + "Speech is still available \u2014 try opening the "
      + "voice designer again.";

    return banner;
  }

  const stageMessages = {
    stopping_speech:
      "Pausing speech for a moment so their voice "
      + "studio can take over the graphics card...",
    starting_design:
      "Waking up the voice designer...",
    waiting_ready:
      "Almost there \u2014 making sure the voice "
      + "designer is ready...",
    done:
      "Ready when you are...",
  };

  banner.textContent =
    (
      stageMessages[gpuSwap.stage]
      || "Getting their voice studio ready..."
    )
    + " This usually takes about "
    + VOICE_SWAP_EXPECTED_NOTE;

  return banner;
}


function buildVoiceSetupSubflow(
  flow,
  gpuSwap,
  generation,
  voiceDescriptionPrefill,
  generationLimits
) {
  if (flow === "design") {
    const designSection = buildVoiceDesignSubflow(
      generation,
      voiceDescriptionPrefill,
      generationLimits
    );

    const banner = buildVoiceGpuSwapBanner(gpuSwap);

    if (banner) {
      designSection.prepend(banner);
    }

    if (gpuSwap && !gpuSwap.failed) {
      designSection
        .querySelectorAll("button")
        .forEach((button) => {
          button.disabled = true;
        });
    }

    return designSection;
  }

  const section = document.createElement(
    "section"
  );

  section.className = (
    "settings-card creator-voice-selection"
  );

  const heading = document.createElement(
    "h3"
  );

  heading.textContent = (
    "Clone from a voice clip"
  );

  const guidance = document.createElement(
    "p"
  );

  guidance.textContent = (
    "Voice cloning is coming soon: clip upload and "
    + "controls are not part of this build yet. This "
    + "Clone workspace is resumable, so you can return "
    + "to Voice Setup without losing it."
  );

  const backButton = document.createElement(
    "button"
  );

  backButton.type = "button";
  backButton.className = "secondary-button";

  backButton.textContent = (
    "Back to Voice Setup"
  );

  const status = document.createElement(
    "p"
  );

  status.className = (
    "creator-review-saved"
  );

  backButton.addEventListener(
    "click",
    () => {
      setCreatorVoiceSetupFlow(
        null,
        backButton,
        status
      );
    }
  );

  section.append(
    heading,
    guidance,
    backButton,
    status
  );

  return section;
}


async function retryCreatorReadyGreeting(
  button,
  status
) {
  clearCreatorError();

  button.disabled = true;

  status.textContent = (
    "Retrying greeting…"
  );

  try {
    const creator = await creatorPost(
      "/api/creator/ready-greeting/retry",
      {}
    );

    updateStopForNow(
      creator
    );

    renderCreatorState(
      creator
    );
  } catch (error) {
    status.textContent = (
      error.message
      || "Could not retry the greeting."
    );

    showCreatorError(
      error.message
      || "Could not retry the greeting."
    );

    button.disabled = false;
  }
}


function buildReadyGreetingStatus(
  creator
) {
  const generation = (
    creator.ready_greeting_generation
    || {
      status: "not_started",
      attempt_number: 0,
      error_message: null,
    }
  );

  if (
    generation.status === "not_started"
  ) {
    return null;
  }

  const section = document.createElement(
    "section"
  );

  section.className = (
    "settings-card creator-review-section"
  );

  const heading = document.createElement(
    "h3"
  );

  const status = document.createElement(
    "p"
  );

  status.className = (
    "creator-review-saved"
  );

  if (
    generation.status === "generating"
  ) {
    heading.textContent = (
      "Getting ready to say hello..."
    );

    status.textContent = (
      "Writing their first message."
    );
  } else if (
    generation.status === "ready"
  ) {
    heading.textContent = (
      "Ready to say hello"
    );

    status.textContent = (
      "Their first message is ready."
    );
  } else if (
    generation.status === "failed"
    || generation.status === "interrupted"
  ) {
    heading.textContent = (
      generation.status === "interrupted"
        ? "Greeting generation was interrupted"
        : "Greeting needs another try"
    );

    status.textContent = (
      generation.error_message
      || (
        generation.status === "interrupted"
          ? (
              "Greeting generation was interrupted "
              + "before it finished."
            )
          : (
              "The first greeting could not be generated."
            )
      )
    );

    const retryButton = document.createElement(
      "button"
    );

    retryButton.type = "button";
    retryButton.className = "primary-button";

    retryButton.textContent = (
      "Retry greeting"
    );

    retryButton.addEventListener(
      "click",
      () => {
        retryCreatorReadyGreeting(
          retryButton,
          status
        );
      }
    );

    section.append(
      heading,
      status,
      retryButton
    );

    return section;
  } else {
    return null;
  }

  section.append(
    heading,
    status
  );

  return section;
}


async function retryCreatorVoiceDelivery(
  button,
  status
) {
  clearCreatorError();

  button.disabled = true;

  status.textContent = (
    "Retrying voice delivery…"
  );

  try {
    const creator = await creatorPost(
      "/api/creator/voice-delivery/retry",
      {}
    );

    updateStopForNow(
      creator
    );

    renderCreatorState(
      creator
    );
  } catch (error) {
    status.textContent = (
      error.message
      || "Could not retry voice delivery."
    );

    showCreatorError(
      error.message
      || "Could not retry voice delivery."
    );

    button.disabled = false;
  }
}


function buildVoiceDeliveryStatus(
  voiceSetup
) {
  const resolution = (
    voiceSetup.resolution
    || {}
  );

  if (
    !resolution.resolved
    || !resolution.has_voice
  ) {
    return null;
  }

  const delivery = (
    voiceSetup.delivery
    || {
      status: "not_started",
      attempt_number: 0,
      provider_id: null,
      voice_id: null,
      error_message: null,
    }
  );

  const section = document.createElement(
    "section"
  );

  section.className = (
    "settings-card creator-review-section"
  );

  const heading = document.createElement(
    "h3"
  );

  const status = document.createElement(
    "p"
  );

  status.className = (
    "creator-review-saved"
  );

  if (
    delivery.status === "provisioning"
  ) {
    const stageMessages = {
      stopping_speech: (
        "Pausing speech for a moment so we can "
        + "study the accepted voice sample..."
      ),
      extracting: (
        "Listening closely to the voice sample to "
        + "learn what makes their voice theirs..."
      ),
      restarting_speech: (
        "Learning done \u2014 bringing speech back up..."
      ),
      waiting_ready: (
        "Almost there \u2014 making sure speech is "
        + "ready for conversation..."
      ),
      done: (
        "Finishing up..."
      ),
    };

    heading.textContent = (
      "Finding their voice..."
    );

    status.textContent = (
      (
        stageMessages[delivery.stage]
        || (
          "Preparing the accepted voice for "
          + "conversation..."
        )
      )
      + " This usually takes about "
      + VOICE_PREPARATION_EXPECTED_NOTE
    );
  } else if (
    delivery.status === "ready"
  ) {
    heading.textContent = (
      "Voice ready"
    );

    status.textContent = (
      "Their accepted voice is ready for conversation."
    );
  } else if (
    delivery.status === "failed"
    || delivery.status === "interrupted"
  ) {
    heading.textContent = (
      delivery.status === "interrupted"
        ? "Voice setup was interrupted"
        : "Voice setup needs another try"
    );

    status.textContent = (
      delivery.error_message
      || (
        delivery.status === "interrupted"
          ? (
              "Voice setup was interrupted "
              + "before it finished."
            )
          : (
              "Their voice could not be prepared "
              + "for conversation."
            )
      )
    );

  } else {
    heading.textContent = (
      "Voice accepted"
    );

    status.textContent = (
      "Their voice is saved. Preparing it for "
      + "conversation hasn't started yet \u2014 use the "
      + "button below to start it."
    );
  }

  if (
    delivery.status !== "provisioning"
    && delivery.status !== "ready"
  ) {
    const retryButton = document.createElement(
      "button"
    );

    retryButton.type = "button";
    retryButton.className = "primary-button";

    retryButton.textContent = (
      "Retry voice setup"
    );

    retryButton.addEventListener(
      "click",
      () => {
        retryCreatorVoiceDelivery(
          retryButton,
          status
        );
      }
    );

    section.append(
      heading,
      status,
      retryButton
    );

    return section;
  }

  section.append(
    heading,
    status
  );

  return section;
}


function renderVoiceSetup(
  creator
) {
  const review = creator.review;

  const voiceSetup = (
    creator.voice_setup
    || {
      workspace: {
        active_flow: null,
        clone: null,
      },
      resolution: {
        resolved: false,
        has_voice: false,
        disposition: null,
      },
    }
  );

  const introduction = document.createElement(
    "div"
  );

  introduction.className = (
    "creator-review-introduction"
  );

  const heading = document.createElement(
    "h2"
  );

  heading.textContent = (
    `Voice Setup for ${review.display_name}`
  );

  const guidance = document.createElement(
    "p"
  );

  guidance.textContent = (
    "The persona is accepted \u2014 pick how they find their voice."
  );

  introduction.append(
    heading,
    guidance
  );

  const resources = (
    creator.resources
    || {}
  );

  if (
    resources.release_state
    === "failed"
  ) {
    const resourceWarning = (
      document.createElement(
        "p"
      )
    );

    resourceWarning.className = (
      "creator-review-saved"
    );

    resourceWarning.textContent = (
      resources.release_error
      || (
        "Creator model resources could not "
        + "be released."
      )
    );

    introduction.appendChild(
      resourceWarning
    );
  }

  questionsRoot.appendChild(
    introduction
  );

  const activeFlow = (
    voiceSetup.workspace
    && voiceSetup.workspace.active_flow
  );

  if (
    !(
      voiceSetup.resolution
      && voiceSetup.resolution.resolved
    )
  ) {
    if (
      activeFlow === "design"
      || activeFlow === "clone"
    ) {
      questionsRoot.appendChild(
        buildVoiceSetupSubflow(
          activeFlow,
          voiceSetup.gpu_swap,
          voiceSetup.generation,
          (
            creator.review
            && creator.review.synthesis
            && creator.review.synthesis.presentation
          ) || "",
          voiceSetup.generation_limits
        )
      );
    } else {
      questionsRoot.appendChild(
        buildVoiceSetupHub()
      );
    }
  }

  const deliverySection = (
    buildVoiceDeliveryStatus(
      voiceSetup
    )
  );

  if (deliverySection) {
    questionsRoot.appendChild(
      deliverySection
    );
  }

  const greetingSection = (
    buildReadyGreetingStatus(
      creator
    )
  );

  if (greetingSection) {
    questionsRoot.appendChild(
      greetingSection
    );
  }

  const createSection = document.createElement(
    "section"
  );

  createSection.className = (
    "settings-card creator-review-section"
  );

  const createHeading = document.createElement(
    "h3"
  );

  createHeading.textContent = (
    "Finish creating your companion"
  );

  const createGuidance = document.createElement(
    "p"
  );

  const greetingGeneration = (
    creator.ready_greeting_generation
    || {
      status: "not_started",
      attempt_number: 0,
      error_message: null,
    }
  );

  const readyGreetingAvailable = (
    greetingGeneration.status
    === "ready"
    && typeof creator.ready_greeting
    === "string"
    && creator.ready_greeting.trim()
    !== ""
  );

  const voiceSetupResolved = Boolean(
    voiceSetup.resolution
    && voiceSetup.resolution.resolved
  );

  if (!voiceSetupResolved) {
    createGuidance.textContent = (
      "Resolve Voice Setup before creating the companion."
    );
  } else if (!readyGreetingAvailable) {
    if (
      greetingGeneration.status
      === "generating"
    ) {
      createGuidance.textContent = (
        "Their first greeting is still being prepared. "
        + "Creation will become available when it is ready."
      );
    } else if (
      greetingGeneration.status
      === "failed"
      || greetingGeneration.status
      === "interrupted"
    ) {
      createGuidance.textContent = (
        "Retry their first greeting before creating "
        + "the companion."
      );
    } else {
      createGuidance.textContent = (
        "Their first greeting must be ready before "
        + "creating the companion."
      );
    }
  } else if (
    voiceSetup.resolution.disposition
    === "deferred"
  ) {
    createGuidance.textContent = (
      "Voice Setup is deferred and their first "
      + "greeting is ready. You can add a voice later."
    );
  } else if (
    voiceSetup.resolution.disposition
    === "no_voice"
  ) {
    createGuidance.textContent = (
      "This companion has no speech voice and their "
      + "first greeting is ready."
    );
  } else {
    createGuidance.textContent = (
      "Their voice and first greeting are ready."
    );
  }

  const createButton = document.createElement(
    "button"
  );

  createButton.type = "button";
  createButton.className = "primary-button";
  createButton.textContent = (
    `Create ${review.display_name}`
  );

  createButton.disabled = !(
    voiceSetupResolved
    && readyGreetingAvailable
  );

  const createStatus = document.createElement(
    "p"
  );

  createStatus.className = (
    "creator-review-saved"
  );

  createButton.addEventListener(
    "click",
    () => {
      createCompanionFromVoiceSetup(
        createButton,
        createStatus
      );
    }
  );

  createSection.append(
    createHeading,
    createGuidance,
    createButton,
    createStatus
  );

  questionsRoot.appendChild(
    createSection
  );
}
