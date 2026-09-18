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


function showChooserError(message) {
  chooserError.textContent = message;
  chooserError.hidden = false;
}


function clearChooserError() {
  chooserError.textContent = "";
  chooserError.hidden = true;
}


function setChooserBusy(busy) {
  document
    .querySelectorAll(".chooser-button")
    .forEach((button) => {
      button.disabled = busy;
    });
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

  button.addEventListener(
    "click",
    () => selectCompanion(
      companion
    )
  );

  card.append(
    portrait,
    copy,
    button
  );

  return card;
}


async function loadCompanions() {
  clearChooserError();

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
        meetSomeoneNewCard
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


meetSomeoneNewButton.addEventListener(
  "click",
  startCreator
);


loadCompanions();
