"use strict";

// The app owns transcript scroll positioning (initial load pins to
// the newest message), so the browser must not restore a stale offset
// on reload or history navigation.
if ("scrollRestoration" in window.history) {
  window.history.scrollRestoration = "manual";
}

let lastEntryId = 0;
let companionName = "Companion";
let submitting = false;

// Scrollback state. The server restores only a bounded recent window
// at startup; older durable history is fetched when the user scrolls
// toward the top of the transcript.
let oldestMessageId = null;
let olderAvailable = false;
let loadingOlder = false;
let historyViewing = false;
let windowHasNewer = false;
let newestWindowMessageId = null;
let isFirstRender = true;

// Barge-in (milestone 7, increment 1): every companion speech element
// registers here so a new user turn can stop local playback. The server
// separately discards stale synthesis via its speech generation token.
const activeSpeechAudios = new Set();

function trackSpeechAudio(audio) {
  activeSpeechAudios.add(audio);
  audio.addEventListener("ended", () => activeSpeechAudios.delete(audio));
  return audio;
}

function stopOtherSpeechExcept(keep, keepSpeechQueue = false) {
  // Punch #34: one active playback at a time. Starting any playback
  // (streamed chunk or history replay) pauses every other tracked
  // element so takes never overlap or steal each other's controls.
  for (const audio of activeSpeechAudios) {
    if (audio === keep) {
      continue;
    }
    try {
      audio.pause();
    } catch (error) {
      // Detached element: nothing to do.
    }
  }

  // keepSpeechQueue: streamed chunks belong to one reply's queue, so
  // the chunk player must not clear it. Without the flag every chunk
  // arrival discarded all queued chunks and paused the chunk already
  // playing, truncating each chunk of a streamed reply (live repro
  // 2026-12-28: one reply synthesized 31 chunks, each cut off by the
  // next).
  if (!keepSpeechQueue && keep !== speechActiveChunk) {
    speechChunkQueue.length = 0;

    if (speechActiveChunk) {
      try {
        speechActiveChunk.pause();
      } catch (error) {
        // Already stopped.
      }
      speechActiveChunk = null;
    }
  }
}

function stopCompanionSpeech() {
  resetSpeechPrebuffer();
  // Drop chunks that were streamed but not yet handed to an Audio
  // element, and freeze the current generation so in-flight SSE
  // chunks from this turn are discarded on arrival too.
  speechChunkQueue.length = 0;
  speechStaleGeneration = Math.max(
    speechStaleGeneration,
    speechLatestGeneration
  );
  for (const audio of activeSpeechAudios) {
    try {
      audio.pause();
      audio.currentTime = 0;
    } catch (error) {
      // A detached element that already stopped: nothing to do.
    }
  }
  activeSpeechAudios.clear();
  // A paused element never fires "ended", so the player loop must be
  // released here: leaving speechActiveChunk pointing at a paused
  // element made every later playNextSpeechChunk() return early and
  // silently queue chunks forever (live-test C4 repro: after a
  // barge-in, the next reply's audio attached but never played and
  // the call stayed stuck on "Thinking...").
  speechActiveChunk = null;
}

// Browser-played streaming speech (milestone 7 refactor): the server
// delivers each synthesized chunk as a base64 WAV over SSE instead of
// playing it on the host, so stop/cancel and barge-in act on the same
// client-side Audio handles as play-from-history.
// Gapless streamed playback (2026-12-30): chained Audio elements
// each re-initialize the browser output pipeline, and Firefox
// introduces a sample-level discontinuity at every element switch
// even when the JS handoff is ~3ms (probe finding: uniform 3ms
// gaps, yet audible cuts live and clean in the saved WAV). One
// shared AudioContext with back-to-back scheduled
// AudioBufferSourceNodes is sample-accurate by construction.
// History playback stays on Audio elements (single file, no seams).
let speechPlaybackContext = null;
let speechPlaybackGain = null;
let speechNextStartTime = 0;
let speechStreamStarted = false;

function ensureSpeechPlaybackGraph() {
  if (!speechPlaybackContext) {
    const AudioCtor = window.AudioContext || window.webkitAudioContext;
    try {
      // TTS WAVs are 24kHz. A 24kHz context makes decodeAudioData a
      // 1:1 copy: with a 48kHz context each chunk is resampled
      // independently and the resampler has no neighboring samples
      // at chunk edges - a small amplitude discontinuity exactly at
      // every splice point (the residual mid-word hitch).
      speechPlaybackContext = new AudioCtor({ sampleRate: 24000 });
    } catch (error) {
      // Browser refuses an explicit rate: fall back to default.
      speechPlaybackContext = new AudioCtor();
    }
    speechPlaybackGain = speechPlaybackContext.createGain();
    speechPlaybackGain.connect(speechPlaybackContext.destination);
  }
  if (speechPlaybackContext.state === "suspended") {
    speechPlaybackContext.resume();
  }
  return speechPlaybackContext;
}

function speechPlaybackVolume() {
  const sliderValue = Number(volumeSlider.value);
  if (Number.isFinite(sliderValue)) {
    return Math.min(Math.max(sliderValue / 100, 0), 1);
  }
  return 1;
}

// Minimal Audio-element stand-in so every existing integration keeps
// working: voice-mode's hook listens for "playing"/"ended",
// stop/other-speech paths call pause() and set currentTime, and the
// probe attaches listeners the same way.
class StreamedSpeechHandle {
  constructor(chunk) {
    this.chunk = chunk;
    this.listeners = {};
    this.cancelled = false;
    this.source = null;
    this._playingTimer = null;
  }

  addEventListener(name, fn) {
    (this.listeners[name] = this.listeners[name] || []).push(fn);
  }

  removeEventListener(name, fn) {
    const list = this.listeners[name] || [];
    const index = list.indexOf(fn);
    if (index !== -1) {
      list.splice(index, 1);
    }
  }

  dispatch(name) {
    for (const fn of (this.listeners[name] || []).slice()) {
      try {
        fn();
      } catch (error) {
        // A listener failure must not stall the playback chain.
      }
    }
  }

  play() {
    return Promise.resolve();
  }

  pause() {
    this.cancelled = true;
    if (this._playingTimer) {
      clearTimeout(this._playingTimer);
      this._playingTimer = null;
    }
    if (this.source) {
      try {
        this.source.onended = null;
        this.source.stop();
      } catch (error) {
        // Already stopped.
      }
    }
  }

  set currentTime(value) {}
  get currentTime() {
    return 0;
  }
}

function decodeSpeechChunk(audioB64) {
  const ctx = ensureSpeechPlaybackGraph();
  const binary = atob(audioB64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  return ctx.decodeAudioData(bytes.buffer);
}

// Schedule one decoded chunk on the shared timeline. Decoding
// happened on arrival, so this is pure scheduling: the boundary
// between two chunks costs createBufferSource + start, not a
// real-time decode (the 9-13ms gapBefore the chained decode paid).
function scheduleDecodedChunk(chunk) {
  const ctx = ensureSpeechPlaybackGraph();
  const handle = chunk.handle;
  chunk.scheduled = true;
  if (!speechStreamStarted) {
    // First chunk of this generation takes over from history
    // playback; later chunks coexist on the graph by design.
    speechStreamStarted = true;
    stopOtherSpeechExcept(handle, true);
  }
  trackSpeechAudio(handle);
  speechActiveChunk = handle;
  handle.addEventListener("playing", function () {
    ttsProbe.mark("play", chunk.seq);
  });
  handle.addEventListener("ended", function () {
    ttsProbe.mark("end", chunk.seq);
  });
  speechPlaybackGain.gain.value = speechPlaybackVolume();
  const source = ctx.createBufferSource();
  source.buffer = chunk.decodedBuffer;
  source.connect(speechPlaybackGain);
  const now = ctx.currentTime;
  const startAt = Math.max(now + 0.005, speechNextStartTime);
  speechNextStartTime = startAt + chunk.decodedBuffer.duration;
  source.onended = function () {
    if (!handle.cancelled) {
      handle.dispatch("ended");
    }
  };
  source.start(startAt);
  handle.source = source;
  const delayMs = Math.max(0, (startAt - now) * 1000);
  handle._playingTimer = setTimeout(function () {
    handle._playingTimer = null;
    if (!handle.cancelled) {
      handle.dispatch("playing");
    }
  }, delayMs);
}

let speechChunkQueue = [];
let speechActiveChunk = null;
let speechLatestGeneration = 0;
let speechStaleGeneration = 0;

// Pre-buffer policy for slow/contended synthesis (Mac MPS finding
// 2026-12-30): on underpowered devices the stream runs below
// real-time while the GPU is busy (memory poll, chat tail), so
// playback that starts on the first chunk drains faster than it
// refills and never catches up. Holding first playback until
// speechPrebufferSeconds of audio is queued gives the buffer a
// cushion that outlasts the contention window. 0 disables the gate
// (current behavior). speechStreamEnded opens the gate early so
// replies shorter than the threshold still play; a chunk whose WAV
// header cannot be parsed fails open rather than deadlocking.
let speechPrebufferSeconds = 0;
let speechQueuedSeconds = 0;
let speechStreamEnded = false;

function resetSpeechPrebuffer() {
  speechQueuedSeconds = 0;
  speechStreamEnded = false;
  speechNextStartTime = 0;
  speechStreamStarted = false;
}

// TEMPORARY arrival-rate probe (2026-12-30, Mac contention diagnosis):
// timestamps SSE chunk arrivals against actual playback so we can tell
// a slow-generation deficit (chunks arrive slower than the audio they
// carry) from a playback-handoff seam (chunks arrive fast, the chained
// Audio-element handoff itself gaps). Read with __ttsProbe.dump() in
// the browser console; resets on every new generation. Remove once the
// Mac gap cause is settled.
const ttsProbe = {
  events: [],
  mark: function (kind, seq, extra) {
    this.events.push(
      Object.assign({ kind: kind, seq: seq, t: Date.now() }, extra || {})
    );
  },
  dump: function () {
    const rows = this.events;
    const arrivals = rows.filter(function (r) { return r.kind === "arrive"; });
    const plays = rows.filter(function (r) { return r.kind === "play"; });
    const ends = rows.filter(function (r) { return r.kind === "end"; });
    if (arrivals.length === 0) {
      console.log("ttsProbe: no chunks recorded this turn");
      return "";
    }
    let audioS = 0;
    for (const a of arrivals) { audioS += a.dur || 0; }
    const firstArr = arrivals[0].t;
    const lastArr = arrivals[arrivals.length - 1].t;
    const wallS = (lastArr - firstArr) / 1000;
    const rate = wallS > 0 ? (audioS / wallS).toFixed(2) : "inf";
    const lines = [];
    lines.push("chunks=" + arrivals.length +
      " audio=" + audioS.toFixed(2) + "s" +
      " arrival-window=" + wallS.toFixed(2) + "s" +
      " rate=" + rate + "x");
    for (let i = 0; i < plays.length; i++) {
      const arr = arrivals.find(function (a) { return a.seq === plays[i].seq; });
      let gap = "-";
      if (i > 0) {
        const prevEnd = ends.find(function (e) { return e.seq === plays[i - 1].seq; });
        if (prevEnd) { gap = ((plays[i].t - prevEnd.t) / 1000).toFixed(3) + "s"; }
      }
      lines.push("seq " + plays[i].seq +
        " dur=" + (arr && arr.dur ? arr.dur.toFixed(2) : "?") + "s" +
        " gapBefore=" + gap);
    }
    const text = lines.join("\n");
    console.log(text);
    return text;
  },
};
window.__ttsProbe = ttsProbe;

function wavDurationSeconds(audioB64) {
  // Duration from the RIFF headers without decoding: find the fmt
  // byte rate and the data chunk size. Returns 0 when unparseable;
  // callers treat 0 as fail-open.
  try {
    const bin = atob(audioB64);
    if (bin.length < 44 || bin.substr(0, 4) !== "RIFF" ||
        bin.substr(8, 4) !== "WAVE") {
      return 0;
    }
    let byteRate = 0;
    let off = 12;
    while (off + 8 <= bin.length) {
      const id = bin.substr(off, 4);
      const size = bin.charCodeAt(off + 4) |
        (bin.charCodeAt(off + 5) << 8) |
        (bin.charCodeAt(off + 6) << 16) |
        (bin.charCodeAt(off + 7) << 24);
      if (id === "fmt " && off + 20 <= bin.length) {
        byteRate = bin.charCodeAt(off + 16) |
          (bin.charCodeAt(off + 17) << 8) |
          (bin.charCodeAt(off + 18) << 16) |
          (bin.charCodeAt(off + 19) << 24);
      } else if (id === "data" && byteRate > 0 && size > 0) {
        return size / byteRate;
      }
      if (size <= 0) {
        return 0;
      }
      off += 8 + size + (size % 2);
    }
    return 0;
  } catch (error) {
    return 0;
  }
}

function speechChunksPending() {
  return speechChunkQueue.length > 0;
}

function markSpeechStale(generation) {
  // Freeze delivery up to `generation` so chunks still in flight over
  // SSE from a cancelled turn are discarded on arrival.
  if (generation > speechStaleGeneration) {
    speechStaleGeneration = generation;
  }
  speechChunkQueue.length = 0;
  resetSpeechPrebuffer();
}

function handleSpeechChunkEvent(payload) {
  let chunk;
  try {
    chunk = JSON.parse(payload);
  } catch (error) {
    return;
  }
  if (!chunk || typeof chunk.audio_b64 !== "string") {
    return;
  }
  const generation = Number(chunk.generation) || 0;
  if (generation <= speechStaleGeneration) {
    // Superseded turn (barge-in or new message): drop the chunk.
    return;
  }
  if (generation > speechLatestGeneration) {
    resetSpeechPrebuffer();
    ttsProbe.events.length = 0;
  }
  speechLatestGeneration = generation;
  chunk.durationSeconds = wavDurationSeconds(chunk.audio_b64);
  if (chunk.durationSeconds > 0) {
    speechQueuedSeconds += chunk.durationSeconds;
  } else {
    // Unparseable header: fail open so the gate can never deadlock
    // playback on a chunk we cannot measure.
    speechQueuedSeconds = Infinity;
  }
  ttsProbe.mark("arrive", chunk.seq, { dur: chunk.durationSeconds });
  chunk.handle = new StreamedSpeechHandle(chunk);
  chunk.scheduled = false;
  decodeSpeechChunk(chunk.audio_b64).then(function (buffer) {
    chunk.decodedBuffer = buffer;
    playNextSpeechChunk();
  }).catch(function () {
    chunk.decodeFailed = true;
    playNextSpeechChunk();
  });
  speechChunkQueue.push(chunk);
  playNextSpeechChunk();
}

function playNextSpeechChunk() {
  // Pre-buffer gate: hold the first schedule until the cushion is
  // built (or the stream ends). Once started, everything schedules
  // ahead on the timeline and the gate stays open for the turn.
  if (!speechStreamStarted && speechPrebufferSeconds > 0 &&
      !speechStreamEnded && speechQueuedSeconds < speechPrebufferSeconds) {
    return;
  }
  for (const chunk of speechChunkQueue) {
    if (chunk.scheduled) {
      continue;
    }
    if (chunk.decodeFailed) {
      // Corrupt WAV or dead context: skip, keep ordering intact.
      chunk.scheduled = true;
      continue;
    }
    if (!chunk.decodedBuffer) {
      // Not decoded yet: schedule strictly in order when it lands.
      return;
    }
    scheduleDecodedChunk(chunk);
  }
}

// Server-sent events (milestone 7, increment 2): the stream pushes
// signals (turn_complete, media_attached, speech_discarded) whenever
// server state changes; each signal triggers a transcript re-read.
// Events carry no data — the transcript endpoint stays the source of
// truth — so a dropped event or a dead stream only costs latency: the
// slow watchdog interval keeps the UI fresh while reconnecting.
let eventStreamConnected = false;
let eventStreamAbort = null;
let eventStreamStopped = false;

function handleServerEvent(name, data) {
  if (name === "speech_chunk") {
    handleSpeechChunkEvent(data);
    return;
  }
  if (name === "speech_end") {
    // No more chunks for this generation: open the pre-buffer gate
    // so a short reply plays instead of waiting for a threshold it
    // can never reach.
    try {
      const info = JSON.parse(data);
      const generation = Number(info.generation) || 0;
      if (generation > speechStaleGeneration) {
        speechStreamEnded = true;
      }
    } catch (error) {
      speechStreamEnded = true;
    }
    ttsProbe.mark("streamend", 0);
    playNextSpeechChunk();
    return;
  }
  syncTranscript();
}

async function startEventStream() {
  while (!eventStreamStopped) {
    try {
      eventStreamAbort = new AbortController();
      const response = await fetch("/api/events", {
        headers: { Accept: "text/event-stream" },
        signal: eventStreamAbort.signal,
      });
      if (!response.ok || !response.body) {
        throw new Error("event stream unavailable");
      }

      eventStreamConnected = true;
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const chunk = await reader.read();
        if (chunk.done) {
          break;
        }
        buffer += decoder.decode(chunk.value, { stream: true });

        let boundary = buffer.indexOf("\n\n");
        while (boundary !== -1) {
          const frame = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          boundary = buffer.indexOf("\n\n");

          // Comment frames (": keep-alive") carry no event.
          if (frame.startsWith(":")) {
            continue;
          }
          let eventName = "";
          let eventData = "";
          for (const line of frame.split("\n")) {
            if (line.startsWith("event:")) {
              eventName = line.slice(6).trim();
            } else if (line.startsWith("data:")) {
              eventData = line.slice(5).trim();
            }
          }
          if (!eventName || eventName === "hello") {
            continue;
          }
          handleServerEvent(eventName, eventData);
        }
      }
    } catch (error) {
      // Stream dropped: fall back to the watchdog interval while
      // reconnecting below.
    }
    eventStreamConnected = false;
    await new Promise((resolve) => setTimeout(resolve, 3000));
  }
}

let microphoneStream = null;
let microphoneContext = null;
let microphoneSource = null;
let microphoneProcessor = null;
let microphoneChunks = [];
let microphoneRecording = false;
let microphoneSampleRate = 0;

let microphoneMode = "manual";
let microphoneDeviceId = null;
let microphonePushHeld = false;

const transcript = document.querySelector(
  "#transcript"
);

const emptyState = document.querySelector(
  "#empty-state"
);

const thinkingRow = document.querySelector(
  "#thinking-row"
);

const photoRow = document.querySelector(
  "#photo-row"
);

const photoStatus = document.querySelector(
  "#photo-status"
);

const thinkingName = document.querySelector(
  "#thinking-name"
);

const messageForm = document.querySelector(
  "#message-form"
);

function insertComposerDraft(text) {
  // Punch #30: push-to-talk transcripts land here as an editable
  // draft instead of sending instantly, so imperfect transcription
  // (accuracy, punctuation) can be corrected before it reaches the
  // companion. Existing draft text is kept; the cursor lands at the
  // end of the inserted text.
  const existing = messageInput.value;
  const draft = (
    existing.trim()
      ? existing.replace(/\s+$/, "") + " " + text
      : text
  );

  messageInput.value = draft;
  messageInput.focus();
  messageInput.setSelectionRange(
    messageInput.value.length,
    messageInput.value.length
  );
}


const messageInput = document.querySelector(
  "#message-input"
);

const sendButton = document.querySelector(
  "#send-button"
);

const imageButton = document.querySelector(
  "#image-button"
);

const imageInput = document.querySelector(
  "#image-input"
);

const imageAttachment = document.querySelector(
  "#image-attachment"
);

const composerNote = document.querySelector(
  "#composer-note"
);

// M14 F2: one pending image upload for the composer, as
// { data_b64, mime, name } exactly as POST /api/message expects.
let pendingImage = null;

const MAX_UPLOAD_BYTES = 8 * 1024 * 1024;

const microphoneButton = document.querySelector(
  "#microphone-button"
);

const microphoneLabel = document.querySelector(
  "#microphone-label"
);

const voiceToggle = document.querySelector(
  "#voice-toggle"
);

const volumeSlider = document.querySelector(
  "#volume-slider"
);

const volumeValue = document.querySelector(
  "#volume-value"
);

const onlineDot = document.querySelector(
  "#online-dot"
);

const uiError = document.querySelector(
  "#ui-error"
);


function showError(message) {
  uiError.textContent = message;
  uiError.hidden = false;
}


function clearError() {
  uiError.hidden = true;
  uiError.textContent = "";
}


function showComposerNote(message) {
  composerNote.textContent = message;
  composerNote.hidden = false;
}


function clearComposerNote() {
  composerNote.hidden = true;
  composerNote.textContent = "";
}


function clearPendingImage() {
  pendingImage = null;
  imageInput.value = "";
  imageAttachment.hidden = true;
  imageAttachment.replaceChildren();
}


function renderPendingImage(previewUrl) {
  imageAttachment.replaceChildren();
  imageAttachment.hidden = false;

  const thumb = document.createElement("img");
  thumb.className = "image-attachment-thumb";
  thumb.src = previewUrl;
  thumb.alt = "Attached image preview";

  const label = document.createElement("span");
  label.className = "image-attachment-name";
  label.textContent = pendingImage.name || "image";

  const remove = document.createElement("button");
  remove.className = "image-attachment-remove";
  remove.type = "button";
  remove.title = "Remove attached image";
  remove.setAttribute("aria-label", "Remove attached image");
  remove.textContent = "\u00d7";
  remove.addEventListener("click", clearPendingImage);

  imageAttachment.append(thumb, label, remove);
}


function isTranscriptNearBottom() {
  // The poll re-renders every second; auto-scroll must only follow
  // when the user is already at the bottom, otherwise reading back
  // through history becomes impossible.
  const threshold = 80;

  return (
    transcript.scrollHeight - transcript.scrollTop
      - transcript.clientHeight <= threshold
  );
}


function scrollTranscript({ force = false } = {}) {
  if (!force && !isTranscriptNearBottom()) {
    return;
  }

  if (force) {
    // Jump instantly. The container's CSS smooth behavior would
    // animate long jumps (initial load of a restored conversation)
    // and fire intermediate scroll events near the top, which the
    // scroll listener mistakes for the user reading history and
    // answers by loading older messages mid-animation, stranding
    // the view above the newest content.
    transcript.style.scrollBehavior = "auto";
    transcript.scrollTop = transcript.scrollHeight;
    transcript.style.scrollBehavior = "";
    return;
  }

  transcript.scrollTop = transcript.scrollHeight;
}


// Initial-load settle. After the first transcript render, late
// layout growth (lazy images, scroll anchoring, entries arriving on
// later polls) can strand the view above the newest message, and any
// drift near the top can even trigger the load-older anchor. For a
// short window after first paint we re-pin to the bottom and hold off
// the older-history trigger. A real user scroll cancels the settle
// immediately so reading history is never fought.
let initialSettleActive = false;

// Punch #27: after a send, the sync that lands the reply must follow
// to the bottom even if the shrink-then-append dance misjudges the
// near-bottom threshold. Set at send time; a real scroll-up during
// generation clears it so reading history is never interrupted.
let followNextSync = false;

function cancelInitialSettle() {
  initialSettleActive = false;
  followNextSync = false;
}

function beginInitialScrollSettle() {
  initialSettleActive = true;
  const pin = () => {
    if (!initialSettleActive) {
      return;
    }
    scrollTranscript({ force: true });
  };
  window.requestAnimationFrame(pin);
  window.setTimeout(pin, 250);
  window.setTimeout(pin, 700);
  window.setTimeout(cancelInitialSettle, 1000);
}

["wheel", "touchmove", "keydown"].forEach(function (kind) {
  transcript.addEventListener(kind, cancelInitialSettle, {
    passive: true,
  });
});

// Milestone-13 punch: /api/state carries the speech-pending count
// (synthesis runs on a background thread and can lag the reply text
// badly on cold models). The transcript button logic reads this to
// show "on its way" instead of an instant "retry speech".
let speechPendingCount = 0;

let photoFailureShown = false;
let photoFailureTimer = null;

function updatePhotoPresentation(photos) {
  // Punch #35: photo renders outlive the turn, so the state poll
  // carries their progress. The placeholder sits at the transcript
  // bottom while renders are in flight; when they finish with none
  // attached, it says so truthfully for a moment instead of vanishing
  // silently. photoFailureShown makes the failure copy display once
  // per batch — the server counter stays raised until the next batch.
  const pending = (photos && photos.pending) || 0;
  const failed = (photos && photos.failed) || 0;

  if (pending > 0) {
    if (photoFailureTimer) {
      window.clearTimeout(photoFailureTimer);
      photoFailureTimer = null;
    }

    photoFailureShown = false;
    photoRow.classList.remove("photo-failed");
    photoStatus.textContent = (
      pending > 1
        ? `Receiving ${pending} images…`
        : "Receiving image…"
    );

    if (photoRow.hidden) {
      photoRow.hidden = false;
      emptyState.hidden = true;
      scrollTranscript({ force: true });
    }

    return;
  }

  if (failed > 0 && !photoFailureShown) {
    photoFailureShown = true;
    photoRow.classList.add("photo-failed");
    photoStatus.textContent = "The photo didn't come out.";

    if (photoRow.hidden) {
      photoRow.hidden = false;
      scrollTranscript({ force: true });
    }

    photoFailureTimer = window.setTimeout(() => {
      photoRow.hidden = true;
      photoRow.classList.remove("photo-failed");
      photoFailureTimer = null;
    }, 6000);

    return;
  }

  if (photoFailureTimer) {
    window.clearTimeout(photoFailureTimer);
    photoFailureTimer = null;
  }

  photoRow.hidden = true;
  photoRow.classList.remove("photo-failed");
}


function setThinking(enabled) {
  thinkingName.textContent = companionName;
  thinkingRow.hidden = !enabled;

  if (enabled) {
    emptyState.hidden = true;
    // Punch #27: the thinking row appears below the fold after the
    // send's forced scroll, and its height can exceed the near-bottom
    // threshold — a non-forced scroll then no-ops, and the same
    // misjudgement strands the arriving reply too. The user just
    // sent a message, so pin to the bottom outright.
    scrollTranscript({ force: true });
  }
}


function updateVolumePresentation() {
  const value = Number(volumeSlider.value);

  volumeValue.textContent = `${value}%`;

  volumeSlider.disabled = !voiceToggle.checked;
}

// The state poll writes the server volume back into the slider; while
// the user is mid-drag that write yanks the thumb back to the last
// committed value. Interaction marks the slider busy; the commit
// (change) or release clears it.
let volumeSliderActive = false;

volumeSlider.addEventListener("pointerdown", () => {
  volumeSliderActive = true;
});

volumeSlider.addEventListener("input", () => {
  volumeSliderActive = true;
  if (speechPlaybackGain) {
    speechPlaybackGain.gain.value = speechPlaybackVolume();
  }
});

volumeSlider.addEventListener("change", () => {
  volumeSliderActive = false;
});

volumeSlider.addEventListener("pointerup", () => {
  volumeSliderActive = false;
});

volumeSlider.addEventListener("pointercancel", () => {
  volumeSliderActive = false;
});

volumeSlider.addEventListener("blur", () => {
  volumeSliderActive = false;
});


function updateMicrophoneIdlePresentation() {
  microphoneButton.classList.toggle(
    "push-to-talk-mode",
    microphoneMode === "push_to_talk"
  );

  if (
    microphoneRecording
    || microphoneButton.classList.contains(
      "processing"
    )
  ) {
    return;
  }

  if (microphoneMode === "push_to_talk") {
    microphoneLabel.textContent = (
      "Push to talk"
    );

    microphoneButton.title = (
      "Hold to talk"
    );

    return;
  }

  microphoneLabel.textContent = (
    "Microphone"
  );

  microphoneButton.title = (
    "Start microphone recording"
  );
}


function stripPhotoMarkers(text) {
  // Mirror of app/photo_markers.py: the marker is machine-readable
  // intent, not prose. A photo-only message stores the reconstructed
  // marker as its durable text so the image has a message to live
  // on; the user sees the photo, never the syntax.
  return text
    .replace(/\[\s*photo\s*:[^\]\n]*\]\s*/gi, "")
    .trim();
}


const chatLightbox = document.getElementById("lightbox");
const chatLightboxImage = document.getElementById("lightbox-image");
const chatLightboxCaption = document.getElementById("lightbox-caption");
const chatLightboxClose = document.getElementById("lightbox-close");


function openChatLightbox(image) {
  if (!chatLightbox) {
    return;
  }
  chatLightboxImage.src = image.src;
  chatLightboxImage.alt = image.alt || "Generated image";
  chatLightboxCaption.textContent = image.alt || "Generated image";
  chatLightbox.hidden = false;
  document.body.classList.add("lightbox-open");
  chatLightboxClose.focus();
}


function closeChatLightbox() {
  if (!chatLightbox) {
    return;
  }
  chatLightbox.hidden = true;
  chatLightboxImage.removeAttribute("src");
  document.body.classList.remove("lightbox-open");
}


if (chatLightboxClose) {
  chatLightboxClose.addEventListener("click", closeChatLightbox);
  chatLightbox.addEventListener("click", (event) => {
    if (event.target === chatLightbox) {
      closeChatLightbox();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !chatLightbox.hidden) {
      closeChatLightbox();
    }
  });
}


function buildMessageImages(artifactIds) {
  const images = document.createElement("div");
  images.className = "message-images";

  for (const artifactId of artifactIds) {
    const image = document.createElement("img");
    image.className = "message-image";
    image.src = (
      "/api/gallery/image?artifact_id="
      + encodeURIComponent(artifactId)
    );
    image.alt = "Generated image";
    image.loading = "lazy";
    // Transcript photos open the same lightbox the gallery page
    // uses; live-test B4 finding: clicking a photo in chat did
    // nothing because only the gallery had the lightbox.
    image.tabIndex = 0;
    image.style.cursor = "zoom-in";
    image.addEventListener("click", () => openChatLightbox(image));
    image.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openChatLightbox(image);
      }
    });
    images.appendChild(image);
  }

  return images;
}


function buildRegenerateButton(messageId, label) {
  // Shared "fresh take" action: re-synthesizes the message's stored
  // text with a new seed and replaces its speech link. Used both as
  // "say it differently" on the latest spoken message and as
  // "retry speech" on a companion message whose synthesis failed
  // (milestone-12 punch: a failed synthesis had no retry affordance
  // at all). On success the transcript poll rebuilds the row's
  // control from the new link, so the button removes itself.
  const again = document.createElement("button");
  again.className = "speech-regenerate";
  again.type = "button";
  again.textContent = label;
  again.title = "Re-generate this message's speech";
  again.addEventListener("click", async () => {
    again.disabled = true;
    again.textContent = "\u2026";
    try {
      const response = await fetch("/api/speech/regenerate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message_id: messageId }),
      });
      if (!response.ok) {
        again.disabled = false;
        again.innerHTML =
          '<svg class="icon" aria-hidden="true"><use href="#icon-warn"></use></svg> could not regenerate';
        return;
      }

      // Play the new take immediately: a silent swap leaves the
      // user unsure whether anything happened.
      const body = await response.json();
      const newId = body?.speech?.artifact_id;

      if (newId && voiceToggle.checked) {
        const take = trackSpeechAudio(
          new Audio(
            "/api/speech?artifact_id="
            + encodeURIComponent(newId)
          )
        );
        const sliderValue = Number(volumeSlider.value);
        if (Number.isFinite(sliderValue)) {
          take.volume = Math.min(
            Math.max(sliderValue / 100, 0),
            1
          );
        }
        stopOtherSpeechExcept(take);
        take.play().catch(() => {});
      }

      again.remove();
    } catch (error) {
      again.disabled = false;
      again.innerHTML =
          '<svg class="icon" aria-hidden="true"><use href="#icon-warn"></use></svg> could not regenerate';
    }
  });
  return again;
}


function speechDownloadFilename(messageId) {
  // <companion>-<message-id>.wav, filesystem-safe. Falls back to the
  // artifact-less "speech" token if the message id is missing.
  const name = String(companionName || "companion")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  const id = String(messageId || "speech").replace(/[^a-zA-Z0-9]+/g, "-");
  return (name || "companion") + "-" + id + ".wav";
}


function buildSpeechControl(artifactId, messageId, isLatest) {
  // Play-from-history control for one retained speech artifact.
  // Playback fetches the stored WAV: instant, identical to what was
  // spoken, and exportable. The regenerate affordance appears on the
  // latest companion message only: regeneration is a fresh take
  // (new seed) that replaces this message's stored speech.
  const wrap = document.createElement("div");
  wrap.className = "message-speech";
  wrap.dataset.artifactId = String(artifactId);

  const audio = new Audio(
    "/api/speech?artifact_id=" + encodeURIComponent(artifactId)
  );

  trackSpeechAudio(audio);

  const play = document.createElement("button");
  play.className = "speech-play";
  play.type = "button";
  play.innerHTML =
      '<svg class="icon" aria-hidden="true"><use href="#icon-play"></use></svg>';
  play.title = "Play this message";
  play.addEventListener("click", () => {
    if (audio.paused) {
      // Punch #32: replay obeys the voice toggle (playback gate) and
      // the volume slider, same as live streamed speech.
      if (!voiceToggle.checked) {
        return;
      }
      const sliderValue = Number(volumeSlider.value);
      if (Number.isFinite(sliderValue)) {
        audio.volume = Math.min(Math.max(sliderValue / 100, 0), 1);
      }
      // A clip that already played to the end left the tracked set
      // (removed on "ended"), so a replay would be invisible to
      // stopOtherSpeechExcept and could overlap the next playback.
      // Re-register before playing; Set.add is idempotent.
      trackSpeechAudio(audio);
      stopOtherSpeechExcept(audio);
      audio.currentTime = 0;
      audio.play();
    } else {
      audio.pause();
    }
  });
  audio.addEventListener("play", () => {
    play.innerHTML =
      '<svg class="icon" aria-hidden="true"><use href="#icon-pause"></use></svg>';
  });
  audio.addEventListener("pause", () => {
    play.innerHTML =
      '<svg class="icon" aria-hidden="true"><use href="#icon-play"></use></svg>';
  });
  audio.addEventListener("ended", () => {
    play.innerHTML =
      '<svg class="icon" aria-hidden="true"><use href="#icon-play"></use></svg>';
  });
  wrap.appendChild(play);

  // Backlog item 8: keep a spoken message offline. The anchor points
  // at the same stored WAV the play button streams; the download
  // attribute names the file <companion>-<message-id>.wav so a saved
  // take is recognizable without the server (retention cap evicts the
  // artifact eventually, the downloaded copy does not).
  const download = document.createElement("a");
  download.className = "speech-download";
  download.href =
    "/api/speech?artifact_id=" + encodeURIComponent(artifactId);
  download.download = speechDownloadFilename(messageId);
  download.title = "Download this message";
  download.innerHTML =
    '<svg class="icon" aria-hidden="true"><use href="#icon-download"></use></svg>';
  wrap.appendChild(download);

  if (isLatest) {
    wrap.appendChild(
      buildRegenerateButton(
        messageId,
        "\u21BB say it differently"
      )
    );
  }

  return wrap;
}


function applyEntrySpeech(row, entry, isLatest) {
  // Idempotent in-place speech update, mirroring applyEntryImages.
  // An entry without a speech field carries no media information, so
  // existing media is left untouched.
  if (!("speech" in entry)) {
    return;
  }

  const column = row.querySelector(".message-column");

  if (!column) {
    return;
  }

  const existing = column.querySelector(".message-speech");

  if (
    existing
    && entry.speech
    && existing.dataset.artifactId === String(entry.speech)
  ) {
    // Punch #34: polls re-deliver recent entries; rebuilding the
    // control of a row whose audio is playing orphaned the playing
    // element (pause reverted to ▶ within a poll) and let a second ▶
    // loop the same take over itself. Same artifact = keep the control.
    return;
  }

  if (existing) {
    existing.remove();
  }

  if (entry.speech && entry.role === "companion") {
    column.appendChild(
      buildSpeechControl(
        entry.speech,
        entry.message_id,
        isLatest
      )
    );
  }
}


function applyEntryImages(row, entry) {
  // Idempotent in-place media update. A message whose images were
  // linked after its text bubble was first rendered keeps one row:
  // the existing image set is replaced, never duplicated. An entry
  // without an images field carries no media information, so the
  // existing media is left untouched.
  if (!Array.isArray(entry.images)) {
    return;
  }

  const column = row.querySelector(".message-column");

  if (!column) {
    return;
  }

  const existing = column.querySelector(".message-images");

  if (existing) {
    existing.remove();
  }

  if (entry.images.length) {
    column.appendChild(
      buildMessageImages(entry.images)
    );

    // Images can land after the bubble first rendered (a photo-only
    // turn's marker text strips to nothing). Re-strip the marker;
    // the photo itself is the content and renders in its own
    // container below. A row hidden as empty stays hidden only while
    // it has neither text nor images — this branch has images, so
    // reveal it.
    const bubble = column.querySelector(".message-bubble");

    if (bubble) {
      bubble.textContent = stripPhotoMarkers(
        bubble.textContent
      );
    }

    row.classList.remove("message-row-empty");
  }
}


function formatMessageTime(stamp) {
  const now = new Date();
  const hhmm = stamp.toLocaleTimeString(
    [],
    { hour: "2-digit", minute: "2-digit" }
  );

  if (stamp.toDateString() === now.toDateString()) {
    return hhmm;
  }

  const dateOpts = { month: "short", day: "numeric" };

  if (stamp.getFullYear() !== now.getFullYear()) {
    dateOpts.year = "numeric";
  }

  return (
    stamp.toLocaleDateString([], dateOpts)
    + ` ${hhmm}`
  );
}


function formatMessageTimestamp(stamp) {
  return stamp.toLocaleString(
    [],
    {
      weekday: "long",
      year: "numeric",
      month: "long",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    }
  );
}


function createMessageEntry(entry) {
  const row = document.createElement("div");
  row.className = `message-row ${entry.role}`;

  const column = document.createElement("div");
  column.className = "message-column";

  const name = document.createElement("div");
  name.className = "message-name";

  if (entry.role === "companion") {
    name.textContent = companionName;
  } else {
    name.textContent = "You";
  }

  // Proactive messages were initiated by the companion, not in
  // response to the user. A small badge keeps that visible without
  // changing how the message itself renders.
  if (entry.turn_source === "proactive") {
    const badge = document.createElement("span");
    badge.className = "proactive-badge";
    badge.innerHTML =
      '<svg class="icon" aria-hidden="true"><use href="#icon-chat"></use></svg> initiated';
    badge.title =
      "Your companion chose to reach out on their own.";
    name.appendChild(badge);
  }

  // Every transcript entry carries its durable created_at (live tail,
  // scrollback, and jump windows all serialize it). Show a muted time
  // beside the name - with the date once the message is older than
  // today - and keep the full stamp on hover. Entries without a
  // timestamp (none expected from the durable store) simply omit it.
  if (entry.created_at) {
    const stamp = new Date(entry.created_at);

    if (!Number.isNaN(stamp.getTime())) {
      const time = document.createElement("span");
      time.className = "message-time";
      time.textContent = formatMessageTime(stamp);
      time.title = formatMessageTimestamp(stamp);
      name.appendChild(time);
    }
  }

  const bubble = document.createElement("div");

  bubble.className = [
    "message-bubble",
    entry.role === "companion"
      ? "companion-bubble"
      : "user-bubble",
  ].join(" ");

  const hasImages = (
    Array.isArray(entry.images)
    && entry.images.length > 0
  );

  // A photo-only message's stored text is the marker itself; the
  // user sees the photo, never the syntax. If rendering failed and
  // no image arrived, the stripped bubble is empty, so hide it: the
  // photo-status placeholder already tells the user the photo did
  // not come out, and an empty bubble would just be a blank box.
  const displayText = stripPhotoMarkers(entry.text);

  bubble.textContent = displayText;

  if (!displayText && !hasImages) {
    // Nothing to show at all (photo-only turn whose render failed):
    // hide the whole row, not just the bubble, so no orphan name tag
    // is left behind. The photo-status placeholder reports the
    // failure instead.
    row.classList.add("message-row-empty");
  }

  column.appendChild(name);
  column.appendChild(bubble);

  if (hasImages) {
    column.appendChild(
      buildMessageImages(entry.images)
    );
  }

  if (entry.speech && entry.role === "companion") {
    column.appendChild(
      buildSpeechControl(
        entry.speech,
        entry.message_id,
        false
      )
    );
  }

  row.appendChild(column);

  row.dataset.entryId = String(entry.id);

  if (entry.message_id) {
    row.dataset.messageId = entry.message_id;
  }

  return row;
}


function insertBeforeThinking(element) {
  transcript.insertBefore(
    element,
    thinkingRow
  );
}


function clearTemporaryMessages() {
  document
    .querySelectorAll("[data-temporary='true']")
    .forEach((node) => node.remove());
}


function addTemporaryUserMessage(text) {
  const entry = {
    role: "user",
    text,
    id: "temporary",
  };

  const row = createMessageEntry(entry);

  row.dataset.temporary = "true";

  insertBeforeThinking(row);

  emptyState.hidden = true;
  scrollTranscript({ force: true });
}


function combineFloat32Chunks(chunks) {
  const totalLength = chunks.reduce(
    (total, chunk) => total + chunk.length,
    0
  );

  const result = new Float32Array(
    totalLength
  );

  let offset = 0;

  for (const chunk of chunks) {
    result.set(chunk, offset);
    offset += chunk.length;
  }

  return result;
}


function resampleTo16k(
  samples,
  sourceRate
) {
  const targetRate = 16000;

  if (sourceRate === targetRate) {
    return samples;
  }

  const ratio = sourceRate / targetRate;

  const outputLength = Math.floor(
    samples.length / ratio
  );

  const output = new Float32Array(
    outputLength
  );

  for (
    let index = 0;
    index < outputLength;
    index += 1
  ) {
    const start = Math.floor(
      index * ratio
    );

    const end = Math.min(
      samples.length,
      Math.floor(
        (index + 1) * ratio
      )
    );

    let sum = 0;

    for (
      let sourceIndex = start;
      sourceIndex < end;
      sourceIndex += 1
    ) {
      sum += samples[sourceIndex];
    }

    output[index] = (
      end > start
        ? sum / (end - start)
        : samples[start] || 0
    );
  }

  return output;
}



/* T6: two stacked <img> layers crossfade when the emotion changes.
   The incoming image is preloaded so the fade never shows a half
   picture; a failed load leaves the current image untouched. */
const avatarLayerA = document.querySelector(
  "#companion-avatar"
);

const avatarLayerB = document.querySelector(
  "#companion-avatar-b"
);

let avatarActiveLayer = null;

function avatarSrcFor(baseUrl, emotion) {
  if (!emotion) {
    return baseUrl;
  }

  return `${baseUrl}?e=${encodeURIComponent(emotion)}`;
}

function hideCompanionAvatars() {
  for (const layer of [avatarLayerA, avatarLayerB]) {
    layer.classList.remove("avatar-visible");
    layer.hidden = true;
    layer.removeAttribute("src");
  }

  avatarActiveLayer = null;
}

function showCompanionAvatar(src, alt) {
  if (
    avatarActiveLayer
    && avatarActiveLayer.getAttribute("src") === src
  ) {
    avatarActiveLayer.alt = alt;
    return;
  }

  const incoming = (
    avatarActiveLayer === avatarLayerA
      ? avatarLayerB
      : avatarLayerA
  );

  const outgoing = avatarActiveLayer;

  const preload = new Image();

  preload.onload = () => {
    incoming.src = src;
    incoming.alt = alt;
    incoming.hidden = false;

    // Force a layout pass so the fade starts from opacity 0.
    void incoming.offsetWidth;

    incoming.classList.add("avatar-visible");

    if (outgoing) {
      outgoing.classList.remove("avatar-visible");
    }

    avatarActiveLayer = incoming;
  };

  preload.onerror = () => {
    // A missing variant should never blank the portrait; the server
    // fallback already covers the normal case, so this is a dead
    // server or a broken file. Leave the current image standing.
  };

  preload.src = src;
}


function encodeMonoWav16k(samples) {
  const bytesPerSample = 2;
  const dataLength = (
    samples.length * bytesPerSample
  );

  const buffer = new ArrayBuffer(
    44 + dataLength
  );

  const view = new DataView(buffer);

  function writeString(offset, value) {
    for (
      let index = 0;
      index < value.length;
      index += 1
    ) {
      view.setUint8(
        offset + index,
        value.charCodeAt(index)
      );
    }
  }

  writeString(0, "RIFF");
  view.setUint32(
    4,
    36 + dataLength,
    true
  );

  writeString(8, "WAVE");
  writeString(12, "fmt ");

  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);

  view.setUint32(
    24,
    16000,
    true
  );

  view.setUint32(
    28,
    16000 * bytesPerSample,
    true
  );

  view.setUint16(
    32,
    bytesPerSample,
    true
  );

  view.setUint16(
    34,
    16,
    true
  );

  writeString(36, "data");

  view.setUint32(
    40,
    dataLength,
    true
  );

  let offset = 44;

  for (const sample of samples) {
    const clamped = Math.max(
      -1,
      Math.min(1, sample)
    );

    const value = (
      clamped < 0
        ? clamped * 0x8000
        : clamped * 0x7fff
    );

    view.setInt16(
      offset,
      value,
      true
    );

    offset += 2;
  }

  return new Blob(
    [buffer],
    {
      type: "audio/wav",
    }
  );
}


async function fetchJSON(
  url,
  options = {}
) {
  const response = await fetch(
    url,
    options
  );

  let payload = null;

  try {
    payload = await response.json();
  } catch {
    payload = {};
  }

  if (!response.ok) {
    throw new Error(
      payload.error
      || `Request failed (${response.status})`
    );
  }

  return payload;
}


function updateCapabilityAdvisory(advisory) {
  const banner = document.querySelector(
    "#capability-advisory"
  );

  if (!banner) {
    return;
  }

  if (!advisory || !advisory.message) {
    banner.hidden = true;
    banner.textContent = "";
    return;
  }

  banner.textContent = advisory.message;
  banner.hidden = false;
}


function updateSpeechAdvisory(advisory) {
  const banner = document.querySelector(
    "#speech-advisory"
  );

  if (!banner) {
    return;
  }

  if (!advisory || !advisory.message) {
    banner.hidden = true;
    banner.textContent = "";
    return;
  }

  banner.textContent = advisory.message;
  banner.hidden = false;
}


async function loadState() {
  try {
    const state = await fetchJSON(
      "/api/state"
    );

    updatePhotoPresentation(state.photos);
    speechPendingCount = (state.speech && state.speech.pending) || 0;
    updateSpeechAdvisory(state.speech_advisory);
    updateCapabilityAdvisory(state.capability_advisory);

    // M14 F2: the attach button exists only for models the user
    // confirmed as vision-capable (stored setting, never a raw probe
    // verdict). If the setting was just turned off, a queued upload
    // can no longer be sent, so drop it visibly.
    const attachEnabled = Boolean(state.vision_attach_enabled);
    imageButton.hidden = !attachEnabled;

    if (!attachEnabled && pendingImage) {
      clearPendingImage();
      showComposerNote(
        "Attached image removed: the chat model is no longer "
        + "confirmed for images."
      );
    }

    onlineDot.classList.remove(
      "offline"
    );

    companionName = (
      state.companion.display_name
      || "Companion"
    );

    document.querySelector(
      "#sidebar-name"
    ).textContent = companionName;

    document.querySelector(
      "#header-name"
    ).textContent = companionName;

    thinkingName.textContent = (
      companionName
    );

    messageInput.placeholder = (
      `Type a message to ${companionName}…`
    );

    const placeholder = (
      document.querySelector(
        "#avatar-placeholder"
      )
    );

    if (state.companion.avatar_url) {
      // T6: the shown photo follows the companion's mood. The server
      // falls back to the canon portrait when no variant exists for
      // the emotion, so the query is only a hint.
      showCompanionAvatar(
        avatarSrcFor(
          state.companion.avatar_url,
          state.companion.emotion
        ),
        `${companionName} portrait`
      );
      placeholder.hidden = true;
    } else {
      hideCompanionAvatars();
      placeholder.hidden = false;
      placeholder.textContent = (
        companionName.charAt(0).toUpperCase()
        || "C"
      );
    }

    voiceToggle.checked = (
      state.audio.voice_enabled
    );

    if (!volumeSliderActive) {
      volumeSlider.value = String(
        Math.round(
          state.audio.volume * 100
        )
      );
    }

    updateVolumePresentation();

    if (state.settings) {
      const prebuffer = Number(state.settings.speech_prebuffer_seconds);
      speechPrebufferSeconds = Number.isFinite(prebuffer) && prebuffer > 0
        ? prebuffer
        : 0;

      microphoneMode = (
        state.settings.microphone_mode
        || "manual"
      );

      microphoneDeviceId = (
        state.settings.microphone_device_id
        || null
      );
    }

    updateMicrophoneIdlePresentation();

  } catch {
    onlineDot.classList.add(
      "offline"
    );
  }
}


function markLatestCompanionSpeechRegenerate() {
  // Only the newest companion message with retained speech offers
  // "say it differently": older messages keep play-from-history only.
  const rows = transcript.querySelectorAll(
    ".message-row.companion"
  );

  let latest = null;

  for (const row of rows) {
    if (row.querySelector(".message-speech")) {
      latest = row;
    }
  }

  // Sweep every regenerate button and pending hint, then re-add the
  // one that belongs to the current state. The old cleanup only
  // touched non-latest rows, so a "retry speech" button added while
  // speech was missing survived the speech landing late (cold model)
  // and blocked "say it differently" until a page refresh. A button
  // mid-click (disabled, waiting on the regenerate response) stays.
  for (const row of rows) {
    for (const stale of row.querySelectorAll(
      ".speech-regenerate, .speech-pending-hint"
    )) {
      if (stale.disabled) {
        continue;
      }
      stale.remove();
    }
  }

  if (latest) {
    const speech = latest.querySelector(".message-speech");
    const messageId = latest.dataset.messageId;

    if (
      speech
      && messageId
      && !latest.querySelector(".speech-regenerate")
    ) {
      speech.appendChild(
        buildRegenerateButton(
          messageId,
          "\u21BB say it differently"
        )
      );
    }
  }

  // Milestone-12 punch: a companion message whose speech synthesis
  // failed has no audio control at all, so it offered no way to
  // retry. The newest spoken-text companion message without retained
  // speech gets a "retry speech" button; the backend regenerates
  // from the message's stored text, and the poll rebuilds the row
  // once the link exists.
  let noSpeech = null;

  for (const row of rows) {
    const messageId = row.dataset.messageId;
    const bubble = row.querySelector(".message-bubble");

    if (
      messageId
      && !row.querySelector(".message-speech")
      && !row.querySelector(".speech-regenerate")
      && !row.classList.contains("message-row-empty")
      && bubble
      && bubble.textContent.trim().length > 0
    ) {
      noSpeech = row;
    }
  }

  if (noSpeech) {
    const column = noSpeech.querySelector(".message-column");

    if (column) {
      if (speechPendingCount > 0) {
        // The server still has this turn's synthesis in flight. A
        // cold model (MPS first run) can take tens of seconds; an
        // instant retry button read as a failure.
        const hint = document.createElement("div");
        hint.className = "speech-pending-hint";
        hint.textContent = "\u2026 speech on its way";
        column.appendChild(hint);
      } else {
        column.appendChild(
          buildRegenerateButton(
            noSpeech.dataset.messageId,
            "\u21BB retry speech"
          )
        );
      }
    }
  }
}


async function syncTranscript() {
  if (submitting) {
    return;
  }

  if (historyViewing) {
    // A jumped-to history window is a frozen slice of the past; live
    // appends would strand new messages above unrelated old ones.
    // Sending a message or "Back to latest" exits history viewing.
    return;
  }

  // Capture follow intent before any DOM change. The send flow removes
  // the temporary user row and thinking indicator (shrinking the
  // transcript) immediately before this runs, and freshly appended
  // bubbles routinely exceed the near-bottom threshold, so re-checking
  // after the append would strand the view above the newest content.
  const followBottom = (
    isTranscriptNearBottom() || followNextSync
  );
  followNextSync = false;

  try {
    const since = Math.max(1, lastEntryId - 2);
    const payload = await fetchJSON(
      `/api/transcript?after=${lastEntryId}&since=${since}`
    );

    if (
      typeof payload.older_available === "boolean"
    ) {
      olderAvailable = payload.older_available;
    }

    if (!payload.entries.length) {
      return;
    }

    for (const entry of payload.entries) {
      if (
        oldestMessageId === null
        && entry.message_id
      ) {
        oldestMessageId = entry.message_id;
      }

      const existingRow = entry.message_id
        ? transcript.querySelector(
            `[data-message-id="${CSS.escape(
              String(entry.message_id)
            )}"]`
          )
        : null;

      if (existingRow) {
        // In-place update: the bubble already exists (for example a
        // message whose images were linked after its first render),
        // so refresh its media instead of appending a duplicate row.
        applyEntryImages(existingRow, entry);
        applyEntrySpeech(existingRow, entry, false);
      } else {
        insertBeforeThinking(
          createMessageEntry(entry)
        );
      }

      lastEntryId = Math.max(
        lastEntryId,
        entry.id
      );
    }

    markLatestCompanionSpeechRegenerate();

    emptyState.hidden = true;
    scrollTranscript({ force: followBottom });

    if (isFirstRender) {
      isFirstRender = false;
      beginInitialScrollSettle();
    }
  } catch (error) {
    showError(error.message);
  }
}


async function loadOlderMessages() {
  if (
    loadingOlder
    || !olderAvailable
    || oldestMessageId === null
    || initialSettleActive
  ) {
    return;
  }

  loadingOlder = true;

  try {
    const payload = await fetchJSON(
      "/api/transcript"
      + `?before_message=${encodeURIComponent(oldestMessageId)}`
      + "&limit=100"
    );

    if (!payload.entries.length) {
      olderAvailable = false;
      return;
    }

    const anchorRow = transcript.querySelector(
      "[data-message-id]"
    );

    const previousHeight = transcript.scrollHeight;

    for (const entry of payload.entries) {
      const row = createMessageEntry(entry);

      transcript.insertBefore(row, anchorRow);
    }

    // Keep the previously visible messages stationary while older
    // content is inserted above them. The reposition must be
    // instant: an animated anchor drifts and re-triggers the
    // near-top scroll listener.
    transcript.style.scrollBehavior = "auto";
    transcript.scrollTop = (
      transcript.scrollHeight - previousHeight
    );
    transcript.style.scrollBehavior = "";

    oldestMessageId = (
      payload.entries[0].message_id
    );

    olderAvailable = Boolean(payload.has_more);
  } catch (error) {
    showError(error.message);
    olderAvailable = false;
  } finally {
    loadingOlder = false;
  }
}


transcript.addEventListener(
  "scroll",
  () => {
    if (initialSettleActive) {
      return;
    }

    if (transcript.scrollTop > 40) {
      return;
    }

    loadOlderMessages();
  }
);


const historyCalButton = document.querySelector(
  "#history-cal-button"
);

const historyCalendar = document.querySelector(
  "#history-calendar"
);

const historyCalTitle = document.querySelector(
  "#history-cal-title"
);

const historyCalGrid = document.querySelector(
  "#history-cal-grid"
);

const historyCalPrev = document.querySelector(
  "#history-cal-prev"
);

const historyCalNext = document.querySelector(
  "#history-cal-next"
);

const MONTH_NAMES = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

let historyDates = new Set();
let historyOldestMonth = null;
let historyNewestMonth = null;
let historyCalMonth = null;
let historySelectedDate = null;
let historyDatesFetchedAt = 0;

const historyNewerButton = document.querySelector(
  "#history-newer"
);

const historyLatestButton = document.querySelector(
  "#history-latest"
);

const historyStatus = document.querySelector(
  "#history-status"
);


function clearMessageRows() {
  transcript
    .querySelectorAll("[data-message-id]")
    .forEach((row) => row.remove());
}


function updateHistoryNavButtons() {
  historyNewerButton.hidden = !windowHasNewer;
  historyLatestButton.hidden = !historyViewing;
}


function resetHistoryView() {
  historyViewing = false;
  windowHasNewer = false;
  newestWindowMessageId = null;
  lastEntryId = 0;
  oldestMessageId = null;
  olderAvailable = false;
  isFirstRender = true;
  clearMessageRows();
  historyStatus.hidden = true;
  historySelectedDate = null;
  historyCalButton.textContent = "Pick a date...";
  updateHistoryNavButtons();
}


function renderHistoryWindow(entries) {
  clearMessageRows();

  for (const entry of entries) {
    insertBeforeThinking(
      createMessageEntry(entry)
    );
  }

  oldestMessageId = entries[0].message_id;
  newestWindowMessageId = (
    entries[entries.length - 1].message_id
  );

  emptyState.hidden = true;

  // A jumped-to window opens at its top: the oldest message of the
  // requested period. The settle guard keeps the near-top scroll
  // listener from immediately paging older content over the window.
  transcript.style.scrollBehavior = "auto";
  transcript.scrollTop = 0;
  transcript.style.scrollBehavior = "";
  beginInitialScrollSettle();
}


function localDayKey(date) {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}


function formatDayLabel(dateText) {
  const parts = dateText.split("-").map(Number);
  return (
    MONTH_NAMES[parts[1] - 1].slice(0, 3)
    + ` ${parts[2]}, ${parts[0]}`
  );
}


function monthValue(monthText) {
  const parts = monthText.split("-").map(Number);
  return parts[0] * 12 + (parts[1] - 1);
}


async function loadHistoryDates() {
  // The facet only grows when a brand-new day gains its first
  // message, so one fetch per minute is plenty while the calendar
  // stays open across a session.
  if (
    historyDatesFetchedAt
    && Date.now() - historyDatesFetchedAt < 60000
  ) {
    return;
  }

  try {
    const payload = await fetchJSON(
      "/api/transcript/dates"
    );
    historyDates = new Set(payload.dates);
    historyDatesFetchedAt = Date.now();

    if (payload.dates.length) {
      historyOldestMonth = payload.dates[0].slice(0, 7);
      historyNewestMonth = payload.dates[
        payload.dates.length - 1
      ].slice(0, 7);
    } else {
      historyOldestMonth = null;
      historyNewestMonth = null;
    }
  } catch (error) {
    showError(error.message);
  }
}


function renderHistoryCalendar() {
  historyCalGrid.textContent = "";

  if (!historyOldestMonth) {
    historyCalTitle.textContent = "No history";
    historyCalPrev.disabled = true;
    historyCalNext.disabled = true;

    const hint = document.createElement("div");
    hint.className = "history-cal-hint";
    hint.textContent = "No saved history yet.";
    historyCalGrid.appendChild(hint);
    return;
  }

  if (!historyCalMonth) {
    const newest = historyNewestMonth.split("-").map(Number);
    historyCalMonth = new Date(newest[0], newest[1] - 1, 1);
  }

  const year = historyCalMonth.getFullYear();
  const month = historyCalMonth.getMonth();

  historyCalTitle.textContent = (
    `${MONTH_NAMES[month]} ${year}`
  );

  const shownMonth = (
    `${year}-${String(month + 1).padStart(2, "0")}`
  );

  historyCalPrev.disabled = Boolean(
    historyOldestMonth
    && monthValue(shownMonth) <= monthValue(historyOldestMonth)
  );
  historyCalNext.disabled = Boolean(
    historyNewestMonth
    && monthValue(shownMonth) >= monthValue(historyNewestMonth)
  );

  const firstWeekday = new Date(year, month, 1).getDay();
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const todayKey = localDayKey(new Date());

  for (let i = 0; i < firstWeekday; i += 1) {
    const blank = document.createElement("span");
    blank.className = "history-cal-day history-cal-day--blank";
    historyCalGrid.appendChild(blank);
  }

  for (let day = 1; day <= daysInMonth; day += 1) {
    const dayKey = (
      `${shownMonth}-${String(day).padStart(2, "0")}`
    );

    const cell = document.createElement("button");
    cell.type = "button";
    cell.className = "history-cal-day";
    cell.textContent = String(day);

    if (dayKey === todayKey) {
      cell.classList.add("history-cal-day--today");
    }

    if (historyDates.has(dayKey)) {
      cell.classList.add("history-cal-day--available");
      cell.title = "Jump to this day";

      if (dayKey === historySelectedDate) {
        cell.classList.add("history-cal-day--selected");
      }

      cell.addEventListener(
        "click",
        () => jumpToHistoryDate(dayKey)
      );
    } else {
      cell.disabled = true;
    }

    historyCalGrid.appendChild(cell);
  }
}


function openHistoryCalendar() {
  historyCalendar.hidden = false;
  historyCalButton.setAttribute("aria-expanded", "true");
  renderHistoryCalendar();
}


function closeHistoryCalendar() {
  historyCalendar.hidden = true;
  historyCalButton.setAttribute("aria-expanded", "false");
}


async function jumpToHistoryDate(date) {
  if (!date || loadingOlder) {
    return;
  }

  loadingOlder = true;
  historyStatus.hidden = true;

  try {
    const payload = await fetchJSON(
      "/api/transcript/jump"
      + `?date=${encodeURIComponent(date)}`
      + "&limit=100"
    );

    if (!payload.entries.length) {
      historyStatus.textContent = (
        "No messages on or after that date."
      );
      historyStatus.hidden = false;
      return;
    }

    historySelectedDate = date;
    historyCalButton.textContent = formatDayLabel(date);
    closeHistoryCalendar();

    historyViewing = true;
    windowHasNewer = Boolean(
      payload.has_newer
    );

    olderAvailable = Boolean(
      payload.has_older
    );

    renderHistoryWindow(payload.entries);
    updateHistoryNavButtons();
  } catch (error) {
    showError(error.message);
  } finally {
    loadingOlder = false;
  }
}


async function loadNewerMessages() {
  if (
    loadingOlder
    || !windowHasNewer
    || newestWindowMessageId === null
  ) {
    return;
  }

  loadingOlder = true;
  historyNewerButton.disabled = true;

  try {
    const payload = await fetchJSON(
      "/api/transcript"
      + `?after_message=${encodeURIComponent(
          newestWindowMessageId
        )}`
      + "&limit=100"
    );

    if (!payload.entries.length) {
      windowHasNewer = false;
      updateHistoryNavButtons();
      return;
    }

    for (const entry of payload.entries) {
      insertBeforeThinking(
        createMessageEntry(entry)
      );
    }

    newestWindowMessageId = (
      payload.entries[payload.entries.length - 1]
        .message_id
    );

    windowHasNewer = Boolean(payload.has_more);

    if (!windowHasNewer) {
      // The window now reaches the newest message: live syncing can
      // resume and new replies append normally again.
      historyViewing = false;
      lastEntryId = 0;
      oldestMessageId = null;
      olderAvailable = true;
      syncTranscript();
    }

    updateHistoryNavButtons();
  } catch (error) {
    showError(error.message);
  } finally {
    loadingOlder = false;
    historyNewerButton.disabled = false;
  }
}


historyCalButton.addEventListener(
  "click",
  async (event) => {
    event.stopPropagation();

    if (!historyCalendar.hidden) {
      closeHistoryCalendar();
      return;
    }

    await loadHistoryDates();
    openHistoryCalendar();
  }
);

historyCalPrev.addEventListener(
  "click",
  () => {
    historyCalMonth = new Date(
      historyCalMonth.getFullYear(),
      historyCalMonth.getMonth() - 1,
      1
    );
    renderHistoryCalendar();
  }
);

historyCalNext.addEventListener(
  "click",
  () => {
    historyCalMonth = new Date(
      historyCalMonth.getFullYear(),
      historyCalMonth.getMonth() + 1,
      1
    );
    renderHistoryCalendar();
  }
);

document.addEventListener(
  "click",
  (event) => {
    if (
      !historyCalendar.hidden
      && !historyCalendar.contains(event.target)
      && event.target !== historyCalButton
    ) {
      closeHistoryCalendar();
    }
  }
);

document.addEventListener(
  "keydown",
  (event) => {
    if (event.key === "Escape" && !historyCalendar.hidden) {
      closeHistoryCalendar();
    }
  }
);

// ---- History search ----

const historySearchInput = document.querySelector(
  "#history-search-input"
);

const historySearchResults = document.querySelector(
  "#history-search-results"
);

let historySearchTimer = null;
let historySearchPayload = [];


function closeHistorySearch() {
  historySearchResults.hidden = true;
  historySearchResults.textContent = "";
  historySearchPayload = [];
}


function renderHistorySearchResults() {
  historySearchResults.textContent = "";

  if (!historySearchPayload.length) {
    const hint = document.createElement("div");
    hint.className = "history-search-empty";
    hint.textContent = "No matching messages.";
    historySearchResults.appendChild(hint);
    historySearchResults.hidden = false;
    return;
  }

  for (const hit of historySearchPayload) {
    const item = document.createElement("button");
    item.type = "button";
    item.className = "history-search-item";
    item.dataset.messageId = hit.message_id;
    item.setAttribute("role", "option");

    const head = document.createElement("div");
    head.className = "history-search-head";

    const who = document.createElement("span");
    who.className = "history-search-who";
    who.textContent = hit.role === "companion"
      ? companionName
      : "You";
    head.appendChild(who);

    const when = document.createElement("span");
    when.className = "history-search-when";
    const stamp = new Date(hit.created_at);
    when.textContent = Number.isNaN(stamp.getTime())
      ? ""
      : formatDayLabel(localDayKey(stamp));
    head.appendChild(when);

    const snippet = document.createElement("div");
    snippet.className = "history-search-snippet";
    snippet.textContent = hit.snippet;

    item.append(head, snippet);
    historySearchResults.appendChild(item);
  }

  historySearchResults.hidden = false;
}


async function runHistorySearch() {
  const query = historySearchInput.value.trim();

  if (query.length < 2) {
    closeHistorySearch();
    return;
  }

  try {
    const payload = await fetchJSON(
      "/api/transcript/search"
      + `?q=${encodeURIComponent(query)}`
      + "&limit=50"
    );

    historySearchPayload = payload.results || [];
    renderHistorySearchResults();
  } catch (error) {
    showError(error.message);
  }
}


historySearchInput.addEventListener(
  "input",
  () => {
    if (historySearchTimer) {
      clearTimeout(historySearchTimer);
    }

    const query = historySearchInput.value.trim();

    if (query.length < 2) {
      closeHistorySearch();
      return;
    }

    historySearchTimer = setTimeout(
      runHistorySearch,
      250
    );
  }
);


historySearchInput.addEventListener(
  "keydown",
  (event) => {
    if (event.key === "Escape") {
      closeHistorySearch();
      historySearchInput.value = "";
    }
  }
);


async function jumpToHistoryMessage(messageId) {
  if (!messageId || loadingOlder) {
    return;
  }

  loadingOlder = true;
  historyStatus.hidden = true;

  try {
    const payload = await fetchJSON(
      "/api/transcript/jump-message"
      + `?message_id=${encodeURIComponent(messageId)}`
      + "&limit=100"
    );

    if (!payload.entries.length) {
      historyStatus.textContent = (
        "That message could not be loaded."
      );
      historyStatus.hidden = false;
      return;
    }

    closeHistorySearch();
    closeHistoryCalendar();
    historySearchInput.value = "";

    historyViewing = true;
    windowHasNewer = Boolean(payload.has_newer);
    olderAvailable = Boolean(payload.has_older);

    renderHistoryWindow(payload.entries);
    updateHistoryNavButtons();

    // renderHistoryWindow armed the initial-scroll settle (pins the
    // view to newest content for ~1s, for restored-conversation
    // loads). A jump is deliberate history navigation: cancel it or
    // its rAF/250/700ms pins yank the view off the hit -- on touch
    // devices nothing else cancels it (desktop wheel/touchmove did).
    cancelInitialSettle();

    // Land on the hit itself, not the top of the window, and flash
    // it so it is easy to spot in context.
    const hit = transcript.querySelector(
      `[data-message-id="${CSS.escape(messageId)}"]`
    );

    if (hit) {
      transcript.style.scrollBehavior = "auto";
      hit.scrollIntoView({ block: "center" });
      transcript.style.scrollBehavior = "";
      hit.classList.add("message-row--flash");
      setTimeout(
        () => hit.classList.remove("message-row--flash"),
        1600
      );
    }
  } catch (error) {
    showError(error.message);
  } finally {
    loadingOlder = false;
  }
}


historySearchResults.addEventListener(
  "click",
  (event) => {
    const item = event.target.closest(
      "button[data-message-id]"
    );

    if (!item) {
      return;
    }

    jumpToHistoryMessage(item.dataset.messageId);
  }
);


document.addEventListener(
  "click",
  (event) => {
    if (
      !historySearchResults.hidden
      && !historySearchResults.contains(event.target)
      && event.target !== historySearchInput
    ) {
      closeHistorySearch();
    }
  }
);


historyNewerButton.addEventListener(
  "click",
  loadNewerMessages
);

historyLatestButton.addEventListener(
  "click",
  () => {
    resetHistoryView();
    syncTranscript();
  }
);


async function updateAudio(update) {
  const payload = await fetchJSON(
    "/api/audio",
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(update),
    }
  );

  voiceToggle.checked = (
    payload.audio.voice_enabled
  );

  if (!volumeSliderActive) {
    volumeSlider.value = String(
      Math.round(
        payload.audio.volume * 100
      )
    );
  }

  updateVolumePresentation();
}


// Browsers only expose getUserMedia in secure contexts (HTTPS or
// localhost). Over plain HTTP on a LAN IP the API is silently missing,
// which otherwise reads as a broken microphone. Returns a user-facing
// explanation, or null when the block is something else.
function microphoneAccessBlockReason() {
  if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
    return null;
  }
  if (!window.isSecureContext) {
    return "Microphone needs HTTPS (or localhost). Over a plain-HTTP "
      + "LAN address browsers block microphone access, so voice "
      + "features are unavailable. Text chat and voice replies work.";
  }
  return null;
}

async function startMicrophoneRecording() {
  if (
    submitting
    || microphoneRecording
  ) {
    return;
  }

  clearError();

  if (
    !navigator.mediaDevices
    || !navigator.mediaDevices.getUserMedia
  ) {
    showError(microphoneAccessBlockReason()
      || "Browser microphone access is not available.");
    return;
  }

  try {
    const audioConstraints = {
      channelCount: 1,
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    };

    if (microphoneDeviceId) {
      audioConstraints.deviceId = {
        exact: microphoneDeviceId,
      };
    }

    microphoneStream = (
      await navigator.mediaDevices.getUserMedia({
        audio: audioConstraints,
      })
    );

    microphoneContext = new AudioContext();

    microphoneSampleRate = (
      microphoneContext.sampleRate
    );

    microphoneSource = (
      microphoneContext.createMediaStreamSource(
        microphoneStream
      )
    );

    microphoneProcessor = (
      microphoneContext.createScriptProcessor(
        4096,
        1,
        1
      )
    );

    microphoneChunks = [];

    microphoneProcessor.onaudioprocess = (
      event
    ) => {
      const input = (
        event.inputBuffer.getChannelData(0)
      );

      microphoneChunks.push(
        new Float32Array(input)
      );
    };

    microphoneSource.connect(
      microphoneProcessor
    );

    microphoneProcessor.connect(
      microphoneContext.destination
    );

    microphoneRecording = true;

    microphoneButton.classList.add(
      "recording"
    );

    if (microphoneMode === "push_to_talk") {
      microphoneLabel.textContent = (
        "Release to send"
      );

      microphoneButton.title = (
        "Release to transcribe and send"
      );

      if (!microphonePushHeld) {
        await stopMicrophoneRecording();
      }

    } else {
      microphoneLabel.textContent = (
        "Stop recording"
      );

      microphoneButton.title = (
        "Stop microphone recording"
      );
    }

  } catch (error) {
    // Punch #29: the raw platform string ("The request is not allowed
    // by the user agent or the platform in the current context...")
    // tells the user nothing. Name the problem and the next step.
    if (
      error
      && (
        error.name === "NotAllowedError"
        || error.name === "SecurityError"
      )
    ) {
      showError(
        "Microphone access was blocked. Allow the microphone for "
        + "this site in your browser's site settings, then try "
        + "again — or type your message above."
      );
    } else if (
      error
      && error.name === "NotFoundError"
      && microphoneDeviceId
    ) {
      showError(
        "The selected microphone is no longer available. Pick a "
        + "different one in Settings, then try again."
      );
    } else {
      showError(
        error.message
        || "Microphone access failed."
      );
    }

    await cleanupMicrophone();
  }
}


async function cleanupMicrophone() {
  if (microphoneProcessor) {
    microphoneProcessor.disconnect();
    microphoneProcessor.onaudioprocess = null;
  }

  if (microphoneSource) {
    microphoneSource.disconnect();
  }

  if (microphoneStream) {
    for (
      const track
      of microphoneStream.getTracks()
    ) {
      track.stop();
    }
  }

  if (microphoneContext) {
    try {
      await microphoneContext.close();
    } catch {
      // Already closed.
    }
  }

  microphoneStream = null;
  microphoneContext = null;
  microphoneSource = null;
  microphoneProcessor = null;
}


async function stopMicrophoneRecording() {
  if (!microphoneRecording) {
    return;
  }

  microphoneRecording = false;

  // Set once the transcript lands in the composer: focus follows the
  // draft instead of returning to the mic button.
  let drafted = false;

  microphoneButton.classList.remove(
    "recording"
  );

  microphoneButton.classList.add(
    "processing"
  );

  microphoneButton.disabled = true;

  microphoneLabel.textContent = (
    "Transcribing…"
  );

  const chunks = microphoneChunks;
  const sampleRate = microphoneSampleRate;

  microphoneChunks = [];

  await cleanupMicrophone();

  try {
    if (!chunks.length) {
      throw new Error(
        "No microphone audio was captured."
      );
    }

    const combined = (
      combineFloat32Chunks(chunks)
    );

    const samples16k = resampleTo16k(
      combined,
      sampleRate
    );

    const wav = encodeMonoWav16k(
      samples16k
    );

    const transcription = await fetchJSON(
      "/api/transcribe",
      {
        method: "POST",
        headers: {
          "Content-Type": "audio/wav",
        },
        body: wav,
      }
    );

    const text = (
      transcription.text || ""
    ).trim();

    if (!text) {
      throw new Error(
        "No speech was recognized."
      );
    }

    clearError();

    // Punch #30: the transcript is an editable draft, not a sent
    // message. Imperfect transcription (accuracy, punctuation) gets a
    // correction pass in the composer before it reaches the
    // companion; the voice call stays the hands-free option.
    insertComposerDraft(text);
    drafted = true;

  } catch (error) {
    showError(
      error.message
      || "Microphone transcription failed."
    );

  } finally {
    microphoneButton.classList.remove(
      "processing"
    );

    microphoneButton.disabled = false;

    updateMicrophoneIdlePresentation();

    if (
      microphoneMode === "push_to_talk"
      && !drafted
    ) {
      microphoneButton.focus({
        preventScroll: true,
      });
    } else {
      messageInput.focus();
    }
  }
}


microphoneButton.addEventListener(
  "click",
  async () => {
    if (microphoneMode !== "manual") {
      return;
    }

    if (microphoneRecording) {
      await stopMicrophoneRecording();
    } else {
      await startMicrophoneRecording();
    }
  }
);


microphoneButton.addEventListener(
  "pointerdown",
  async (event) => {
    if (
      microphoneMode !== "push_to_talk"
      || event.button !== 0
    ) {
      return;
    }

    event.preventDefault();

    microphoneButton.focus({
      preventScroll: true,
    });

    microphonePushHeld = true;

    try {
      microphoneButton.setPointerCapture(
        event.pointerId
      );
    } catch {
      // Pointer capture is optional.
    }

    await startMicrophoneRecording();
  }
);


async function releasePushToTalk() {
  if (microphoneMode !== "push_to_talk") {
    return;
  }

  microphonePushHeld = false;

  if (microphoneRecording) {
    await stopMicrophoneRecording();
  }
}


microphoneButton.addEventListener(
  "pointerup",
  releasePushToTalk
);


microphoneButton.addEventListener(
  "pointercancel",
  releasePushToTalk
);


microphoneButton.addEventListener(
  "keydown",
  async (event) => {
    if (
      microphoneMode !== "push_to_talk"
      || event.repeat
      || (
        event.key !== " "
        && event.key !== "Enter"
      )
    ) {
      return;
    }

    event.preventDefault();

    microphonePushHeld = true;

    await startMicrophoneRecording();
  }
);


microphoneButton.addEventListener(
  "keyup",
  async (event) => {
    if (
      microphoneMode !== "push_to_talk"
      || (
        event.key !== " "
        && event.key !== "Enter"
      )
    ) {
      return;
    }

    event.preventDefault();

    await releasePushToTalk();
  }
);


imageButton.addEventListener(
  "click",
  () => {
    imageInput.click();
  }
);


imageInput.addEventListener(
  "change",
  () => {
    const file = imageInput.files && imageInput.files[0];

    if (!file) {
      return;
    }

    if (file.size > MAX_UPLOAD_BYTES) {
      clearPendingImage();
      showError("Image is larger than the 8 MB limit.");
      return;
    }

    const reader = new FileReader();

    reader.addEventListener(
      "load",
      () => {
        // data URL: "data:<mime>;base64,<payload>" - split once.
        const url = String(reader.result);
        const comma = url.indexOf(",");
        const header = url.slice(5, comma);
        const mime = header.split(";")[0];

        pendingImage = {
          data_b64: url.slice(comma + 1),
          mime,
          name: file.name || null,
        };

        renderPendingImage(url);
        clearError();
      }
    );

    reader.addEventListener(
      "error",
      () => {
        clearPendingImage();
        showError("The image could not be read.");
      }
    );

    reader.readAsDataURL(file);
  }
);


messageForm.addEventListener(
  "submit",
  async (event) => {
    event.preventDefault();

    if (submitting) {
      return;
    }

    const text = messageInput.value.trim();

    if (!text) {
      return;
    }

    clearError();
    clearComposerNote();

    if (historyViewing) {
      // Sending returns to the live conversation: drop the history
      // window and let the next sync re-render the newest messages.
      resetHistoryView();
    }

    submitting = true;

    messageInput.value = "";
    messageInput.disabled = true;
    sendButton.disabled = true;
    imageButton.disabled = true;

    // The attachment belongs to this send only: claim it now so a
    // later re-render can never resend it.
    const attachedImage = pendingImage;
    clearPendingImage();

    stopCompanionSpeech();
    addTemporaryUserMessage(text);
    setThinking(true);
    followNextSync = true;

    try {
      const body = { text, source: "text" };

      if (attachedImage) {
        body.image = attachedImage;
      }

      const result = await fetchJSON(
        "/api/message",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify(body),
        }
      );

      if (result && result.turn && result.turn.image_note) {
        // Whether the model actually received the image (or the
        // chat model is not vision-confirmed and only text went
        // through) must be visible, not silently swallowed.
        showComposerNote(result.turn.image_note);
      }

      clearTemporaryMessages();
      setThinking(false);

      submitting = false;

      await syncTranscript();
    } catch (error) {
      clearTemporaryMessages();
      showError(error.message);
      submitting = false;
    } finally {
      setThinking(false);

      messageInput.disabled = false;
      sendButton.disabled = false;
      imageButton.disabled = false;
      messageInput.focus();

      await loadState();
    }
  }
);


messageInput.addEventListener(
  "keydown",
  (event) => {
    if (
      event.key === "Enter"
      && !event.shiftKey
    ) {
      event.preventDefault();

      messageForm.requestSubmit();
    }
  }
);


messageInput.addEventListener(
  "input",
  () => {
    messageInput.style.height = "auto";

    messageInput.style.height = (
      `${Math.min(
        messageInput.scrollHeight,
        150
      )}px`
    );
  }
);


voiceToggle.addEventListener(
  "change",
  async () => {
    clearError();

    try {
      await updateAudio({
        voice_enabled: voiceToggle.checked,
      });
    } catch (error) {
      showError(error.message);
      await loadState();
    }
  }
);


volumeSlider.addEventListener(
  "input",
  () => {
    updateVolumePresentation();

    // Punch #32: the slider claims live control, so in-flight speech
    // (streamed chunks and history replays) follows it immediately.
    const sliderValue = Number(volumeSlider.value);

    if (!Number.isFinite(sliderValue)) {
      return;
    }

    const volume = Math.min(Math.max(sliderValue / 100, 0), 1);

    for (const audio of activeSpeechAudios) {
      if (!audio.paused) {
        audio.volume = volume;
      }
    }

    if (speechActiveChunk) {
      speechActiveChunk.volume = volume;
    }
  }
);


volumeSlider.addEventListener(
  "change",
  async () => {
    clearError();

    try {
      await updateAudio({
        volume: (
          Number(volumeSlider.value)
          / 100
        ),
      });
    } catch (error) {
      showError(error.message);
      await loadState();
    }
  }
);


const menuButton = document.getElementById("menu-button");

if (menuButton) {
  menuButton.addEventListener("click", async () => {
    if (!window.confirm("Return to the companion menu?")) {
      return;
    }

    menuButton.disabled = true;
    menuButton.textContent = "Returning...";

    // Close our own streaming connections before asking the server
    // to exit: uvicorn's graceful shutdown waits for open
    // connections, and this tab's SSE stream is exactly what keeps
    // the shutdown from completing.
    eventStreamStopped = true;
    if (eventStreamAbort) {
      eventStreamAbort.abort();
    }
    if (window.voiceCallController) {
      window.voiceCallController.stop();
    }

    try {
      await fetch("/api/exit", { method: "POST" });
    } catch (error) {
      // The server stops as part of exiting, so a dropped connection
      // here is expected.
    }

    // The launcher re-execs into the chooser; wait until something
    // answers on the same origin again, then hand the browser over.
    const waitForMenu = async () => {
      for (let attempt = 0; attempt < 40; attempt += 1) {
        try {
          // /api/model/status is served by the chooser; a 200 here
          // means the menu is up and ready.
          const response = await fetch("/api/model/status", { cache: "no-store" });
          if (response.ok) {
            break;
          }
        } catch (error) {
          // Server still down between chat exit and chooser bind.
        }
        await new Promise((resolve) => window.setTimeout(resolve, 500));
      }
      window.location.assign("/");
    };

    waitForMenu();
  });
}


async function start() {
  await loadState();
  await syncTranscript();

  messageInput.focus();

  window.setInterval(
    loadState,
    600
  );

  // Watchdog cadence: SSE events drive the instant refreshes; this
  // interval only guarantees freshness if the stream is down. The flag
  // is checked per tick because it flips after the stream connects.
  let watchdogTicks = 0;
  window.setInterval(
    () => {
      watchdogTicks += 1;
      // While the stream is healthy, poll every ~5 s; otherwise ~1 s.
      if (eventStreamConnected && watchdogTicks % 5 !== 0) {
        return;
      }
      syncTranscript();
    },
    1000
  );

  startEventStream();
}


start();
