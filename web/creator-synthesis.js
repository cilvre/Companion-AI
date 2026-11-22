// Creator page synthesis: status/alert rendering, polling, output retry.
// Split from creator.js on 2026-11-07 (pure motion; loaded as ordered
// classic scripts by creator.html; shared global scope by design).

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


function renderSynthesisCompleteStatus() {
  // Completion screen variant of renderSynthesisStatus: creation only
  // becomes possible once every persona section is ready, so the panel
  // renders the same rows in their finished state instead of vanishing
  // (an empty bordered box reads as a broken panel).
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
    "Every persona section is ready."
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
    const row = document.createElement(
      "div"
    );

    row.className = (
      "creator-synthesis-row"
    );

    row.dataset.status = (
      "ready"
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
      synthesisStatusLabels.ready
    );

    copy.append(
      label,
      state
    );

    row.appendChild(
      copy
    );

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
        isPoll: true,
      });
    },
    700
  );
}
