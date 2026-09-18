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


function showCreatorError(message) {
  creatorError.textContent = message;
  creatorError.hidden = false;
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


function renderOptions(container, question) {
  if (!question.options.length) {
    return;
  }

  const list = document.createElement(
    "ul"
  );

  for (const option of question.options) {
    const item = document.createElement(
      "li"
    );

    const label = document.createElement(
      "strong"
    );

    label.textContent = option.label;
    item.appendChild(label);

    if (option.description) {
      item.appendChild(
        document.createTextNode(
          ` — ${option.description}`
        )
      );
    }

    list.appendChild(item);
  }

  container.appendChild(list);
}


function renderQuestion(question) {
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

  renderOptions(
    card,
    question
  );

  if (
    question.kind === "scale"
    && (
      question.scale_min_label
      || question.scale_max_label
    )
  ) {
    appendText(
      card,
      "p",
      [
        question.scale_min_label,
        question.scale_max_label,
      ]
        .filter(Boolean)
        .join(" ↔ ")
    );
  }

  if (question.examples.length) {
    appendText(
      card,
      "p",
      `Examples: ${
        question.examples.join("; ")
      }`
    );
  }

  return card;
}


function renderCreatorState(creator) {
  stageTitle.textContent = (
    creator.stage.title
  );

  progressText.textContent = (
    `${creator.section_progress.resolved_questions}`
    + ` of ${creator.section_progress.visible_questions}`
    + " questions resolved in this section."
  );

  questionsRoot.replaceChildren();

  for (
    const question
    of creator.questions
  ) {
    questionsRoot.appendChild(
      renderQuestion(
        question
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
}


async function loadCreatorState() {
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
      payload.creator
    );
  } catch (error) {
    showCreatorError(
      error.message
      || "Could not load creator state."
    );
  }
}


loadCreatorState();
