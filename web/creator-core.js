// Creator page core: DOM refs, question forms, navigation, creatorPost, motion.
// Split from creator.js on 2026-11-07 (pure motion; loaded as ordered
// classic scripts by creator.html; shared global scope by design).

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

const enterChatButton = document.querySelector(
  "#creator-enter-chat-button"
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

const CREATOR_WALKTHROUGH_STORAGE_KEY = (
  "companion.creator.walkthrough.seen"
);


function initializeCreatorWalkthrough() {
  const dialog = document.querySelector(
    "#creator-walkthrough"
  );

  if (!dialog) {
    return;
  }

  let seen = null;

  try {
    seen = localStorage.getItem(
      CREATOR_WALKTHROUGH_STORAGE_KEY
    );
  } catch (_error) {
    seen = null;
  }

  if (seen === "seen") {
    return;
  }

  if (typeof dialog.showModal === "function") {
    dialog.showModal();
  } else {
    dialog.setAttribute("open", "");
  }

  const dismiss = () => {
    if (typeof dialog.close === "function") {
      dialog.close();
    } else {
      dialog.removeAttribute("open");
    }

    try {
      localStorage.setItem(
        CREATOR_WALKTHROUGH_STORAGE_KEY,
        "seen"
      );
    } catch (_error) {
      // Walkthrough acknowledgement persistence is optional.
    }
  };

  dialog
    .querySelectorAll("[data-walkthrough-dismiss]")
    .forEach((button) => {
      button.addEventListener("click", dismiss);
    });
}


function showCreatorError(message) {
  creatorError.textContent = message;
  creatorError.hidden = false;
}


function clearCreatorError() {
  creatorError.textContent = "";
  creatorError.hidden = true;
}


function multiChoiceBoundsLabel(question) {
  const minimum = question.min_selections;
  const maximum = question.max_selections;

  if (
    typeof minimum === "number"
    && typeof maximum === "number"
  ) {
    return minimum === maximum
      ? `Choose exactly ${maximum}`
      : `Choose ${minimum}\u2013${maximum}`;
  }

  if (typeof maximum === "number") {
    return `Choose up to ${maximum}`;
  }

  if (typeof minimum === "number") {
    return `Choose at least ${minimum}`;
  }

  return "Choose one or more";
}


function questionKindLabel(kind, question) {
  if (kind === "multi_choice") {
    return multiChoiceBoundsLabel(question || {});
  }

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

  if (question.options.length >= 10) {
    fieldset.classList.add(
      "creator-choice-grid-two-col"
    );
  }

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

  if (multiple) {
    appendMultiChoiceCounter(form, fieldset, question);
  }
}


function appendMultiChoiceCounter(form, fieldset, question) {
  const minimum = question.min_selections;
  const maximum = question.max_selections;

  if (
    typeof minimum !== "number"
    && typeof maximum !== "number"
  ) {
    return;
  }

  const counter = document.createElement(
    "p"
  );

  counter.className = "creator-choice-count";

  const inputs = Array.from(
    fieldset.querySelectorAll(
      '[name="creator-answer"]'
    )
  );

  function updateBounds() {
    const selected = inputs.filter(
      (input) => input.checked
    ).length;

    const atMaximum = (
      typeof maximum === "number"
      && selected >= maximum
    );

    let text = (
      typeof maximum === "number"
        ? `${selected} of ${maximum} selected`
        : `${selected} selected`
    );

    if (
      typeof minimum === "number"
      && selected < minimum
    ) {
      text += ` \u00b7 select ${minimum - selected} more`;
    } else if (atMaximum) {
      text += " \u00b7 deselect one to change";
    }

    counter.textContent = text;

    for (const input of inputs) {
      input.disabled = atMaximum && !input.checked;
    }
  }

  fieldset.addEventListener(
    "change",
    updateBounds
  );

  form.appendChild(counter);

  updateBounds();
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

  const hint = document.createElement(
    "p"
  );

  hint.className = "creator-scale-hint";

  hint.textContent = (
    "Tap or move the slider to choose."
  );

  hint.hidden = hasSavedAnswer;

  function markScaleSelected() {
    input.dataset.selected = "true";

    hint.hidden = true;

    updateScaleDots(
      input,
      track
    );
  }

  input.addEventListener(
    "input",
    markScaleSelected
  );

  // A click on the thumb's current position (commonly the center)
  // fires no input event, so selection also listens for click.
  input.addEventListener(
    "click",
    markScaleSelected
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

  form.append(
    fieldset,
    hint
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


function appendQuestionDetails(
  parent,
  question
) {
  const detailLines = [];

  if (question.guidance_note) {
    detailLines.push(question.guidance_note);
  }

  if (question.examples.length) {
    detailLines.push(
      `Examples: ${question.examples.join("; ")}`
    );
  }

  if (!detailLines.length) {
    return;
  }

  const details = document.createElement(
    "details"
  );

  details.className = "creator-question-details";

  const summary = document.createElement(
    "summary"
  );

  summary.textContent = "Guidance & examples";

  details.appendChild(summary);

  for (const line of detailLines) {
    appendQuestionNote(
      details,
      line,
      "creator-question-guidance"
    );
  }

  parent.appendChild(details);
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
      question.kind,
      question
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

  appendQuestionDetails(
    card,
    question
  );

  card.appendChild(
    buildQuestionForm(
      question,
      creator
    )
  );

  return card;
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
