// Creator page state: render/load, stop-for-now, and the eager bootstrap (last).
// Split from creator.js on 2026-11-07 (pure motion; loaded as ordered
// classic scripts by creator.html; shared global scope by design).


// Signature of the creator payload from the last full render. Polls
// that return an identical payload skip the rebuild entirely instead
// of replacing the stage and flickering (UX checklist #24).
let lastRenderedCreatorSignature = null;


async function transitionCreatorState(
  creator,
  direction
) {
  const current = questionsRoot.querySelector(
    ".creator-question-card"
  );

  if (
    !current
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


function updateStopForNow(
  creator
) {
  if (enterChatButton) {
    enterChatButton.hidden = true;
  }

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
  lastRenderedCreatorSignature = JSON.stringify(
    creator
  );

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
    isPoll = false,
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

    if (
      isPoll
      && JSON.stringify(payload.creator)
        === lastRenderedCreatorSignature
    ) {
      // Nothing changed since the last full render; rebuilding the
      // stage would only flicker it. Keep polling instead.
      scheduleSynthesisPoll(
        payload.creator
      );

      return;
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


initializeCreatorWalkthrough();

initializeCreatorPage();
