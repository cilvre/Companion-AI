const stageTitle = document.querySelector(
  "#creator-stage-title"
);

const progressText = document.querySelector(
  "#creator-progress"
);

const questionsRoot = document.querySelector(
  "#creator-questions"
);

const creatorError = document.querySelector(
  "#creator-error"
);

const synthesisStatusRoot = document.querySelector(
  "#creator-synthesis-status"
);

const synthesisAlertRoot = document.querySelector(
  "#creator-synthesis-alert"
);

const stopForNowButton = document.querySelector(
  "#creator-stop-button"
);

const stopForNowNote = document.querySelector(
  "#creator-stop-note"
);


const synthesisOutputLabels = {
  identity: "Identity",
  personality: "Personality",
  conversation: "Conversation",
  relationship: "Relationship",
  inner_life: "Own life",
  presentation: "Voice presentation",
};

const synthesisOutputOrder = [
  "identity",
  "personality",
  "conversation",
  "relationship",
  "inner_life",
  "presentation",
];

const synthesisStatusLabels = {
  absent: "Not generated yet",
  synthesizing: "Generating…",
  ready: "Ready",
  stale: "Needs regeneration",
  failed: "Failed",
};

let synthesisPollTimer = null;


function showCreatorError(message) {
  creatorError.textContent = message;
  creatorError.hidden = false;
}


function clearCreatorError() {
  creatorError.textContent = "";
  creatorError.hidden = true;
}


function questionKindLabel(kind) {
  const labels = {
    single_choice: "Choose one",
    multi_choice: "Choose one or more",
    scale: "Scale",
    short_text: "Short answer",
    long_text: "Long answer",
  };

  return labels[kind] || kind;
}


function appendText(parent, tagName, text) {
  if (!text) {
    return;
  }

  const element = document.createElement(
    tagName
  );

  element.textContent = text;
  parent.appendChild(element);
}


function optionLabel(question, value) {
  const option = question.options.find(
    (candidate) => candidate.value === value
  );

  return option
    ? option.label
    : value;
}


function formattedAnswer(question) {
  if (question.skipped) {
    return "Skipped";
  }

  if (!question.answered) {
    return null;
  }

  if (Array.isArray(question.answer)) {
    return question.answer
      .map(
        (value) => optionLabel(
          question,
          value
        )
      )
      .join(", ");
  }

  if (
    question.kind === "single_choice"
  ) {
    return optionLabel(
      question,
      question.answer
    );
  }

  return String(question.answer);
}


function buildChoiceInput(
  form,
  question,
  {
    multiple,
  }
) {
  const fieldset = document.createElement(
    "fieldset"
  );

  for (const option of question.options) {
    const row = document.createElement(
      "label"
    );

    const input = document.createElement(
      "input"
    );

    input.type = (
      multiple
        ? "checkbox"
        : "radio"
    );

    input.name = "creator-answer";
    input.value = option.value;

    const text = document.createElement(
      "span"
    );

    text.textContent = (
      option.description
        ? `${option.label} — ${option.description}`
        : option.label
    );

    row.append(
      input,
      text
    );

    fieldset.appendChild(row);
  }

  form.appendChild(fieldset);
}


function buildScaleInput(
  form,
  question,
) {
  const fieldset = document.createElement(
    "fieldset"
  );

  if (
    question.scale_min_label
    || question.scale_max_label
  ) {
    appendText(
      fieldset,
      "p",
      [
        question.scale_min_label,
        question.scale_max_label,
      ]
        .filter(Boolean)
        .join(" ↔ ")
    );
  }

  for (let value = 1; value <= 5; value += 1) {
    const row = document.createElement(
      "label"
    );

    const input = document.createElement(
      "input"
    );

    input.type = "radio";
    input.name = "creator-answer";
    input.value = String(value);

    const text = document.createElement(
      "span"
    );

    text.textContent = String(value);

    row.append(
      input,
      text
    );

    fieldset.appendChild(row);
  }

  form.appendChild(fieldset);
}


function buildTextInput(
  form,
  question,
  {
    multiline,
  }
) {
  const input = document.createElement(
    multiline
      ? "textarea"
      : "input"
  );

  if (!multiline) {
    input.type = "text";
  }

  input.name = "creator-answer";

  if (question.placeholder) {
    input.placeholder = question.placeholder;
  }

  form.appendChild(input);
}


function readAnswer(
  form,
  question,
) {
  if (
    question.kind === "short_text"
    || question.kind === "long_text"
  ) {
    return form
      .querySelector(
        '[name="creator-answer"]'
      )
      .value;
  }

  if (
    question.kind
    === "multi_choice"
  ) {
    return Array.from(
      form.querySelectorAll(
        '[name="creator-answer"]:checked'
      )
    ).map(
      (input) => input.value
    );
  }

  const selected = form.querySelector(
    '[name="creator-answer"]:checked'
  );

  if (!selected) {
    throw new Error(
      "Choose an answer before continuing."
    );
  }

  if (
    question.kind === "scale"
  ) {
    return Number(
      selected.value
    );
  }

  return selected.value;
}


async function creatorPost(
  path,
  payload,
) {
  clearCreatorError();

  const response = await fetch(
    path,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(
        payload
      ),
    }
  );

  const result = await response.json();

  if (!response.ok) {
    const error = new Error(
      result.error
      || "Could not update creator state."
    );

    if (result.creator) {
      error.creator = result.creator;
    }

    throw error;
  }

  return result.creator;
}


async function submitAnswer(
  form,
  question,
) {
  try {
    const answer = readAnswer(
      form,
      question
    );

    const creator = await creatorPost(
      "/api/creator/answer",
      {
        question_id: question.id,
        answer,
      }
    );

    renderCreatorState(
      creator
    );
  } catch (error) {
    showCreatorError(
      error.message
      || "Could not save answer."
    );
  }
}


async function skipQuestion(
  question,
) {
  try {
    const creator = await creatorPost(
      "/api/creator/skip",
      {
        question_id: question.id,
      }
    );

    renderCreatorState(
      creator
    );
  } catch (error) {
    showCreatorError(
      error.message
      || "Could not skip question."
    );
  }
}


function buildQuestionForm(
  question,
) {
  const form = document.createElement(
    "form"
  );

  if (
    question.kind
    === "single_choice"
  ) {
    buildChoiceInput(
      form,
      question,
      {
        multiple: false,
      }
    );
  } else if (
    question.kind
    === "multi_choice"
  ) {
    buildChoiceInput(
      form,
      question,
      {
        multiple: true,
      }
    );
  } else if (
    question.kind === "scale"
  ) {
    buildScaleInput(
      form,
      question
    );
  } else if (
    question.kind === "short_text"
  ) {
    buildTextInput(
      form,
      question,
      {
        multiline: false,
      }
    );
  } else if (
    question.kind === "long_text"
  ) {
    buildTextInput(
      form,
      question,
      {
        multiline: true,
      }
    );
  } else {
    throw new Error(
      `Unsupported question kind: ${question.kind}`
    );
  }

  const actions = document.createElement(
    "div"
  );

  const saveButton = document.createElement(
    "button"
  );

  saveButton.type = "submit";
  saveButton.className = "primary-button";
  saveButton.textContent = "Save & continue";

  actions.appendChild(
    saveButton
  );

  if (!question.required) {
    const skipButton = document.createElement(
      "button"
    );

    skipButton.type = "button";
    skipButton.className = (
      "secondary-button"
    );

    skipButton.textContent = "Skip";

    skipButton.addEventListener(
      "click",
      () => skipQuestion(
        question
      )
    );

    actions.appendChild(
      skipButton
    );
  }

  form.appendChild(
    actions
  );

  form.addEventListener(
    "submit",
    (event) => {
      event.preventDefault();

      submitAnswer(
        form,
        question
      );
    }
  );

  return form;
}


function renderQuestion(
  question,
  creator,
) {
  const card = document.createElement(
    "article"
  );

  card.className = "settings-card";

  const heading = document.createElement(
    "div"
  );

  heading.className = (
    "settings-card-heading"
  );

  const copy = document.createElement(
    "div"
  );

  const title = document.createElement(
    "h2"
  );

  title.textContent = question.prompt;

  const kind = document.createElement(
    "p"
  );

  kind.textContent = (
    questionKindLabel(
      question.kind
    )
    + (
      question.required
        ? " · Required"
        : " · Optional"
    )
  );

  copy.append(
    title,
    kind
  );

  heading.appendChild(copy);
  card.appendChild(heading);

  appendText(
    card,
    "p",
    question.help_text
  );

  appendText(
    card,
    "p",
    question.guidance_note
  );

  if (question.examples.length) {
    appendText(
      card,
      "p",
      `Examples: ${
        question.examples.join("; ")
      }`
    );
  }

  const sectionComplete = (
    creator.section_progress.resolved_questions
    === creator.section_progress.visible_questions
  );

  if (
    question.id
    === creator.current_question_id
    && !sectionComplete
  ) {
    card.appendChild(
      buildQuestionForm(
        question
      )
    );
  } else {
    const answer = formattedAnswer(
      question
    );

    if (answer !== null) {
      appendText(
        card,
        "p",
        `Saved: ${answer}`
      );
    }
  }

  return card;
}


async function retrySynthesisOutput(
  output
) {
  try {
    const creator = await creatorPost(
      "/api/creator/retry",
      {
        output,
      }
    );

    renderCreatorState(
      creator
    );
  } catch (error) {
    if (error.creator) {
      renderCreatorState(
        error.creator
      );
    }

    showCreatorError(
      error.message
      || "Could not retry persona generation."
    );
  }
}


async function checkCreatorModel() {
  const result = synthesisAlertRoot.querySelector(
    ".creator-synthesis-model-result"
  );

  if (result) {
    result.textContent = (
      "Checking model…"
    );
  }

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
        || "Could not check the model."
      );
    }

    if (result) {
      result.textContent = (
        payload.model.ready
          ? (
              "The model is reachable. "
              + "Retry a failed persona section "
              + "successfully to continue."
            )
          : (
              payload.model.message
              || "The model is still unavailable."
            )
      );
    }
  } catch (error) {
    if (result) {
      result.textContent = (
        error.message
        || "Could not check the model."
      );
    }
  }
}


function renderSynthesisStatus(
  creator
) {
  synthesisStatusRoot.replaceChildren();

  const heading = document.createElement(
    "div"
  );

  heading.className = (
    "creator-synthesis-heading"
  );

  const title = document.createElement(
    "h2"
  );

  title.textContent = "Persona generation";

  const summary = document.createElement(
    "p"
  );

  summary.textContent = (
    "Generated sections are built independently "
    + "while you continue the questionnaire."
  );

  heading.append(
    title,
    summary
  );

  synthesisStatusRoot.appendChild(
    heading
  );

  const list = document.createElement(
    "div"
  );

  list.className = (
    "creator-synthesis-list"
  );

  for (
    const output
    of synthesisOutputOrder
  ) {
    const generation = (
      creator.synthesis[output]
    );

    const row = document.createElement(
      "div"
    );

    row.className = (
      "creator-synthesis-row"
    );

    row.dataset.status = (
      generation.status
    );

    const copy = document.createElement(
      "div"
    );

    const label = document.createElement(
      "strong"
    );

    label.textContent = (
      synthesisOutputLabels[output]
    );

    const state = document.createElement(
      "span"
    );

    state.className = (
      "creator-synthesis-state"
    );

    state.textContent = (
      synthesisStatusLabels[
        generation.status
      ]
      || generation.status
    );

    copy.append(
      label,
      state
    );

    row.appendChild(
      copy
    );

    if (
      generation.status === "failed"
      || generation.status === "stale"
    ) {
      const retry = document.createElement(
        "button"
      );

      retry.type = "button";
      retry.className = (
        "secondary-button "
        + "creator-synthesis-retry"
      );

      retry.textContent = (
        generation.status === "stale"
          ? "Regenerate"
          : "Retry"
      );

      retry.addEventListener(
        "click",
        () => retrySynthesisOutput(
          output
        )
      );

      row.appendChild(
        retry
      );
    }

    if (generation.error_message) {
      const error = document.createElement(
        "p"
      );

      error.className = (
        "creator-synthesis-error"
      );

      error.textContent = (
        generation.error_message
      );

      row.appendChild(
        error
      );
    }

    list.appendChild(
      row
    );
  }

  synthesisStatusRoot.appendChild(
    list
  );
}


function renderSynthesisAlert(
  creator
) {
  const health = (
    creator.synthesis_health
  );

  synthesisAlertRoot.replaceChildren();

  if (!health.progression_blocked) {
    synthesisAlertRoot.hidden = true;
    return;
  }

  synthesisAlertRoot.hidden = false;

  const title = document.createElement(
    "h2"
  );

  title.textContent = (
    "Model generation needs attention"
  );

  const message = document.createElement(
    "p"
  );

  message.textContent = (
    `${health.consecutive_failures} synthesis attempts `
    + "have failed in a row. Check the model and "
    + "successfully retry a failed persona section "
    + "before continuing."
  );

  const actions = document.createElement(
    "div"
  );

  actions.className = (
    "creator-synthesis-alert-actions"
  );

  const check = document.createElement(
    "button"
  );

  check.type = "button";
  check.className = "secondary-button";
  check.textContent = "Check model";

  check.addEventListener(
    "click",
    checkCreatorModel
  );

  actions.appendChild(
    check
  );

  const firstFailed = (
    synthesisOutputOrder.find(
      (output) => (
        creator.synthesis[
          output
        ].status === "failed"
      )
    )
  );

  if (firstFailed) {
    const retry = document.createElement(
      "button"
    );

    retry.type = "button";
    retry.className = "primary-button";
    retry.textContent = "Retry failed";

    retry.addEventListener(
      "click",
      () => retrySynthesisOutput(
        firstFailed
      )
    );

    actions.appendChild(
      retry
    );
  }

  const result = document.createElement(
    "p"
  );

  result.className = (
    "creator-synthesis-model-result"
  );

  synthesisAlertRoot.append(
    title,
    message,
    actions,
    result
  );
}


function scheduleSynthesisPoll(
  creator
) {
  if (synthesisPollTimer !== null) {
    clearTimeout(
      synthesisPollTimer
    );

    synthesisPollTimer = null;
  }

  const generating = Object.values(
    creator.synthesis
  ).some(
    (generation) => (
      generation.status
      === "synthesizing"
    )
  );

  if (!generating) {
    return;
  }

  synthesisPollTimer = setTimeout(
    () => {
      synthesisPollTimer = null;

      loadCreatorState({
        preserveError: true,
      });
    },
    700
  );
}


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


async function createCompanionFromReview(
  form,
  creator,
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
      // Persist exactly what is visible before crossing the
      // irreversible companion-persistence boundary.
      await persistReviewChanges(
        form,
        creator
      );

      // From this point onward a lost response is ambiguous:
      // the server may already have created the companion.
      // Retries therefore go directly through the idempotent
      // creation endpoint instead of trying to edit Review again.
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
      // A normal HTTP failure from the creation endpoint means
      // persistence did not succeed. Review remains authoritative
      // and may be saved again before another attempt.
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

    window.location.assign(
      "/"
    );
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


async function loadCreatorVoices(
  select,
  status,
  saveButton
) {
  status.textContent = (
    "Loading available voices…"
  );

  saveButton.disabled = true;

  try {
    const response = await fetch(
      "/api/creator/voices",
      {
        cache: "no-store",
      }
    );

    const payload = await response.json();

    if (!response.ok) {
      throw new Error(
        payload.error
        || "Could not load available voices."
      );
    }

    select.replaceChildren();

    const placeholder = document.createElement(
      "option"
    );

    placeholder.value = "";
    placeholder.textContent = (
      "Choose an installed voice…"
    );

    select.appendChild(
      placeholder
    );

    for (
      const voice
      of payload.voices
    ) {
      const option = document.createElement(
        "option"
      );

      option.value = voice.id;
      option.textContent = (
        voice.display_name
      );

      select.appendChild(
        option
      );
    }

    if (
      payload.selected
      && payload.selected.kind === "existing"
    ) {
      select.value = (
        payload.selected.id
      );

      status.textContent = (
        `Selected: ${
          payload.selected.display_name
        }`
      );
    } else if (
      payload.selected
      && payload.selected.kind === "clone"
    ) {
      status.textContent = (
        "A cloned voice is currently selected. "
        + "Choosing an installed voice will replace it."
      );
    } else if (
      payload.voices.length
    ) {
      status.textContent = (
        "Choose the voice that sounds most like them."
      );
    } else {
      status.textContent = (
        "No installed voices are currently available."
      );
    }

    saveButton.disabled = (
      select.value === ""
    );
  } catch (error) {
    select.replaceChildren();

    status.textContent = (
      error.message
      || "Could not load available voices."
    );

    saveButton.disabled = true;
  }
}


async function saveCreatorVoice(
  select,
  status,
  saveButton
) {
  const voiceId = select.value;

  if (!voiceId) {
    status.textContent = (
      "Choose a voice first."
    );

    return;
  }

  saveButton.disabled = true;

  const option = (
    select.selectedOptions[0]
  );

  try {
    const creator = await creatorPost(
      "/api/creator/voice",
      {
        voice_id: voiceId,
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
        "The voice was selected, but the draft "
        + "could not be saved."
      );

      showCreatorError(
        "Your voice choice is active for this session, "
        + "but it could not be autosaved"
        + (
          creator.draft.error_message
            ? `: ${creator.draft.error_message}`
            : "."
        )
      );

      return;
    }

    status.textContent = (
      `Selected: ${option.textContent}. Saved.`
    );
  } catch (error) {
    status.textContent = (
      error.message
      || "Could not save the voice selection."
    );
  } finally {
    saveButton.disabled = (
      select.value === ""
    );
  }
}


function buildExistingVoicePicker() {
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
    "Choose their voice"
  );

  const guidance = document.createElement(
    "p"
  );

  guidance.textContent = (
    "Choose from the voices already available "
    + "on this system. You can change it later."
  );

  const label = document.createElement(
    "label"
  );

  label.htmlFor = (
    "creator-existing-voice"
  );

  label.textContent = (
    "Installed voice"
  );

  const select = document.createElement(
    "select"
  );

  select.id = (
    "creator-existing-voice"
  );

  select.disabled = true;

  const saveButton = document.createElement(
    "button"
  );

  saveButton.type = "button";
  saveButton.className = "primary-button";
  saveButton.textContent = "Use this voice";
  saveButton.disabled = true;

  const status = document.createElement(
    "p"
  );

  status.className = (
    "creator-review-saved"
  );

  select.addEventListener(
    "change",
    () => {
      saveButton.disabled = (
        select.value === ""
      );
    }
  );

  saveButton.addEventListener(
    "click",
    () => {
      saveCreatorVoice(
        select,
        status,
        saveButton
      );
    }
  );

  section.append(
    heading,
    guidance,
    label,
    select,
    saveButton,
    status
  );

  loadCreatorVoices(
    select,
    status,
    saveButton
  ).finally(
    () => {
      select.disabled = false;
    }
  );

  return section;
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
    + "Edit anything that does not feel right, then "
    + "choose their voice below."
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

  actions.appendChild(
    save
  );

  form.appendChild(
    actions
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

  questionsRoot.appendChild(
    form
  );

  questionsRoot.appendChild(
    buildExistingVoicePicker()
  );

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

  createGuidance.textContent = (
    "When the review and voice are ready, "
    + "create the companion."
  );

  const createButton = document.createElement(
    "button"
  );

  createButton.type = "button";
  createButton.className = "primary-button";
  createButton.textContent = (
    `Create ${review.display_name}`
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
      createCompanionFromReview(
        form,
        creator,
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


async function continueSection() {
  try {
    const creator = await creatorPost(
      "/api/creator/continue",
      {}
    );

    renderCreatorState(
      creator
    );
  } catch (error) {
    if (error.creator) {
      renderCreatorState(
        error.creator
      );
    }

    showCreatorError(
      error.message
      || "Could not confirm section."
    );
  }
}


function updateStopForNow(
  creator
) {
  const durablySaved = (
    creator.draft
    && creator.draft.saved === true
  );

  stopForNowButton.disabled = (
    !durablySaved
  );

  if (durablySaved) {
    stopForNowNote.textContent = (
      "Your progress is saved automatically."
    );
  } else {
    stopForNowNote.textContent = (
      "Stay on this page until your progress "
      + "can be saved."
    );
  }
}


function stopForNow() {
  if (stopForNowButton.disabled) {
    return;
  }

  window.location.assign(
    "/"
  );
}


function renderCreatorState(
  creator,
  {
    preserveError = false,
  } = {}
) {
  if (!preserveError) {
    clearCreatorError();
  }

  updateStopForNow(
    creator
  );

  if (
    creator.draft
    && creator.draft.saved === false
  ) {
    showCreatorError(
      "Your companion creation is still open, "
      + "but it could not be autosaved"
      + (
        creator.draft.error_message
          ? `: ${creator.draft.error_message}`
          : "."
      )
    );
  }

  document.body.dataset.creatorStage = (
    creator.stage.id
  );

  stageTitle.textContent = (
    creator.stage.title
  );

  if (
    creator.stage.id === "review"
    && creator.review.status === "ready"
  ) {
    progressText.textContent = (
      "Review the generated persona before continuing."
    );
  } else if (
    creator.stage.id === "persona_synthesis"
  ) {
    progressText.textContent = (
      "Finishing the generated persona sections…"
    );
  } else {
    progressText.textContent = (
      `${creator.section_progress.resolved_questions}`
      + ` of ${creator.section_progress.visible_questions}`
      + " questions resolved in this section."
    );
  }

  renderSynthesisStatus(
    creator
  );

  renderSynthesisAlert(
    creator
  );

  questionsRoot.replaceChildren();

  if (
    creator.stage.id === "review"
    && creator.review.status === "ready"
  ) {
    renderFinalReview(
      creator
    );

    scheduleSynthesisPoll(
      creator
    );

    return;
  }

  if (
    creator.stage.id === "persona_synthesis"
  ) {
    appendText(
      questionsRoot,
      "p",
      "Preparing the final review. "
      + "This page will update automatically."
    );

    scheduleSynthesisPoll(
      creator
    );

    return;
  }

  for (
    const question
    of creator.questions
  ) {
    questionsRoot.appendChild(
      renderQuestion(
        question,
        creator
      )
    );
  }

  if (!creator.questions.length) {
    appendText(
      questionsRoot,
      "p",
      "This section has no questions."
    );
  }

  if (
    creator.section_progress.visible_questions
    > 0
    && creator.section_progress.resolved_questions
    === creator.section_progress.visible_questions
  ) {
    const continueButton = document.createElement(
      "button"
    );

    continueButton.type = "button";
    continueButton.className = "primary-button";
    continueButton.textContent = "Review & continue";
    continueButton.disabled = (
      creator
      .synthesis_health
      .progression_blocked
    );

    continueButton.addEventListener(
      "click",
      continueSection
    );

    questionsRoot.appendChild(
      continueButton
    );
  }

  scheduleSynthesisPoll(
    creator
  );
}


async function loadCreatorState(
  {
    preserveError = false,
  } = {}
) {
  try {
    const response = await fetch(
      "/api/creator/state",
      {
        cache: "no-store",
      }
    );

    const payload = await response.json();

    if (!response.ok) {
      throw new Error(
        payload.error
        || "Could not load creator state."
      );
    }

    renderCreatorState(
      payload.creator,
      {
        preserveError,
      }
    );
  } catch (error) {
    showCreatorError(
      error.message
      || "Could not load creator state."
    );
  }
}


stopForNowButton.addEventListener(
  "click",
  stopForNow
);


loadCreatorState();
