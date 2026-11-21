// Creator page review: final review editing/acceptance, completion screens.
// Split from creator.js on 2026-11-07 (pure motion; loaded as ordered
// classic scripts by creator.html; shared global scope by design).


const reviewFieldLabels = {
  identity: "Identity",
  personality: "Personality",
  conversation: "Conversation style",
  relationship: "Relationship style",
  inner_life: "Their own life",
  presentation: "Voice and presentation",
};

const reviewFieldOrder = [
  "identity",
  "personality",
  "conversation",
  "relationship",
  "inner_life",
  "presentation",
];


function reviewChangesFromForm(
  form,
  creator
) {
  const changes = {};

  for (
    const field
    of reviewFieldOrder
  ) {
    const input = form.elements[
      field
    ];

    const original = (
      creator.review.synthesis[
        field
      ]
    );

    let value = input.value;

    if (
      field === "inner_life"
      && value.trim() === ""
    ) {
      value = null;
    }

    if (value !== original) {
      changes[field] = value;
    }
  }

  return changes;
}


async function persistReviewChanges(
  form,
  creator
) {
  return creatorPost(
    "/api/creator/review",
    {
      changes: reviewChangesFromForm(
        form,
        creator
      ),
    }
  );
}


async function saveReviewChanges(
  form,
  creator
) {
  try {
    const updated = await persistReviewChanges(
      form,
      creator
    );

    renderCreatorState(
      updated
    );
  } catch (error) {
    showCreatorError(
      error.message
      || "Could not save review changes."
    );
  }
}


function creatorWait(ms) {
  return new Promise(
    (resolve) => setTimeout(resolve, ms)
  );
}


async function startChatWithCreatedCompanion(
  companionId,
  button,
  status
) {
  // Same handoff the chooser performs on select: POST /api/select
  // stops the bootstrap chooser and the companion runtime binds the
  // same address, so poll /api/state until it answers, then load it.
  button.disabled = true;

  status.textContent = (
    "Starting the conversation…"
  );

  try {
    const response = await fetch(
      "/api/select",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          companion_id: companionId,
        }),
      }
    );

    const payload = await response.json().catch(
      () => null
    );

    if (!response.ok) {
      throw new Error(
        (
          payload
          && payload.error
        )
          ? payload.error
          : "Could not start the conversation."
      );
    }

    for (
      let attempt = 0;
      attempt < 60;
      attempt += 1
    ) {
      await creatorWait(150);

      try {
        const state = await fetch(
          "/api/state",
          {
            cache: "no-store",
          }
        );

        if (state.ok) {
          window.location.replace("/");
          return;
        }
      } catch (_error) {
        // Expected while the chooser socket is replaced.
      }
    }

    throw new Error(
      "The companion runtime did not become ready."
    );
  } catch (error) {
    status.textContent = (
      error.message
      || "Could not start the conversation."
    );
    button.disabled = false;
  }
}


function renderCreatorCompletion(
  completion,
  {
    autoplay = false,
  } = {}
) {
  if (
    !completion
    || !completion.created
    || !completion.created.display_name
    || !completion.ready_greeting
  ) {
    throw new Error(
      "Creator completion is incomplete."
    );
  }

  if (synthesisPollTimer !== null) {
    clearTimeout(
      synthesisPollTimer
    );

    synthesisPollTimer = null;
  }

  clearCreatorError();

  document.body.dataset.creatorStage = (
    "creation"
  );

  stageTitle.textContent = "Ready";

  progressText.textContent = (
    `${completion.created.display_name} is ready.`
  );

  renderSynthesisCompleteStatus();
  synthesisAlertRoot.replaceChildren();
  synthesisAlertRoot.hidden = true;

  questionsRoot.replaceChildren();

  const section = document.createElement(
    "section"
  );

  section.className = (
    "settings-card creator-ready-completion"
  );

  const heading = document.createElement(
    "h2"
  );

  heading.textContent = (
    `${completion.created.display_name} is ready`
  );

  const guidance = document.createElement(
    "p"
  );

  guidance.textContent = (
    "Companion creation is complete."
  );

  const greeting = document.createElement(
    "p"
  );

  greeting.className = (
    "creator-review-section"
  );

  greeting.textContent = (
    completion.ready_greeting
  );

  section.append(
    heading,
    guidance,
    greeting
  );

  if (completion.audio_available) {
    const audioActions = document.createElement(
      "div"
    );

    audioActions.className = (
      "creator-review-actions"
    );

    const replayButton = document.createElement(
      "button"
    );

    replayButton.type = "button";
    replayButton.className = (
      "secondary-button"
    );

    replayButton.textContent = (
      "Play greeting again"
    );

    const audioStatus = document.createElement(
      "p"
    );

    audioStatus.className = (
      "creator-review-saved"
    );

    const play = async () => {
      replayButton.disabled = true;

      try {
        await playCreatorReadyGreetingAudio(
          audioStatus
        );
      } catch (error) {
        audioStatus.textContent = (
          "The greeting is ready, but your browser "
          + "did not play it automatically. "
          + "Use the button to try again."
        );

        showCreatorError(
          error.message
          || "Could not play the greeting audio."
        );
      } finally {
        replayButton.disabled = false;
      }
    };

    replayButton.addEventListener(
      "click",
      play
    );

    audioActions.append(
      replayButton
    );

    section.append(
      audioActions,
      audioStatus
    );

    if (autoplay) {
      play();
    }
  }

  if (completion.draft_cleanup_warning) {
    const warning = document.createElement(
      "p"
    );

    warning.className = (
      "creator-review-saved"
    );

    warning.textContent = (
      completion.draft_cleanup_warning
    );

    section.appendChild(
      warning
    );
  }

  questionsRoot.appendChild(
    section
  );

  stopForNowButton.textContent = (
    "Back to companions"
  );

  stopForNowButton.disabled = false;

  if (enterChatButton) {
    enterChatButton.hidden = false;
    enterChatButton.disabled = false;
    enterChatButton.textContent = (
      `Start chatting with ${completion.created.display_name}`
    );

    const enterStatus = document.createElement(
      "p"
    );

    enterStatus.className = (
      "creator-review-saved"
    );

    enterChatButton.onclick = () => {
      startChatWithCreatedCompanion(
        completion.created.id,
        enterChatButton,
        enterStatus
      );
    };

    if (
      enterChatButton.parentElement
      && !enterStatus.isConnected
    ) {
      enterChatButton.parentElement.appendChild(
        enterStatus
      );
    }
  }

  stopForNowNote.textContent = (
    "Choose this companion from the companion list "
    + "when you are ready to start chatting."
  );

  if (motionToggle) {
    const motionLabel = (
      motionToggle.closest(
        ".creator-motion-toggle"
      )
    );

    if (motionLabel) {
      motionLabel.hidden = true;
    }
  }
}


async function loadCreatorCompletion({
  autoplay = false,
} = {}) {
  const response = await fetch(
    "/api/creator/completion",
    {
      cache: "no-store",
    }
  );

  if (response.status === 409) {
    return false;
  }

  let payload = null;

  try {
    payload = await response.json();
  } catch (_error) {
    payload = null;
  }

  if (!response.ok) {
    throw new Error(
      (
        payload
        && payload.error
      )
        ? payload.error
        : "Could not load Creator completion."
    );
  }

  if (
    !payload
    || !payload.completion
  ) {
    throw new Error(
      "Creator completion response is incomplete."
    );
  }

  renderCreatorCompletion(
    payload.completion,
    {
      autoplay,
    }
  );

  return true;
}


async function createCompanionFromVoiceSetup(
  button,
  status
) {
  clearCreatorError();

  button.disabled = true;

  const creationAlreadySubmitted = (
    button.dataset.creationSubmitted
    === "true"
  );

  status.textContent = (
    creationAlreadySubmitted
      ? "Finishing companion creation…"
      : "Creating companion…"
  );

  try {
    if (!creationAlreadySubmitted) {
      // From this point onward a lost response is ambiguous:
      // the server may already have created the companion.
      // Retries therefore go directly through the idempotent
      // creation endpoint.
      button.dataset.creationSubmitted = (
        "true"
      );
    }

    const response = await fetch(
      "/api/creator/create",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({}),
      }
    );

    const payload = await response.json();

    if (!response.ok) {
      delete button.dataset.creationSubmitted;

      throw new Error(
        payload.error
        || "Could not create companion."
      );
    }

    if (payload.draft_cleanup_warning) {
      status.textContent = (
        `${payload.created.display_name} was created. `
        + payload.draft_cleanup_warning
        + " Click again to retry draft cleanup."
      );

      button.textContent = (
        "Retry draft cleanup"
      );

      button.disabled = false;

      return;
    }

    status.textContent = (
      `${payload.created.display_name} was created.`
    );

    const completionLoaded = (
      await loadCreatorCompletion({
        autoplay: true,
      })
    );

    if (!completionLoaded) {
      throw new Error(
        "Companion creation completed, but "
        + "the Ready screen is unavailable."
      );
    }
  } catch (error) {
    status.textContent = (
      error.message
      || "Could not create companion."
    );

    showCreatorError(
      error.message
      || "Could not create companion."
    );

    button.disabled = false;
  }
}


async function acceptReview(
  form,
  creator,
  button,
  status
) {
  clearCreatorError();

  button.disabled = true;
  status.textContent = (
    "Saving persona review…"
  );

  try {
    const updated = await persistReviewChanges(
      form,
      creator
    );

    if (
      updated.draft
      && updated.draft.saved === false
    ) {
      renderCreatorState(
        updated
      );

      throw new Error(
        "The persona review could not be saved. "
        + "Retry before continuing to Voice Setup."
      );
    }

    const accepted = await creatorPost(
      "/api/creator/review/accept",
      {}
    );

    renderCreatorState(
      accepted
    );
  } catch (error) {
    status.textContent = (
      error.message
      || "Could not continue to Voice Setup."
    );

    showCreatorError(
      error.message
      || "Could not continue to Voice Setup."
    );

    button.disabled = false;
  }
}


function renderFinalReview(
  creator
) {
  const review = creator.review;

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
    `Review ${review.display_name}`
  );

  const guidance = document.createElement(
    "p"
  );

  guidance.textContent = (
    "These are the generated persona sections. "
    + "Edit anything that does not feel right. "
    + "When the persona feels right, continue to Voice Setup."
  );

  introduction.append(
    heading,
    guidance
  );

  if (review.synthesis_edited) {
    const edited = document.createElement(
      "p"
    );

    edited.className = (
      "creator-review-saved"
    );

    edited.textContent = (
      "Manual review changes saved."
    );

    introduction.appendChild(
      edited
    );
  }

  questionsRoot.appendChild(
    introduction
  );

  const form = document.createElement(
    "form"
  );

  form.className = (
    "creator-review-form"
  );

  for (
    const field
    of reviewFieldOrder
  ) {
    const section = document.createElement(
      "section"
    );

    section.className = (
      "settings-card creator-review-section"
    );

    const label = document.createElement(
      "label"
    );

    label.htmlFor = (
      `creator-review-${field}`
    );

    label.textContent = (
      reviewFieldLabels[field]
    );

    const textarea = document.createElement(
      "textarea"
    );

    textarea.id = (
      `creator-review-${field}`
    );

    textarea.name = field;
    textarea.rows = 7;
    textarea.value = (
      review.synthesis[field]
      ?? ""
    );

    section.append(
      label,
      textarea
    );

    form.appendChild(
      section
    );
  }

  const actions = document.createElement(
    "div"
  );

  actions.className = (
    "creator-review-actions"
  );

  const save = document.createElement(
    "button"
  );

  save.type = "submit";
  save.className = "primary-button";
  save.textContent = "Save review changes";

  const continueButton = document.createElement(
    "button"
  );

  continueButton.type = "button";
  continueButton.className = "primary-button";
  continueButton.textContent = (
    "Continue to Voice Setup"
  );

  const status = document.createElement(
    "p"
  );

  status.className = (
    "creator-review-saved"
  );

  actions.append(
    save,
    continueButton
  );

  form.append(
    actions,
    status
  );

  form.addEventListener(
    "submit",
    (event) => {
      event.preventDefault();

      saveReviewChanges(
        form,
        creator
      );
    }
  );

  continueButton.addEventListener(
    "click",
    () => {
      acceptReview(
        form,
        creator,
        continueButton,
        status
      );
    }
  );

  questionsRoot.appendChild(
    form
  );
}
