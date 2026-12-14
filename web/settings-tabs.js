/* Tabbed settings navigation.

   Both settings pages (companion Settings and System Setup) stack six
   or more full-height cards, which means a lot of scrolling to reach
   one control. This script turns each top-level card into a tab: the
   bar is built from the cards themselves (their <h2> text), so the
   markup stays the source of truth and no tab list can drift out of
   sync with the page.

   Only direct `section.settings-card` children of `main.settings-page`
   become tabs. Dialogs and nested cards are ignored, which matters
   because page scripts toggle nested cards' `hidden` at runtime (for
   example the memory-review card) -- those toggles keep working
   untouched inside whichever tab owns them.
*/

(function () {
  "use strict";

  const page = document.querySelector("main.settings-page");
  if (!page) {
    return;
  }

  // A tab unit is either a top-level card or the <form> wrapping it
  // (most settings forms wrap a single card so submit handlers stay
  // scoped; hiding the card but not its form would leave empty
  // containers behind, so the whole form is the unit).
  const units = [];
  Array.prototype.forEach.call(page.children, function (child) {
    if (child.matches("section.settings-card")) {
      units.push({ container: child, card: child });
    } else if (child.matches("form")) {
      const card = child.querySelector("section.settings-card");
      if (card) {
        units.push({ container: child, card: card });
      }
    }
  });

  const cards = units.map(function (unit) {
    return unit.container;
  });

  // A page with nothing to group stays exactly as it was.
  if (units.length < 2) {
    return;
  }

  // Storage key is per page so the two settings pages remember
  // independent selections.
  const storageKey =
    "companion-settings-tab:" + (location.pathname || "/");

  function cardTitle(card, index) {
    const heading = card.querySelector("h2");
    if (heading && heading.textContent.trim()) {
      return heading.textContent.trim();
    }
    return "Section " + (index + 1);
  }

  function slugify(text) {
    return (
      text
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-+|-+$/g, "") || "tab"
    );
  }

  const nav = document.createElement("nav");
  nav.className = "settings-tabs";
  nav.setAttribute("role", "tablist");
  nav.setAttribute("aria-label", "Settings sections");

  const tabs = units.map(function (unit, index) {
    const card = unit.card;
    const title = cardTitle(card, index);
    const id =
      (card.id ? card.id : slugify(title)) + "-tab";

    card.classList.add("settings-tab-panel");
    card.setAttribute("role", "tabpanel");
    card.setAttribute("aria-labelledby", id);
    unit.container.hidden = true;

    const button = document.createElement("button");
    button.type = "button";
    button.className = "settings-tab";
    button.id = id;
    button.setAttribute("role", "tab");
    button.setAttribute("aria-controls", card.id || "");
    button.setAttribute("aria-selected", "false");
    button.tabIndex = -1;
    button.textContent = title;

    button.addEventListener("click", function () {
      select(index);
    });

    nav.appendChild(button);
    return button;
  });

  page.insertBefore(nav, cards[0]);

  let current = -1;

  function select(index, remember) {
    if (index < 0 || index >= cards.length) {
      index = 0;
    }

    cards.forEach(function (container, position) {
      container.hidden = position !== index;
    });

    tabs.forEach(function (tab, position) {
      const active = position === index;
      tab.classList.toggle("settings-tab-active", active);
      tab.setAttribute("aria-selected", active ? "true" : "false");
      tab.tabIndex = active ? 0 : -1;
    });

    current = index;

    if (remember !== false) {
      try {
        localStorage.setItem(storageKey, String(index));
      } catch (error) {
        // Private-mode storage failures are harmless here.
      }
    }

    // A freshly shown tab starts at the top, matching the mental model
    // of opening a new page.
    if (window.scrollY > 0) {
      window.scrollTo(0, 0);
    }
  }

  // Arrow keys move between tabs, matching the ARIA tab pattern.
  nav.addEventListener("keydown", function (event) {
    let next = null;

    if (event.key === "ArrowRight") {
      next = (current + 1) % tabs.length;
    } else if (event.key === "ArrowLeft") {
      next = (current - 1 + tabs.length) % tabs.length;
    } else if (event.key === "Home") {
      next = 0;
    } else if (event.key === "End") {
      next = tabs.length - 1;
    }

    if (next !== null) {
      event.preventDefault();
      select(next);
      tabs[next].focus();
    }
  });

  let start = 0;
  try {
    const stored = parseInt(localStorage.getItem(storageKey), 10);
    if (!isNaN(stored) && stored >= 0 && stored < cards.length) {
      start = stored;
    }
  } catch (error) {
    // Fall back to the first tab.
  }

  select(start, false);
})();
