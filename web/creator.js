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
        preserveQuestionForm: true,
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
      payload.selected
      && payload.selected.kind === "deferred"
    ) {
      status.textContent = (
        "No voice is configured yet. "
        + "You can choose one now or add one later."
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


async function deferCreatorVoice(
  button,
  status
) {
  clearCreatorError();

  button.disabled = true;

  status.textContent = (
    "Saving your choice…"
  );

  try {
    const creator = await creatorPost(
      "/api/creator/voice/defer",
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
        "Not now is selected, but the draft "
        + "could not be saved."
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


function buildDeferredVoiceChoice() {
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
    "Not ready to choose a voice?"
  );

  const guidance = document.createElement(
    "p"
  );

  guidance.textContent = (
    "You can finish creating this companion without "
    + "a voice and add one later."
  );

  const button = document.createElement(
    "button"
  );

  button.type = "button";

  // Choosing a voice remains the primary path. This is deliberately
  // a normal secondary action rather than another primary button.
  button.textContent = (
    "Not now — add a voice later"
  );

  const status = document.createElement(
    "p"
  );

  status.className = (
    "creator-review-saved"
  );

  button.addEventListener(
    "click",
    () => {
      deferCreatorVoice(
        button,
        status
      );
    }
  );

  section.append(
    heading,
    guidance,
    button,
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


function renderVoiceSetup(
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
    `Choose ${review.display_name}'s voice`
  );

  const guidance = document.createElement(
    "p"
  );

  guidance.textContent = (
    "The persona is accepted. Choose a voice now, "
    + "or finish without one and add a voice later."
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

  questionsRoot.appendChild(
    buildExistingVoicePicker()
  );

  questionsRoot.appendChild(
    buildDeferredVoiceChoice()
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
    "After saving a voice choice or choosing "
    + "Not now, create the companion."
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
    progressText.textContent = (
      "Choose a voice, or choose Not now and add one later."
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

loadCreatorState();
