"use strict";

/*
 * Milestone 7 increment 3: hands-free Voice Conversation Mode.
 *
 * A call-style overlay on the existing chat UI. This module owns only
 * browser-side voice transport (microphone capture, energy VAD,
 * transcription dispatch) and a deterministic state machine. It never
 * starts, stops, loads, or unloads model services: entering or leaving
 * a call touches only getUserMedia tracks and a browser AudioContext.
 * The durable text conversation is written through the same
 * POST /api/message path as ordinary chat, so a voice-transport
 * failure can never lose a turn: the composer below the call bar
 * stays usable in every state.
 */

const VOICE_STATES = Object.freeze([
  "listening",
  "thinking",
  "speaking",
  "muted",
  "interrupted",
  "error",
]);

// Deterministic transition table. "off" is the implicit state when no
// call is active. Every edge is explicit; anything not listed is
// rejected, which keeps the UI honest about what can happen next.
// Stored as a single-line JSON string so the test suite can parse it.
// Grace period between a reply landing and its first audio chunk
// arriving. Streaming synthesis normally delivers the first chunk
// in 1-3 s; 30 s is far beyond the worst realistic first-chunk
// latency (cold TTS, queued synthesis) while still rescuing the
// call when voice output is dead (TTS down, provider error). If
// audio arrives after the fallback fired, onSpeechStart re-syncs
// the state machine and clears the hint.
const SPEECH_ARRIVAL_GRACE_MS = 30000;

const SILENCE_HALLUCINATIONS = new Set([
  "thank you",
  "thanks",
  "bye",
  "bye bye",
  "thank you bye",
  "thank you bye bye",
  "you're welcome",
  "thanks for watching",
  "thank you for watching",
  "thanks for listening",
  "thank you for listening",
  "please subscribe",
  "goodnight",
  "good night",
]);

const VOICE_TRANSITIONS_JSON = `{"off":["listening","error"],"listening":["thinking","muted","error","off"],"thinking":["speaking","listening","muted","error","off"],"speaking":["listening","interrupted","muted","error","off"],"muted":["listening","thinking","speaking","error","off"],"interrupted":["listening","thinking","muted","error","off"],"error":["listening","muted","off"]}`;

const VOICE_TRANSITIONS = Object.freeze(JSON.parse(VOICE_TRANSITIONS_JSON));

function voiceTransitionAllowed(from, to) {
  const allowed = VOICE_TRANSITIONS[from];
  return Array.isArray(allowed) && allowed.indexOf(to) !== -1;
}

// Energy-based endpointing on the ScriptProcessor path already used by
// push-to-talk. The noise floor tracks the quietest recent frames so a
// noisy room raises the gate instead of breaking it. A short pre-roll
// ring keeps the first syllable from being clipped.
const VAD_CONFIG = Object.freeze({
  frameSamples: 4096,
  preRollFrames: 3,
  startFrames: 2,
  silenceMs: 700,
  maxUtteranceMs: 15000,
  absoluteFloor: 0.008,
  floorMultiplier: 3,
});

function frameRms(samples) {
  let sum = 0;
  for (let i = 0; i < samples.length; i += 1) {
    sum += samples[i] * samples[i];
  }
  return Math.sqrt(sum / Math.max(1, samples.length));
}

class UtteranceVad {
  constructor(config) {
    this.config = Object.freeze(Object.assign({}, VAD_CONFIG, config || {}));
    this.reset();
  }

  reset() {
    this.speaking = false;
    this.noiseFloor = this.config.absoluteFloor;
    this.preRoll = [];
    this.utterance = [];
    this.silenceMs = 0;
    this.utteranceMs = 0;
    this.startRun = 0;
  }

  threshold() {
    return Math.max(
      this.noiseFloor * this.config.floorMultiplier,
      this.config.absoluteFloor
    );
  }

  // Start an in-progress utterance from frames captured elsewhere
  // (barge-in pre-roll): the barge detector's run-in frames are user
  // speech by construction - residual playback sits below its gate -
  // so they belong at the head of the interrupted utterance.
  seed(frames, frameMs) {
    if (!frames || frames.length === 0) {
      return;
    }
    this.speaking = true;
    this.utterance = frames.slice();
    this.utteranceMs = frameMs * this.utterance.length;
    this.silenceMs = 0;
    this.preRoll = [];
  }

  // Feed one input frame. Returns the utterance's frames when the
  // utterance ends (endpoint or cap), otherwise null.
  push(frame, frameMs) {
    const rms = frameRms(frame);
    const gate = this.threshold();

    if (!this.speaking) {
      if (rms < gate) {
        this.noiseFloor = this.noiseFloor * 0.9 + rms * 0.1;
        this.startRun = 0;
      } else {
        this.startRun += 1;
      }
      this.preRoll.push(frame);
      if (this.preRoll.length > this.config.preRollFrames) {
        this.preRoll.shift();
      }
      if (this.startRun >= this.config.startFrames) {
        this.speaking = true;
        this.utterance = this.preRoll.slice();
        this.preRoll = [];
        this.utteranceMs = frameMs * this.utterance.length;
        this.silenceMs = 0;
      }
      return null;
    }

    this.utterance.push(frame);
    this.utteranceMs += frameMs;
    if (rms >= gate) {
      this.silenceMs = 0;
    } else {
      this.silenceMs += frameMs;
    }
    if (
      this.silenceMs >= this.config.silenceMs ||
      this.utteranceMs >= this.config.maxUtteranceMs
    ) {
      const frames = this.utterance;
      this.reset();
      return frames;
    }
    return null;
  }
}

// Default dependencies. These reuse the app.js globals (fetchJSON,
// encodeMonoWav16k, stopCompanionSpeech) which are window-scoped
// because both files are classic scripts. Only /api/events needs a
// raw fetch so the reader loop can stream.
const DEFAULT_DEPS = Object.freeze({
  transcribe: async function (wavBlob) {
    return fetchJSON("/api/transcribe", {
      method: "POST",
      headers: { "Content-Type": "audio/wav" },
      body: wavBlob,
    });
  },
  sendMessage: async function (text) {
    return fetchJSON("/api/message", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: text, source: "voice" }),
    });
  },
  cancelSpeech: async function () {
    return fetchJSON("/api/speech/cancel", { method: "POST" });
  },
  getState: async function () {
    return fetchJSON("/api/state");
  },
});

// Automatic barge-in: while the companion is speaking, sustained
// speech energy on the (echo-cancelled) mic interrupts playback.
// The gate is stricter than the utterance VAD - a higher multiplier
// and a longer run-in - because the mic may still carry residual
// playback, and a grace window after playback starts covers AEC
// convergence and initial playback transients. Live testing on the
// Dell (checklist C2-C4, 2026-11-23) showed speaker output at the
// end of a line crossing the original 4x/0.012 gate, so the gate
// was raised; the echo guard in handleUtterance is the backstop for
// whatever still leaks through.
const BARGE_CONFIG = Object.freeze({
  floorMultiplier: 6,
  absoluteFloor: 0.02,
  startFrames: 5,
  graceMs: 900,
  // Onset ramp kept ahead of the gate-crossing run: a word's first
  // frames (soft consonant attack) sit below the strict gate, so the
  // ring of recent frames is what actually reaches the STT head.
  preRollFrames: 3,
});

class BargeInDetector {
  constructor(config) {
    this.config = Object.freeze(
      Object.assign({}, BARGE_CONFIG, config || {})
    );
    this.reset();
  }

  reset() {
    this.noiseFloor = this.config.absoluteFloor;
    this.startRun = 0;
    this.recentFrames = [];
  }

  // Hand back (and clear) the recent-frame ring: the gate-crossing
  // run plus the onset frames ahead of it. The head may carry faint
  // residual playback (echoCancellation has already removed most of
  // it); that trade is deliberate - a clipped first word is worse
  // for STT than a few hundred ms of quiet bleed.
  takePreRoll() {
    const frames = this.recentFrames;
    this.recentFrames = [];
    return frames;
  }

  // Feed one frame during the speaking state. Returns true once
  // speech is sustained past the run-in requirement.
  push(frame, frameMs, elapsedMs) {
    if (elapsedMs < this.config.graceMs) {
      return false;
    }
    // The ring fills from every post-grace frame, sub-gate included:
    // a word's onset ramp lives below the strict gate.
    this.recentFrames.push(frame);
    const ringCap =
      this.config.startFrames + this.config.preRollFrames;
    if (this.recentFrames.length > ringCap) {
      this.recentFrames.shift();
    }
    const rms = frameRms(frame);
    const gate = Math.max(
      this.noiseFloor * this.config.floorMultiplier,
      this.config.absoluteFloor
    );
    if (rms < gate) {
      this.noiseFloor = this.noiseFloor * 0.9 + rms * 0.1;
      this.startRun = 0;
      return false;
    }
    this.startRun += 1;
    return this.startRun >= this.config.startFrames;
  }
}

class VoiceCallController {
  constructor(deps) {
    this.deps = Object.assign({}, DEFAULT_DEPS, deps || {});
    this.state = "off";
    this.vad = new UtteranceVad();
    this.barge = new BargeInDetector();
    this.speakingSinceMs = 0;
    this.audioContext = null;
    this.mediaStream = null;
    this.sourceNode = null;
    this.processorNode = null;
    this.voiceEnabled = true;
    this.turnPending = false;
    // Echo guard: the text of the reply most recently spoken by the
    // companion. A transcribed utterance that is mostly words from
    // this line is the companion's own voice returning through the
    // mic, not a user turn.
    this.lastSpokenText = "";
    this.echoCount = 0;
    this.echoHint = "";
    this.speechWatchdog = null;
    this.speechUnavailableHint = "";
    this.sseAbort = null;
    this.availabilityTimer = null;
    this.lastError = "";
  }

  // Single funnel for every state change. Rejects edges that are not
  // in the transition table so the UI can never drift.
  transition(to) {
    if (!voiceTransitionAllowed(this.state, to)) {
      return false;
    }
    this.state = to;
    if (typeof updateVoiceCallBar === "function") {
      updateVoiceCallBar(this);
    }
    return true;
  }

  async start() {
    if (this.state !== "off") {
      return;
    }
    this.lastError = "";
    if (!this.transition("listening")) {
      return;
    }
    try {
      const audioConstraints = {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      };
      if (typeof microphoneDeviceId !== "undefined" && microphoneDeviceId) {
        audioConstraints.deviceId = { exact: microphoneDeviceId };
      }
      this.mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: audioConstraints,
      });
      const AudioCtor = window.AudioContext || window.webkitAudioContext;
      this.audioContext = new AudioCtor();
      if (this.audioContext.state === "suspended") {
        await this.audioContext.resume();
      }
      this.sourceNode = this.audioContext.createMediaStreamSource(
        this.mediaStream
      );
      this.processorNode = this.audioContext.createScriptProcessor(4096, 1, 1);
      const self = this;
      const frameMs = (4096 / this.audioContext.sampleRate) * 1000;
      this.frameMs = frameMs;
      this.debug = { frames: 0, lastRms: 0, gate: 0, utterances: 0 };
      this.processorNode.onaudioprocess = function (event) {
        const frame = new Float32Array(event.inputBuffer.getChannelData(0));
        if (self.state === "speaking") {
          // Automatic barge-in: sustained user speech interrupts
          // playback instead of being discarded.
          if (self.barge.push(frame, frameMs,
              performance.now() - self.speakingSinceMs)) {
            self.interrupt(self.barge.takePreRoll());
          }
          return;
        }
        if (self.state !== "listening") {
          return;
        }
        const utterance = self.vad.push(frame, frameMs);
        if (self.debug) {
          self.debug.frames += 1;
          self.debug.lastRms = frameRms(frame);
          self.debug.gate = self.vad.threshold();
        }
        if (utterance) {
          if (self.debug) {
            self.debug.utterances += 1;
          }
          self.handleUtterance(utterance);
        }
      };
      this.sourceNode.connect(this.processorNode);
      this.processorNode.connect(this.audioContext.destination);
    } catch (err) {
      this.lastError =
        (typeof microphoneAccessBlockReason === "function"
          && microphoneAccessBlockReason())
        || "Microphone unavailable — continue in text above.";
      this.cleanupAudio();
      this.transition("error");
      return;
    }
    this.startSseListener();
    this.startAvailabilityPoll();
  }

  // Whisper reliably invents short sign-off phrases over silence or
  // non-speech audio (keyboard clicks, breathing, room noise). Live
  // test finding: typing in the composer during a call produced
  // "Thank you. Bye. Bye." as a user turn. Exact-match blocklist
  // after normalization; a genuinely spoken "bye" mid-call is lost,
  // but ending a call is the end-call button's job, not an utterance.
  isSilenceHallucination(text) {
    const norm = text
      .toLowerCase()
      .replace(/[^a-z0-9' ]+/g, " ")
      .split(/\s+/)
      .filter(function (w) { return w.length > 0; })
      .join(" ");
    return SILENCE_HALLUCINATIONS.has(norm);
  }

  // True when the transcribed text is mostly words from the line the
  // companion just spoke - i.e. her own voice returning through the
  // mic. Word containment (not exact match) because STT of echo is
  // lossy and may capture only a tail fragment of the line.
  looksLikeEcho(text) {
    const spoken = this.lastSpokenText;
    if (!spoken || !text) {
      return false;
    }
    const norm = function (s) {
      return s
        .toLowerCase()
        .replace(/[^a-z0-9' ]+/g, " ")
        .split(/\s+/)
        .filter(function (w) { return w.length > 0; });
    };
    const heard = norm(text);
    if (heard.length === 0) {
      return false;
    }
    const spokenWords = norm(spoken);
    // Echo is a fragment of her own audio, so its words appear in her
    // line as a CONTIGUOUS run, in order. Scattered word overlap is
    // just on-topic conversation: live-test C2 finding - with her
    // talking about hugs, every genuine reply mentioning "hug" shared
    // 60%+ scattered words with her line and was silently dropped.
    // Require a contiguous common run covering most of the utterance.
    let bestRun = 0;
    for (let i = 0; i < heard.length; i++) {
      for (let j = 0; j < spokenWords.length; j++) {
        let run = 0;
        while (
          i + run < heard.length &&
          j + run < spokenWords.length &&
          heard[i + run] === spokenWords[j + run]
        ) {
          run += 1;
        }
        if (run > bestRun) {
          bestRun = run;
        }
      }
    }
    const minRun = Math.max(2, Math.ceil(heard.length * 0.6));
    return bestRun >= minRun;
  }

  // Count an echo event and surface the headphones hint once enough
  // have accumulated to be confident the room is echoey.
  noteEcho() {
    this.echoCount += 1;
    if (this.echoCount >= 2 && !this.echoHint) {
      this.echoHint =
        "She keeps hearing her own voice — headphones make interruptions much more reliable.";
    }
  }

  // An utterance ended by endpoint or cap. Encode it with the same
  // helpers push-to-talk uses, transcribe, then submit through the
  // durable message path. Failures degrade to text chat; they never
  // block the composer.
  async handleUtterance(frames) {
    if (!this.transition("thinking")) {
      return;
    }
    this.vad.reset();
    let text = "";
    try {
      const combined = combineFloat32Chunks(frames);
      const resampled = resampleTo16k(
        combined,
        this.audioContext ? this.audioContext.sampleRate : 16000
      );
      const wav = encodeMonoWav16k(resampled);
      const result = await this.deps.transcribe(wav);
      text = (result && result.text ? result.text : "").trim();
    } catch (err) {
      // 422 means "No speech was recognized": silently resume.
      if (err && /no speech/i.test(String(err.message))) {
        this.transition("listening");
        return;
      }
      this.lastError = "Transcription failed — continue in text above.";
      this.transition("error");
      return;
    }
    if (!text) {
      this.transition("listening");
      return;
    }
    if (this.isSilenceHallucination(text)) {
      // Non-speech audio transcribed as a stock sign-off phrase.
      // Drop it silently; it is not a user turn.
      this.transition("listening");
      return;
    }
    if (this.looksLikeEcho(text)) {
      // The mic transcribed the companion's own playback. Discard it
      // silently: sending it would inject a garbage turn (live-test
      // finding: the model replied to its own echoed words).
      this.noteEcho();
      this.transition("listening");
      return;
    }
    this.echoCount = 0;
    this.turnPending = true;
    if (typeof addTemporaryUserMessage === "function") {
      addTemporaryUserMessage(text);
    }
    if (typeof setThinking === "function") {
      setThinking(true);
    }
    const self = this;
    this.deps
      .sendMessage(text)
      .then(function (body) {
        const reply = body && body.turn && body.turn.response_text;
        if (typeof reply === "string" && reply) {
          self.lastSpokenText = reply;
        }
      })
      .catch(function (err) {
        self.turnPending = false;
        self.lastError = "The companion could not respond — try again, or continue in text above.";
        if (self.state === "thinking") {
          self.transition("error");
        }
      })
      .finally(function () {
        if (typeof setThinking === "function") {
          setThinking(false);
        }
        if (typeof clearTemporaryMessages === "function") {
          clearTemporaryMessages();
        }
        if (typeof syncTranscript === "function") {
          syncTranscript();
        }
      });
  }

  // app.js's SSE client discards event names, so the call controller
  // keeps its own reader on /api/events to react per-event. The
  // connection is read-only: it never triggers server side effects.
  async startSseListener() {
    const self = this;
    this.sseAbort = new AbortController();
    try {
      const response = await fetch("/api/events", {
        headers: { Accept: "text/event-stream" },
        signal: this.sseAbort.signal,
      });
      if (!response.ok || !response.body) {
        return;
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      for (;;) {
        const chunk = await reader.read();
        if (chunk.done) {
          break;
        }
        buffer += decoder.decode(chunk.value, { stream: true });
        let split = buffer.indexOf("\n\n");
        while (split !== -1) {
          const frame = buffer.slice(0, split);
          buffer = buffer.slice(split + 2);
          self.handleSseFrame(frame);
          split = buffer.indexOf("\n\n");
        }
      }
    } catch (err) {
      // SSE dropouts are non-fatal: state polling still advances the
      // call. The next call re-opens the stream.
    }
  }

  handleSseFrame(frame) {
    let name = "";
    frame.split("\n").forEach(function (line) {
      if (line.indexOf("event:") === 0) {
        name = line.slice(6).trim();
      }
    });
    if (!name || name === "hello") {
      return;
    }
    if (name === "turn_complete") {
      this.onTurnComplete();
    } else if (name === "speech_discarded") {
      if (this.state === "speaking") {
        this.transition("interrupted");
        this.transition("listening");
      }
    }
  }

  onTurnComplete() {
    if (!this.turnPending) {
      return;
    }
    this.turnPending = false;
    if (this.state !== "thinking") {
      return;
    }
    // If TTS is off the reply is text-only: go straight back to
    // listening. Otherwise the speech hook will observe playback and
    // move us to speaking; stay in thinking until it does.
    if (!this.voiceEnabled) {
      this.transition("listening");
      return;
    }
    // voice_enabled is a user setting, not a health check: with the
    // TTS service down, no playback event ever arrives and the call
    // would sit on "Thinking..." forever (C6 degrade-path finding).
    // Arm a watchdog so a silent turn falls back to listening.
    this.armSpeechWatchdog();
  }

  armSpeechWatchdog() {
    this.clearSpeechWatchdog();
    const self = this;
    this.speechWatchdog = window.setTimeout(function () {
      self.speechWatchdog = null;
      if (self.state !== "thinking") {
        return;
      }
      self.speechUnavailableHint =
        "Voice output is unavailable right now — replies will appear as text.";
      self.transition("listening");
    }, SPEECH_ARRIVAL_GRACE_MS);
  }

  clearSpeechWatchdog() {
    if (this.speechWatchdog) {
      window.clearTimeout(this.speechWatchdog);
      this.speechWatchdog = null;
    }
  }

  // Keep the TTS availability flag fresh so the call degrades when
  // voice output is off: no speech will ever play, so we never enter
  // the speaking state and the hint bar explains replies are text.
  startAvailabilityPoll() {
    const self = this;
    this.availabilityTimer = window.setInterval(async function () {
      try {
        const state = await self.deps.getState();
        self.voiceEnabled = !!(state && state.audio && state.audio.voice_enabled);
      } catch (err) {
        // Keep the previous value on transient failures.
      }
    }, 3000);
  }

  // Wrap app.js's trackSpeechAudio so playback events drive the
  // speaking state. Classic-script top-level functions are window
  // properties, so reassigning the global is observed by app.js.
  installSpeechHook() {
    const self = this;
    if (typeof window.trackSpeechAudio !== "function" ||
        window.trackSpeechAudio.__voiceModeHooked) {
      return;
    }
    const original = window.trackSpeechAudio;
    const hooked = function (audio) {
      const result = original.call(window, audio);
      self.onSpeechTracked(audio);
      return result;
    };
    hooked.__voiceModeHooked = true;
    window.trackSpeechAudio = hooked;
  }

  // trackSpeechAudio runs when an element is *created*, which includes
  // transcript play buttons that may never play. Transitioning on
  // creation pinned the call in "speaking" forever whenever a reply
  // rendered with an attached artifact (live-test finding). Wait for
  // the element to actually start.
  onSpeechTracked(audio) {
    const self = this;
    const onStart = function () {
      audio.removeEventListener("playing", onStart);
      self.onSpeechStart(audio);
    };
    audio.addEventListener("playing", onStart);
  }

  onSpeechStart(audio) {
    const self = this;
    // Audio is playing: the turn is not silent after all.
    this.clearSpeechWatchdog();
    if (this.speechUnavailableHint && this.state === "listening") {
      // Late audio after the watchdog already fell back to listening
      // (slow first chunk): route through thinking so the state
      // machine reflects that the companion is speaking. Gated on the
      // hint so transcript play-button clicks during a call keep
      // their existing no-state-change behavior.
      this.transition("thinking");
    }
    this.speechUnavailableHint = "";
    if (this.state === "thinking" || this.state === "interrupted") {
      this.transition("speaking");
    }
    if (this.state === "speaking") {
      // Restart the grace window on every new playback so AEC has
      // time to settle before barge-in can fire.
      this.barge.reset();
      this.speakingSinceMs = performance.now();
    }
    audio.addEventListener("ended", function () {
      // Streaming delivery plays chunk N fully before chunk N+1, so
      // a chunk ending with more chunks queued is not the end of
      // speech: stay in speaking until the queue drains.
      if (
        self.state === "speaking" &&
        !(typeof window.speechChunksPending === "function" &&
          window.speechChunksPending())
      ) {
        self.transition("listening");
      }
    });
    audio.addEventListener("pause", function () {
      // A pause before "ended" means the audio was stopped early,
      // e.g. by stopCompanionSpeech: treat as an interruption.
      if (self.state === "speaking" && !audio.ended) {
        self.transition("interrupted");
        self.transition("listening");
      }
    });
  }

  // Manual interrupt: stop local playback and ask the server to
  // discard the in-flight generation. Automatic barge-in is
  // increment 4; this is the call-bar button path.
  interrupt(preRollFrames) {
    if (this.state !== "speaking") {
      return;
    }
    const runFrames = preRollFrames || [];
    this.barge.reset();
    if (typeof stopCompanionSpeech === "function") {
      stopCompanionSpeech();
    }
    this.deps.cancelSpeech()
      .then(function (body) {
        if (
          body &&
          typeof body.generation === "number" &&
          typeof window.markSpeechStale === "function"
        ) {
          window.markSpeechStale(body.generation);
        }
      })
      .catch(function () {});
    this.transition("interrupted");
    this.transition("listening");
    // The run-in frames the detector needed to trigger (~340 ms) are
    // the head of what the user said: seed the VAD so the first
    // syllable survives into the transcribed utterance.
    this.vad.seed(runFrames, this.frameMs || 85);
  }

  toggleMute() {
    if (this.state === "listening") {
      this.vad.reset();
      this.transition("muted");
    } else if (this.state === "muted") {
      this.vad.reset();
      this.transition("listening");
    }
  }

  async stop() {
    if (this.state === "off") {
      return;
    }
    this.transition("off");
    this.cleanupAudio();
    if (this.sseAbort) {
      this.sseAbort.abort();
      this.sseAbort = null;
    }
    if (this.availabilityTimer) {
      window.clearInterval(this.availabilityTimer);
      this.availabilityTimer = null;
    }
    this.clearSpeechWatchdog();
    this.vad.reset();
    this.turnPending = false;
  }

  // Release only browser resources: mic tracks, processor graph, and
  // the AudioContext. No server or model service is touched.
  cleanupAudio() {
    if (this.processorNode) {
      try {
        this.processorNode.disconnect();
      } catch (err) {}
      this.processorNode.onaudioprocess = null;
      this.processorNode = null;
    }
    if (this.sourceNode) {
      try {
        this.sourceNode.disconnect();
      } catch (err) {}
      this.sourceNode = null;
    }
    if (this.mediaStream) {
      this.mediaStream.getTracks().forEach(function (track) {
        track.stop();
      });
      this.mediaStream = null;
    }
    if (this.audioContext) {
      this.audioContext.close().catch(function () {});
      this.audioContext = null;
    }
  }
}

// Control-strip call UI. A phone button joins the strip beside the
// microphone; while a call is active the microphone slot is replaced
// by the contextual call control (mute while listening/thinking,
// interrupt while speaking). State and hints render in the existing
// audio-status line so no permanent bar is needed.
function buildVoiceCallControls(controller) {
  if (document.getElementById("voice-call-button")) {
    return;
  }
  const micButton = document.getElementById("microphone-button");
  const strip = micButton ? micButton.parentNode : null;
  if (!strip) {
    return;
  }

  const callButton = document.createElement("button");
  callButton.id = "voice-call-button";
  callButton.className =
    "control-button microphone-button push-to-talk-mode voice-call-button";
  callButton.type = "button";
  callButton.title = "Start voice call";
  callButton.innerHTML =
    '<svg class="icon" aria-hidden="true"><use href="#icon-phone"></use></svg>' +
    '<span id="voice-call-label">Call</span>';
  callButton.addEventListener("click", function () {
    if (controller.state === "off") {
      controller.start();
    } else if (controller.state === "error") {
      controller.stop().then(function () {
        controller.start();
      });
    } else {
      controller.stop();
    }
  });
  if (strip.firstChild) {
    strip.insertBefore(callButton, strip.firstChild);
  } else {
    strip.appendChild(callButton);
  }

  // While a call is active, the microphone button is repurposed as
  // the contextual call control. A capture-phase guard on the strip
  // runs before app.js's push-to-talk listeners and swallows them,
  // so the two capture paths can never overlap.
  const callAction = () => {
    if (controller.state === "speaking") {
      controller.interrupt();
    } else {
      controller.toggleMute();
    }
  };
  strip.addEventListener(
    "click",
    function (event) {
      if (controller.state === "off") {
        return;
      }
      if (event.target.closest("#microphone-button")) {
        event.preventDefault();
        event.stopPropagation();
        callAction();
      }
    },
    true
  );
  ["pointerdown", "pointerup", "pointercancel", "keydown", "keyup", "touchstart"].forEach(
    function (kind) {
      strip.addEventListener(
        kind,
        function (event) {
          if (
            controller.state !== "off" &&
            event.target.closest("#microphone-button")
          ) {
            event.preventDefault();
            event.stopPropagation();
          }
        },
        true
      );
    }
  );

  const statusLine = document.createElement("div");
  statusLine.id = "voice-call-status";
  statusLine.className = "audio-status";
  statusLine.setAttribute("role", "status");
  statusLine.setAttribute("aria-live", "polite");
  statusLine.hidden = true;
  strip.parentNode.insertBefore(statusLine, strip.nextSibling);
}

function updateVoiceCallBar(controller) {
  const callButton = document.getElementById("voice-call-button");
  if (!callButton) {
    return;
  }
  const micButton = document.getElementById("microphone-button");
  const micLabel = document.getElementById("microphone-label");
  const callLabel = document.getElementById("voice-call-label");
  const status = document.getElementById("voice-call-status");
  const state = controller.state;
  const active = state !== "off";

  callButton.classList.remove(
    "voice-call-listening",
    "voice-call-thinking",
    "voice-call-speaking",
    "voice-call-muted",
    "voice-call-interrupted",
    "voice-call-error"
  );
  callButton.classList.add("voice-call-" + state);
  callButton.title = active ? "End voice call" : "Start voice call";
  if (callLabel) {
    callLabel.textContent =
      state === "off" ? "Call" : state === "error" ? "Retry" : "End";
  }

  // Repurpose the microphone button in place: same element, same
  // chrome, new meaning while the call owns the microphone.
  if (micButton && micLabel) {
    if (active && state !== "error") {
      micButton.classList.add("voice-call-control-active");
      if (state === "speaking") {
        micLabel.innerHTML =
          '<svg class="icon" aria-hidden="true"><use href="#icon-stop"></use></svg> Interrupt';
        micButton.title = "Interrupt";
      } else if (state === "muted") {
        micLabel.innerHTML =
          '<svg class="icon" aria-hidden="true"><use href="#icon-mic"></use></svg> Unmute';
        micButton.title = "Unmute";
      } else {
        micLabel.innerHTML =
          '<svg class="icon" aria-hidden="true"><use href="#icon-mic-off"></use></svg> Mute';
        micButton.title = "Mute";
      }
    } else {
      micButton.classList.remove("voice-call-control-active");
      window.updateMicrophoneIdlePresentation();
    }
  }

  if (status) {
    status.hidden = !active;
    let text = controller.lastError || "";
    if (!text && active && controller.echoHint) {
      text = controller.echoHint;
    }
    if (!text && active && controller.speechUnavailableHint) {
      text = controller.speechUnavailableHint;
    }
    if (!text && active && !controller.voiceEnabled) {
      text = "Voice output is off — replies will appear as text.";
    }
    if (!text) {
      text =
        state === "error"
          ? "Call error."
          : state.charAt(0).toUpperCase() + state.slice(1) + "…";
    }
    status.textContent = text;
  }
}

// Module init: app.js has already run (script order), so its globals
// exist. Expose the controller for the console and future increments.
const voiceCallController = new VoiceCallController();
window.VoiceCallController = VoiceCallController;
window.VOICE_STATES = VOICE_STATES;
window.VOICE_TRANSITIONS = VOICE_TRANSITIONS;
window.VOICE_TRANSITIONS_JSON = VOICE_TRANSITIONS_JSON;
window.voiceTransitionAllowed = voiceTransitionAllowed;
window.voiceCallController = voiceCallController;
// app.js resets the mic button label on every state poll; wrap it so
// an active call keeps its contextual label.
if (typeof window.updateMicrophoneIdlePresentation === "function") {
  const originalIdle = window.updateMicrophoneIdlePresentation;
  window.updateMicrophoneIdlePresentation = function () {
    if (voiceCallController.state !== "off") {
      return;
    }
    originalIdle.call(window);
  };
}
voiceCallController.installSpeechHook();
buildVoiceCallControls(voiceCallController);
updateVoiceCallBar(voiceCallController);
