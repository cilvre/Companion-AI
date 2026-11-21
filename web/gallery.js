"use strict";

// Punch #36: the camera roll surface. The backend gallery API has
// always existed (list / image bytes / delete); this page is the
// missing user-facing controls. Deletion is user-only by policy —
// chat-history cleanup never touches gallery images.

const galleryGrid = document.querySelector(
  "#gallery-grid"
);

const galleryEmpty = document.querySelector(
  "#gallery-empty"
);

const galleryCount = document.querySelector(
  "#gallery-count"
);

const galleryError = document.querySelector(
  "#gallery-error"
);

const refreshButton = document.querySelector(
  "#gallery-refresh"
);

const lightbox = document.querySelector(
  "#lightbox"
);

const lightboxImage = document.querySelector(
  "#lightbox-image"
);

const lightboxCaption = document.querySelector(
  "#lightbox-caption"
);

const lightboxClose = document.querySelector(
  "#lightbox-close"
);


function openLightbox(image) {
  lightboxImage.src = image.url;
  lightboxImage.alt = image.prompt || "Companion photo";
  lightboxCaption.textContent = (
    formatPhotoDate(image.created_at)
    + (image.prompt ? " — " + image.prompt : "")
  );
  lightbox.hidden = false;
  document.body.classList.add("lightbox-open");
  lightboxClose.focus();
}


function closeLightbox() {
  lightbox.hidden = true;
  lightboxImage.removeAttribute("src");
  document.body.classList.remove("lightbox-open");
}


lightboxClose.addEventListener(
  "click",
  closeLightbox
);

// Click anywhere on the backdrop to dismiss; clicks on the photo
// itself pass through to nothing (the figure is inert).
lightbox.addEventListener(
  "click",
  (event) => {
    if (event.target === lightbox) {
      closeLightbox();
    }
  }
);

document.addEventListener(
  "keydown",
  (event) => {
    if (event.key === "Escape" && !lightbox.hidden) {
      closeLightbox();
    }
  }
);


function showGalleryError(message) {
  galleryError.textContent = message;
  galleryError.hidden = false;
}


function clearGalleryError() {
  galleryError.textContent = "";
  galleryError.hidden = true;
}


function formatPhotoDate(isoString) {
  const date = new Date(isoString);

  if (Number.isNaN(date.getTime())) {
    return "";
  }

  return date.toLocaleString(
    undefined,
    {
      dateStyle: "medium",
      timeStyle: "short",
    }
  );
}


function buildPhotoCard(image) {
  const card = document.createElement("figure");
  card.className = "gallery-card";

  const img = document.createElement("img");
  img.className = "gallery-image";
  img.src = image.url;
  img.alt = image.prompt || "Companion photo";
  img.loading = "lazy";
  img.title = "Click to preview";

  // Click-to-enlarge: the thumbnail opens a full-size preview so a
  // grid of squares is not the only way to actually see a photo.
  img.tabIndex = 0;
  img.setAttribute("role", "button");

  img.addEventListener(
    "click",
    () => openLightbox(image)
  );

  img.addEventListener(
    "keydown",
    (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openLightbox(image);
      }
    }
  );

  card.appendChild(img);

  const caption = document.createElement("figcaption");
  caption.className = "gallery-caption";

  const when = document.createElement("div");
  when.className = "gallery-when";
  when.textContent = formatPhotoDate(image.created_at);
  caption.appendChild(when);

  if (image.prompt) {
    const prompt = document.createElement("div");
    prompt.className = "gallery-prompt";
    prompt.textContent = image.prompt;
    caption.appendChild(prompt);
  }

  card.appendChild(caption);

  const actions = document.createElement("div");
  actions.className = "gallery-actions";

  const download = document.createElement("a");
  download.className = "secondary-button";
  download.href = image.url;
  download.download = image.filename || "photo";
  download.textContent = "Download";
  actions.appendChild(download);

  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "secondary-button gallery-delete";
  remove.textContent = "Delete";

  remove.addEventListener(
    "click",
    async () => {
      if (
        !window.confirm(
          "Delete this photo permanently?"
        )
      ) {
        return;
      }

      remove.disabled = true;

      try {
        const response = await fetch(
          "/api/gallery/delete",
          {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
            },
            body: JSON.stringify({
              artifact_id: image.artifact_id,
            }),
          }
        );

        const body = await response.json();

        if (!response.ok) {
          throw new Error(
            body.error
            || "The photo could not be deleted."
          );
        }

        card.remove();
        updateCount(-1);
      } catch (error) {
        remove.disabled = false;
        showGalleryError(error.message);
      }
    }
  );

  actions.appendChild(remove);
  card.appendChild(actions);

  return card;
}


let photoTotal = 0;


function updateCount(delta) {
  photoTotal = Math.max(0, photoTotal + delta);

  galleryCount.textContent = (
    photoTotal === 1
      ? "1 photo"
      : `${photoTotal} photos`
  );

  galleryEmpty.hidden = photoTotal !== 0;
}


async function loadGallery() {
  clearGalleryError();
  refreshButton.disabled = true;

  try {
    const response = await fetch("/api/gallery");
    const body = await response.json();

    if (!response.ok) {
      throw new Error(
        body.error
        || "The photo gallery could not be loaded."
      );
    }

    const images = Array.isArray(body.images)
      ? body.images
      : [];

    galleryGrid.replaceChildren();

    for (const image of images) {
      galleryGrid.appendChild(
        buildPhotoCard(image)
      );
    }

    photoTotal = images.length;
    galleryCount.textContent = (
      photoTotal === 1
        ? "1 photo"
        : `${photoTotal} photos`
    );
    galleryEmpty.hidden = photoTotal !== 0;
  } catch (error) {
    showGalleryError(error.message);
  } finally {
    refreshButton.disabled = false;
  }
}


refreshButton.addEventListener(
  "click",
  loadGallery
);


loadGallery();
