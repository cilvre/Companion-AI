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


const motionToggle = document.querySelector(
  "#creator-motion-toggle"
);

const CREATOR_MOTION_STORAGE_KEY = (
  "companion.creator.motion"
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

  fieldset.className = "creator-choice-grid";

  const selectedValues = new Set(
    (
      question.answered
      && !question.skipped
    )
      ? (
          Array.isArray(question.answer)
            ? question.answer
            : [question.answer]
        )
      : []
  );

  for (const option of question.options) {
    const row = document.createElement(
      "label"
    );

    row.className = "creator-option";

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

    input.checked = selectedValues.has(
      option.value
    );

    const copy = document.createElement(
      "span"
    );

    copy.className = "creator-option-copy";

    const label = document.createElement(
      "strong"
    );

    label.textContent = option.label;

    copy.appendChild(
      label
    );

    if (option.description) {
      const description = document.createElement(
        "span"
      );

      description.className = (
        "creator-option-description"
      );

      description.textContent = (
        option.description
      );

      copy.appendChild(
        description
      );
    }

    row.append(
      input,
      copy
    );

    fieldset.appendChild(
      row
    );
  }

  form.appendChild(
    fieldset
  );
}


function updateScaleDots(
  input,
  dots
) {
  const selected = (
    input.dataset.selected === "true"
  );

  const value = Number(
    input.value
  );

  for (
    const dot
    of dots.querySelectorAll(
      ".creator-scale-dot"
    )
  ) {
    dot.dataset.active = String(
      selected
      && Number(
        dot.dataset.value
      ) === value
    );
  }
}


function buildScaleInput(
  form,
  question,
) {
  const fieldset = document.createElement(
    "fieldset"
  );

  fieldset.className = (
    "creator-scale-slider"
  );

  if (
    question.scale_min_label
    || question.scale_max_label
  ) {
    const endpoints = document.createElement(
      "div"
    );

    endpoints.className = (
      "creator-scale-endpoints"
    );

    const minimum = document.createElement(
      "span"
    );

    minimum.textContent = (
      question.scale_min_label
      || ""
    );

    const maximum = document.createElement(
      "span"
    );

    maximum.textContent = (
      question.scale_max_label
      || ""
    );

    endpoints.append(
      minimum,
      maximum
    );

    fieldset.appendChild(
      endpoints
    );
  }

  const control = document.createElement(
    "div"
  );

  control.className = (
    "creator-scale-control"
  );

  const track = document.createElement(
    "div"
  );

  track.className = (
    "creator-scale-track"
  );

  track.setAttribute(
    "aria-hidden",
    "true"
  );

  for (
    let value = 1;
    value <= 5;
    value += 1
  ) {
    const dot = document.createElement(
      "span"
    );

    dot.className = "creator-scale-dot";

    dot.dataset.value = String(
      value
    );

    dot.dataset.active = "false";

    track.appendChild(
      dot
    );
  }

  const input = document.createElement(
    "input"
  );

  input.type = "range";
  input.name = "creator-answer";
  input.className = "creator-scale-input";

  input.min = "1";
  input.max = "5";
  input.step = "1";

  input.setAttribute(
    "aria-label",
    question.prompt
  );

  const hasSavedAnswer = (
    question.answered
    && !question.skipped
  );

  input.value = String(
    hasSavedAnswer
      ? Number(
          question.answer
        )
      : 3
  );

  input.dataset.selected = String(
    hasSavedAnswer
  );

  input.addEventListener(
    "input",
    () => {
      input.dataset.selected = "true";

      updateScaleDots(
        input,
        track
      );
    }
  );

  control.append(
    track,
    input
  );

  fieldset.appendChild(
    control
  );

  updateScaleDots(
    input,
    track
  );

  form.appendChild(
    fieldset
  );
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
  } else {
    input.rows = 5;
  }

  input.name = "creator-answer";
  input.className = "creator-text-answer";

  if (
    question.answered
    && !question.skipped
    && question.answer !== null
  ) {
    input.value = String(
      question.answer
    );
  }

  if (question.placeholder) {
    input.placeholder = question.placeholder;
  }

  form.appendChild(
    input
  );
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
    question.kind === "scale"
  ) {
    const input = form.querySelector(
      'input[type="range"][name="creator-answer"]'
    );

    if (
      !input
      || input.dataset.selected !== "true"
    ) {
      throw new Error(
        "Move the slider to choose an answer "
        + "before continuing."
      );
    }

    return Number(
      input.value
    );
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
      + `response (HTTP ${response.status}). `
      + "Restart run_web.py and reload the page."
    );
  }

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


function currentQuestionIndex(
  creator
) {
  return creator.questions.findIndex(
    (question) => (
      question.id
      === creator.current_question_id
    )
  );
}


function creatorCanGoBack(
  creator
) {
  const index = currentQuestionIndex(
    creator
  );

  return (
    index > 0
    || (
      Array.isArray(
        creator.completed_stage_ids
      )
      && creator.completed_stage_ids.length > 0
    )
  );
}


function storedCreatorMotionMode() {
  try {
    return localStorage.getItem(
      CREATOR_MOTION_STORAGE_KEY
    );
  } catch (_error) {
    return null;
  }
}


function reducedMotionPreferred() {
  const stored = storedCreatorMotionMode();

  if (stored === "full") {
    return false;
  }

  if (stored === "reduced") {
    return true;
  }

  return (
    window.matchMedia
    && window.matchMedia(
      "(prefers-reduced-motion: reduce)"
    ).matches
  );
}


function initializeCreatorMotionPreference() {
  if (!motionToggle) {
    return;
  }

  motionToggle.checked = (
    !reducedMotionPreferred()
  );

  motionToggle.addEventListener(
    "change",
    () => {
      try {
        localStorage.setItem(
          CREATOR_MOTION_STORAGE_KEY,
          (
            motionToggle.checked
              ? "full"
              : "reduced"
          )
        );
      } catch (_error) {
        // Motion preference persistence is optional.
      }
    }
  );
}


async function transitionCreatorState(
  creator,
  direction
) {
  const current = questionsRoot.querySelector(
    ".creator-question-card"
  );

  if (
    !current
    || reducedMotionPreferred()
    || (
      current.dataset.questionId
      === creator.current_question_id
    )
  ) {
    renderCreatorState(
      creator
    );
    return;
  }

  const forward = (
    direction === "forward"
  );

  const outgoingOffset = (
    forward
      ? "-105%"
      : "105%"
  );

  const incomingOffset = (
    forward
      ? "105%"
      : "-105%"
  );

  try {
    const outgoing = current.animate(
      [
        {
          opacity: 1,
          transform: "translateX(0)",
        },
        {
          opacity: 0.28,
          transform: (
            `translateX(${outgoingOffset})`
          ),
        },
      ],
      {
        duration: 220,
        easing: "cubic-bezier(0.4, 0, 0.8, 0.4)",
        fill: "forwards",
      }
    );

    await outgoing.finished;
  } catch (_error) {
    // A cancelled transition is safe; authoritative state
    // still comes from the server response below.
  }

  renderCreatorState(
    creator
  );

  const incoming = questionsRoot.querySelector(
    ".creator-question-card"
  );

  if (!incoming) {
    return;
  }

  incoming.animate(
    [
      {
        opacity: 0.28,
        transform: (
          `translateX(${incomingOffset})`
        ),
      },
      {
        opacity: 1,
        transform: "translateX(0)",
      },
    ],
    {
      duration: 260,
      easing: "cubic-bezier(0.16, 1, 0.3, 1)",
    }
  );
}


function formHasAnswer(
  form,
  question
) {
  if (
    question.kind === "short_text"
    || question.kind === "long_text"
  ) {
    const input = form.elements[
      "creator-answer"
    ];

    return (
      typeof input.value === "string"
      && input.value.trim() !== ""
    );
  }

  if (
    question.kind === "scale"
  ) {
    const input = form.querySelector(
      'input[type="range"][name="creator-answer"]'
    );

    return Boolean(
      input
      && input.dataset.selected === "true"
    );
  }

  return Boolean(
    form.querySelector(
      '[name="creator-answer"]:checked'
    )
  );
}


async function advanceAfterQuestion(
  creator,
  questionId
) {
  const sectionComplete = (
    creator
    .section_progress
    .resolved_questions
    === creator
    .section_progress
    .visible_questions
  );

  // The backend advances to the next visible question whenever one
  // exists. Therefore the submitted id remains current only when the
  // user has actually reached the final visible question. This matters
  // when reviewing an already-complete section: Save & continue should
  // walk forward one card at a time instead of immediately reconfirming
  // and jumping out of the section.
  const reachedEnd = (
    creator.current_question_id
    === questionId
  );

  if (
    sectionComplete
    && reachedEnd
    && !creator
      .synthesis_health
      .progression_blocked
  ) {
    return creatorPost(
      "/api/creator/continue",
      {}
    );
  }

  return creator;
}


async function submitAnswer(
  form,
  question,
) {
  try {
    let creator;

    if (
      question.skipped
      && !formHasAnswer(
        form,
        question
      )
    ) {
      creator = await creatorPost(
        "/api/creator/skip",
        {
          question_id: question.id,
        }
      );
    } else {
      const answer = readAnswer(
        form,
        question
      );

      creator = await creatorPost(
        "/api/creator/answer",
        {
          question_id: question.id,
          answer,
        }
      );
    }

    creator = await advanceAfterQuestion(
      creator,
      question.id
    );

    await transitionCreatorState(
      creator,
      "forward"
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
    let creator = await creatorPost(
      "/api/creator/skip",
      {
        question_id: question.id,
      }
    );

    creator = await advanceAfterQuestion(
      creator,
      question.id
    );

    await transitionCreatorState(
      creator,
      "forward"
    );
  } catch (error) {
    showCreatorError(
      error.message
      || "Could not skip question."
    );
  }
}


async function goBack(
  creator
) {
  try {
    const previousQuestionId = (
      creator.current_question_id
    );

    const updated = await creatorPost(
      "/api/creator/back",
      {}
    );

    if (
      updated.current_question_id
      === previousQuestionId
    ) {
      renderCreatorState(
        updated
      );
      return;
    }

    await transitionCreatorState(
      updated,
      "backward"
    );
  } catch (error) {
    showCreatorError(
      error.message
      || "Could not return to the previous question."
    );
  }
}


function buildQuestionForm(
  question,
  creator
) {
  const form = document.createElement(
    "form"
  );

  form.className = "creator-question-form";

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

  actions.className = (
    "creator-question-actions"
  );

  if (
    creatorCanGoBack(
      creator
    )
  ) {
    const backButton = document.createElement(
      "button"
    );

    backButton.type = "button";
    backButton.className = (
      "secondary-button creator-back-button"
    );

    backButton.textContent = "Back";

    backButton.addEventListener(
      "click",
      () => goBack(
        creator
      )
    );

    actions.appendChild(
      backButton
    );
  }

  if (!question.required) {
    const skipButton = document.createElement(
      "button"
    );

    skipButton.type = "button";
    skipButton.className = (
      "secondary-button"
    );

    skipButton.textContent = (
      question.skipped
        ? "Keep skipped"
        : "Skip"
    );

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

  const saveButton = document.createElement(
    "button"
  );

  saveButton.type = "submit";
  saveButton.className = "primary-button";

  saveButton.textContent = (
    question.skipped
      ? "Continue"
      : (
          question.answered
            ? "Save changes & continue"
            : "Save & continue"
        )
  );

  actions.appendChild(
    saveButton
  );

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


function appendQuestionNote(
  parent,
  text,
  className
) {
  if (!text) {
    return;
  }

  const element = document.createElement(
    "p"
  );

  element.className = className;
  element.textContent = text;

  parent.appendChild(
    element
  );
}


function renderQuestion(
  question,
  creator,
) {
  const card = document.createElement(
    "article"
  );

  card.className = (
    "settings-card creator-question-card"
  );

  card.dataset.questionId = (
    question.id
  );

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

  kind.className = "creator-question-kind";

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

  heading.appendChild(
    copy
  );

  card.appendChild(
    heading
  );

  appendQuestionNote(
    card,
    question.help_text,
    "creator-question-help"
  );

  appendQuestionNote(
    card,
    question.guidance_note,
    "creator-question-guidance"
  );

  if (question.examples.length) {
    appendQuestionNote(
      card,
      `Examples: ${
        question.examples.join("; ")
      }`,
      "creator-question-examples"
    );
  }

  card.appendChild(
    buildQuestionForm(
      question,
      creator
    )
  );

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

  const synthesisGenerating = Object.values(
    creator.synthesis
  ).some(
    (generation) => (
      generation.status
      === "synthesizing"
    )
  );

  const voiceDelivery = (
    creator.voice_setup
    && creator.voice_setup.delivery
  );

  const deliveryProvisioning = Boolean(
    voiceDelivery
    && voiceDelivery.status
    === "provisioning"
  );

  const gpuSwapActive = Boolean(
    creator.voice_setup
    && creator.voice_setup.gpu_swap
    && !creator.voice_setup.gpu_swap.failed
  );

  const generationActive = Boolean(
    creator.voice_setup
    && creator.voice_setup.generation
    && creator.voice_setup.generation.status === "generating"
  );

  const readyGreeting = (
    creator.ready_greeting_generation
    || {
      status: "not_started",
      attempt_number: 0,
      error_message: null,
    }
  );

  const greetingGenerating = (
    readyGreeting.status
    === "generating"
  );

  if (
    !synthesisGenerating
    && !deliveryProvisioning
    && !greetingGenerating
    && !gpuSwapActive
    && !generationActive
  ) {
    return;
  }

  synthesisPollTimer = setTimeout(
    () => {
      synthesisPollTimer = null;

      const preserveQuestionForm = (
        document.body.dataset.creatorStage
        !== "voice_setup"
      );

      loadCreatorState({
        preserveError: true,
        preserveQuestionForm,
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

  synthesisStatusRoot.replaceChildren();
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


async function initializeCreatorPage() {
  try {
    const completed = await loadCreatorCompletion({
      autoplay: true,
    });

    if (completed) {
      return;
    }
  } catch (error) {
    showCreatorError(
      error.message
      || "Could not load Creator completion."
    );

    return;
  }

  await loadCreatorState();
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
  designButton.className = "primary-button";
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
  cloneButton.textContent = (
    "Clone from a voice clip"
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

  section.append(
    heading,
    guidance,
    designButton,
    cloneButton,
    deferButton,
    noVoiceButton,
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


function renderCreatorVoiceDesignCandidates(
  root,
  candidates,
  status
) {
  root.replaceChildren();

  const designedCandidates = (
    candidates.filter(
      (candidate) => (
        candidate
        && candidate.kind === "designed"
      )
    )
  );

  if (
    designedCandidates.length === 0
  ) {
    const empty = document.createElement(
      "p"
    );

    empty.textContent = (
      "No designed voice previews yet."
    );

    root.appendChild(
      empty
    );

    return;
  }

  for (
    const candidate
    of designedCandidates
  ) {
    const row = document.createElement(
      "div"
    );

    row.className = (
      "creator-review-section"
    );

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
    auditionButton.textContent = (
      "Audition"
    );

    auditionButton.addEventListener(
      "click",
      async () => {
        clearCreatorError();

        auditionButton.disabled = true;

        status.textContent = (
          "Playing voice preview…"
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

    actions.append(
      auditionButton,
      keepButton,
      acceptButton
    );

    row.append(
      name,
      actions
    );

    root.appendChild(
      row
    );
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
  generation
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

  label.textContent = (
    "Describe the voice"
  );

  const description = document.createElement(
    "textarea"
  );

  description.rows = 5;
  description.maxLength = 500;

  // The 700ms poll re-renders this subflow while a batch runs;
  // restore the draft so polling never wipes what was typed.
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
    backButton,
    status
  );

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
  generation
) {
  if (flow === "design") {
    const designSection = buildVoiceDesignSubflow(
      generation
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
    "Voice cloning controls are not available in this "
    + "build yet. This Clone workspace is resumable, "
    + "so you can return to Voice Setup without losing it."
  );

  const backButton = document.createElement(
    "button"
  );

  backButton.type = "button";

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
      "Writing their first message. "
      + "You can leave this page and resume later."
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
      + " You can leave this page and resume later."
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
              "Voice delivery was interrupted "
              + "before it finished."
            )
          : (
              "Voice delivery could not be prepared."
            )
      )
    );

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
  } else {
    heading.textContent = (
      "Voice accepted"
    );

    status.textContent = (
      "Their canonical voice is accepted. "
      + "Runtime voice delivery has not started."
    );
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
    "The persona is accepted. Create or clone a voice, "
    + "choose Not now, or explicitly choose No voice."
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
          voiceSetup.generation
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
    creator.stage.id === "voice_setup"
    && creator.review.status === "ready"
  ) {
    const delivery = (
      creator.voice_setup
      && creator.voice_setup.delivery
    );

    const greetingGeneration = (
      creator.ready_greeting_generation
      || {}
    );

    progressText.textContent = (
      delivery
      && delivery.status === "provisioning"
        ? "Finding their voice..."
        : (
            greetingGeneration.status
            === "generating"
              ? "Getting ready to say hello..."
              : (
                  "Create or clone a voice, choose Not now, "
                  + "or choose No voice."
                )
          )
    );
  } else if (
    creator.stage.id === "persona_synthesis"
  ) {
    progressText.textContent = (
      "Finishing the generated persona sections…"
    );
  } else {
    const index = currentQuestionIndex(
      creator
    );

    const position = (
      index >= 0
        ? (
            `Question ${index + 1} `
            + `of ${creator.questions.length}`
          )
        : "Questionnaire section"
    );

    progressText.textContent = (
      `${position} · `
      + `${creator.section_progress.resolved_questions} `
      + `of ${creator.section_progress.visible_questions} resolved`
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
    creator.stage.id === "voice_setup"
    && creator.review.status === "ready"
  ) {
    renderVoiceSetup(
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

  const currentQuestion = (
    creator.questions.find(
      (question) => (
        question.id
        === creator.current_question_id
      )
    )
  );

  if (currentQuestion) {
    questionsRoot.appendChild(
      renderQuestion(
        currentQuestion,
        creator
      )
    );
  } else if (!creator.questions.length) {
    appendText(
      questionsRoot,
      "p",
      "This section has no questions."
    );
  } else {
    appendText(
      questionsRoot,
      "p",
      "No active question is available."
    );
  }

  if (
    !currentQuestion
    && creator.section_progress.resolved_questions
    === creator.section_progress.visible_questions
    && !creator
      .synthesis_health
      .progression_blocked
  ) {
    const continueButton = document.createElement(
      "button"
    );

    continueButton.type = "button";
    continueButton.className = (
      "primary-button "
      + "creator-section-continue"
    );

    continueButton.textContent = "Continue";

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
    preserveQuestionForm = false,
  } = {}
) {
  const pollOriginStage = (
    preserveQuestionForm
      ? (
          document.body.dataset.creatorStage
          || null
        )
      : null
  );

  const pollOriginCard = (
    preserveQuestionForm
      ? questionsRoot.querySelector(
          ".creator-question-card"
        )
      : null
  );

  const pollOriginQuestion = (
    pollOriginCard
      ? pollOriginCard.dataset.questionId
      : null
  );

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

    if (preserveQuestionForm) {
      const currentCard = (
        questionsRoot.querySelector(
          ".creator-question-card"
        )
      );

      const currentQuestion = (
        currentCard
          ? currentCard.dataset.questionId
          : null
      );

      const browserStillAtPollOrigin = (
        (
          document.body.dataset.creatorStage
          || null
        ) === pollOriginStage
        && currentQuestion
        === pollOriginQuestion
      );

      // A user action completed while this poll was in flight.
      // Its response is newer than this poll, so never render the
      // stale polling snapshot over the new question.
      if (!browserStillAtPollOrigin) {
        return;
      }

      const serverStillAtPollOrigin = (
        payload.creator.stage.id
        === pollOriginStage
        && (
          payload.creator.current_question_id
          ?? null
        ) === pollOriginQuestion
      );

      if (serverStillAtPollOrigin) {
        // Synthesis state may change while the user is actively making
        // selections. Refresh only the background/status surfaces so
        // unchecked text, choices, and slider state remain untouched.
        updateStopForNow(
          payload.creator
        );

        if (
          payload.creator.draft
          && payload.creator.draft.saved === false
        ) {
          showCreatorError(
            "Your companion creation is still open, "
            + "but it could not be autosaved"
            + (
              payload.creator.draft.error_message
                ? (
                    `: ${
                      payload
                      .creator
                      .draft
                      .error_message
                    }`
                  )
                : "."
            )
          );
        }

        renderSynthesisStatus(
          payload.creator
        );

        renderSynthesisAlert(
          payload.creator
        );

        scheduleSynthesisPoll(
          payload.creator
        );

        return;
      }
    }

    // The authoritative stage/question actually changed, such as the
    // final synthesis stage becoming the review stage. In that case a
    // full render is appropriate.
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


initializeCreatorMotionPreference();

initializeCreatorPage();
