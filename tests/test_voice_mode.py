"""Milestone 7 increment 3: Voice Conversation Mode constraints.

These tests encode the increment's hard requirements: the browser
state machine is deterministic and total over its declared states,
voice-mode.js touches no service-lifecycle endpoints, and the static
asset is served by the chat app.
"""

import json
import re
from pathlib import Path

import pytest

import app.webapp.chat as chat_module

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
VOICE_MODE_JS = WEB_DIR / "voice-mode.js"

EXPECTED_STATES = {
    "off",
    "listening",
    "thinking",
    "speaking",
    "muted",
    "interrupted",
    "error",
}


def _transition_table():
    source = VOICE_MODE_JS.read_text(encoding="utf-8")
    match = re.search(
        r"const VOICE_TRANSITIONS_JSON = `(.*?)`;",
        source,
        flags=re.DOTALL,
    )
    assert match, "VOICE_TRANSITIONS_JSON constant not found"
    return json.loads(match.group(1))


def test_voice_mode_js_exists():
    assert VOICE_MODE_JS.is_file()


def test_transition_table_covers_all_states():
    table = _transition_table()
    assert set(table) == EXPECTED_STATES
    for targets in table.values():
        assert set(targets) <= EXPECTED_STATES


def test_transition_table_is_deterministic_and_reachable():
    table = _transition_table()
    # No duplicate targets, no self-loops (every edge must be a
    # deliberate change of state).
    for source, targets in table.items():
        assert len(targets) == len(set(targets))
        assert source not in targets
    # Every state is reachable from off or listening.
    reachable = set()
    frontier = ["off", "listening"]
    while frontier:
        current = frontier.pop()
        for target in table[current]:
            if target not in reachable:
                reachable.add(target)
                frontier.append(target)
    assert reachable == EXPECTED_STATES


def test_error_state_can_recover_or_end():
    table = _transition_table()
    assert "listening" in table["error"]
    assert "off" in table["error"]


def test_voice_mode_only_touches_allowed_endpoints():
    source = VOICE_MODE_JS.read_text(encoding="utf-8")
    endpoints = set(re.findall(r"[\"'`](/api/[a-z_/]+)", source))
    assert endpoints <= {
        "/api/transcribe",
        "/api/message",
        "/api/speech/cancel",
        "/api/state",
        "/api/events",
    }


def test_voice_mode_declares_no_service_lifecycle_calls():
    source = VOICE_MODE_JS.read_text(encoding="utf-8").lower()
    for banned in ("shutdown", "/api/services", "/api/models", "systemctl"):
        assert banned not in source


def test_index_html_loads_voice_mode_after_app():
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert html.index('src="/app.js"') < html.index('src="/voice-mode.js"')


@pytest.fixture
def chat_client():
    from fastapi.testclient import TestClient

    return TestClient(chat_module.create_chat_app())


def test_voice_mode_js_is_served(chat_client):
    response = chat_client.get("/voice-mode.js")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "application/javascript"
    )
    body = response.text
    assert "VoiceCallController" in body
    assert "VOICE_TRANSITIONS_JSON" in body


def test_silent_turn_watchdog_falls_back_to_listening():
    """C6 degrade-path finding: voice_enabled is a user setting, not
    a health check. With the TTS service down, no playback event ever
    arrives and the call sat on "Thinking..." forever. The controller
    must arm a watchdog when a turn completes expecting speech, fall
    back to listening with a hint when it fires, and cancel it as
    soon as audio actually starts."""
    source = VOICE_MODE_JS.read_text(encoding="utf-8")

    assert "SPEECH_ARRIVAL_GRACE_MS" in source
    assert "armSpeechWatchdog()" in source
    assert "clearSpeechWatchdog()" in source

    # Armed only when speech is expected (voice enabled path).
    turn_body = source.split("onTurnComplete() {", 1)[1]
    turn_body = turn_body.split("\n  }", 1)[0]
    assert "this.armSpeechWatchdog();" in turn_body
    assert "if (!this.voiceEnabled)" in turn_body

    # Cancelled when playback actually starts, and late audio after
    # the fallback re-syncs the state machine instead of playing
    # silently in "listening".
    start_body = source.split("onSpeechStart(audio) {", 1)[1]
    start_body = start_body.split("\n  }", 1)[0]
    assert "this.clearSpeechWatchdog();" in start_body
    assert 'if (this.speechUnavailableHint && this.state === "listening")' in start_body

    # The hint reaches the status line.
    assert "speechUnavailableHint" in source
    assert "Voice output is unavailable" in source


def test_chat_transcript_photos_open_lightbox():
    """Live-test B4 finding: clicking a photo in the chat transcript did
    nothing - the lightbox only existed on the gallery page. The chat
    page must carry the lightbox element and transcript images must
    wire click/keyboard handlers that open it."""
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert 'id="lightbox"' in html
    assert 'id="lightbox-close"' in html

    source = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    body = source.split("function buildMessageImages(artifactIds)", 1)[1]
    body = body.split("\n}", 1)[0]
    assert "openChatLightbox(image)" in body
    assert 'addEventListener("keydown"' in body


def test_stop_speech_releases_the_player_loop():
    """Live-test C4 repro: after a barge-in, the next reply's speech
    attached but never played and the call stayed stuck on "Thinking...".
    A paused Audio never fires "ended", so stopCompanionSpeech must
    clear speechActiveChunk itself - otherwise playNextSpeechChunk
    returns early forever and every later chunk queues silently."""
    source = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    body = source.split("function stopCompanionSpeech()", 1)[1]
    body = body.split("\n}", 1)[0]
    assert "speechActiveChunk = null;" in body


def test_transcript_initial_scroll_is_instant():
    # Reopening a chat must land at the newest message: the forced
    # scroll-to-bottom has to bypass CSS smooth behavior, or the
    # animated jump fires near-top scroll events that load older
    # messages and strand the view above the newest content.
    source = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    assert 'transcript.style.scrollBehavior = "auto"' in source


def test_transcript_initial_settle_is_wired():
    # Reopening a chat must pin to the newest message even when late
    # layout growth or scroll restoration would strand the view: the
    # first render starts a settle window that re-pins to the bottom,
    # holds off the older-history trigger, and yields to real user
    # scrolling.
    source = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    assert 'window.history.scrollRestoration = "manual"' in source
    assert "beginInitialScrollSettle()" in source
    assert "cancelInitialSettle" in source
    assert "initialSettleActive" in source


def test_emotion_words_never_reach_speech():
    # The roleplay model emits emotion labels as asterisk stage
    # directions (*curious*, *teasing*); they are delivery cues and
    # must be stripped from TTS input while ordinary emphasis stays.
    from app.speech_text import prepare_text_for_speech

    leaked = (
        "*laughs* Oh, the usual suspects! *smirking playfully* "
        "I'm glad. *curious* What tools? *interested* *smiles* "
        "*teasing* *excited* *thoughtful*"
    )
    spoken = prepare_text_for_speech(leaked)
    for word in ("curious", "interested", "teasing", "excited", "thoughtful"):
        assert word not in spoken
    assert "usual suspects" in spoken
    assert prepare_text_for_speech("I *really* mean that.") == "I really mean that."


def test_transcribe_endpoint_gates_silence_before_whisper():
    # Whisper hallucinates words from near-silent clips (a click and
    # release on push-to-talk produced "You"), so the acoustic guard
    # must run before the model in the chat transcribe handler.
    from pathlib import Path

    source = (
        Path(__file__).resolve().parent.parent
        / "app" / "webapp" / "chat.py"
    ).read_text(encoding="utf-8")
    assert "has_speech_signal" in source


def test_laugh_emote_maps_to_laughing_instruct():
    from app.speech_text import has_laugh_emote, speech_emotion

    assert has_laugh_emote("*laughs* Oh, that was rich.")
    assert has_laugh_emote("Well *chuckles softly*, there you are.")
    assert not has_laugh_emote("I laughed so hard yesterday.")
    assert not has_laugh_emote("*smiles* warmly.")
    assert speech_emotion("*giggles* There you are.", "playful") == "laughing"
    assert speech_emotion("*smiles* There you are.", "playful") == "playful"
    assert speech_emotion("Plain sentence.", None) is None


def test_barge_in_detector_is_stricter_than_vad():
    # Barge-in fires during playback, so its gate must be stricter
    # than the utterance VAD's or residual speaker output would
    # trigger false interrupts.
    source = VOICE_MODE_JS.read_text(encoding="utf-8")

    def _const(name):
        block = re.search(
            rf"const {name} = Object\.freeze\((.*?)\);",
            source,
            flags=re.DOTALL,
        )
        assert block, f"{name} constant not found"
        return {
            m.group(1): float(m.group(2))
            for m in re.finditer(
                r"(\w+):\s*([0-9.]+)", block.group(1)
            )
        }

    barge = _const("BARGE_CONFIG")
    vad = _const("VAD_CONFIG")
    assert barge["floorMultiplier"] > vad["floorMultiplier"]
    assert barge["absoluteFloor"] > vad["absoluteFloor"]
    assert barge["startFrames"] > vad["startFrames"]
    assert barge["graceMs"] > 0


def test_barge_in_wired_into_speaking_state():
    source = VOICE_MODE_JS.read_text(encoding="utf-8")

    # The audio callback must feed the detector while speaking and
    # route a trigger through the same interrupt() path the call-bar
    # button uses (stop playback + server cancel + state change).
    assert "class BargeInDetector" in source
    callback = source[
        source.index("onaudioprocess"):source.index("handleUtterance(utterance)")
    ]
    assert 'self.state === "speaking"' in callback
    assert "self.barge.push(" in callback
    # The trigger hands the detector's pre-roll ring to interrupt()
    # so the first syllable survives (barge-in pre-roll).
    assert "self.interrupt(self.barge.takePreRoll())" in callback

    # Grace window re-arms on every playback start so AEC settles
    # before barge-in can fire, and disarms on interrupt so the
    # stopped playback tail cannot retrigger.
    speech_start = source[
        source.index("onSpeechStart(audio)"):source.index("// Manual interrupt")
    ]
    assert "this.barge.reset()" in speech_start
    assert "this.speakingSinceMs = performance.now()" in speech_start
    interrupt = source[
        source.index("interrupt(preRollFrames) {"):source.index("toggleMute()")
    ]
    assert "this.barge.reset()" in interrupt


def test_unmapped_emotion_falls_back_to_brisk_delivery():
    # Ava's unguided tempo measured ~146 wpm and listeners read it
    # as slow; unmapped/emotionless turns must use the brisk instruct,
    # while mapped emotions keep their own delivery.
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "qwen_tts_service",
        Path(__file__).resolve().parent.parent
        / "services"
        / "qwen_tts_service.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.DEFAULT_DELIVERY_EMOTION == "brisk"
    assert "brisk" in module.EMOTION_INSTRUCT_MAP
    assert module.EMOTION_INSTRUCT_MAP["laughing"] != (
        module.EMOTION_INSTRUCT_MAP["brisk"]
    )
    # The synthesis path must actually default the lookup. Since the
    # TTS service split, the synthesis code lives in tts_runtime.py.
    runtime_src = (
        Path(__file__).resolve().parent.parent
        / "services"
        / "tts_runtime.py"
    ).read_text(encoding="utf-8")
    assert "or EMOTION_INSTRUCT_MAP[DEFAULT_DELIVERY_EMOTION]" in runtime_src


def test_barge_in_preroll_preserves_first_syllable():
    """The detector's run-in frames are user speech by construction
    (residual playback sits below its gate), so they must flow into
    the interrupted utterance instead of being discarded."""
    source = VOICE_MODE_JS.read_text(encoding="utf-8")

    # Detector keeps a recent-frame ring (gate-crossing run plus the
    # sub-gate onset ramp ahead of it) and hands it over once.
    assert "this.recentFrames.push(frame)" in source
    assert "takePreRoll()" in source
    assert "preRollFrames: 3" in source

    # Trigger path passes the ring into interrupt().
    assert "self.interrupt(self.barge.takePreRoll())" in source

    # interrupt() seeds the VAD after reaching listening, and the VAD
    # accepts a seeded utterance head.
    interrupt_body = source.split("interrupt(preRollFrames)", 1)[1]
    interrupt_body = interrupt_body.split("\n  toggleMute", 1)[0]
    assert "this.vad.seed(runFrames" in interrupt_body
    assert "seed(frames, frameMs)" in source

    # Seeding order: transitions happen before the seed so the VAD
    # starts its endpoint timer from listening state.
    assert interrupt_body.index('transition("listening")') < interrupt_body.index(
        "this.vad.seed("
    )


def test_call_state_follows_real_playback_not_element_creation():
    """Live-test finding: the speech hook fired on trackSpeechAudio,
    which also runs for transcript play buttons that never play. A
    rendered reply with an attached artifact pinned the call in
    "speaking" forever (status bar stuck, no audio). The hook must
    wait for the element's actual start event."""
    source = VOICE_MODE_JS.read_text(encoding="utf-8")

    hook_body = source.split("installSpeechHook()", 1)[1]
    assert "onSpeechTracked(audio)" in hook_body
    # The state transition is gated on the element actually playing.
    tracked_body = source.split("onSpeechTracked(audio)", 1)[1]
    assert 'addEventListener("playing"' in tracked_body
    assert "onSpeechStart(audio)" in tracked_body


def test_silence_hallucinations_are_dropped_before_submitting():
    """Live-test finding: during the C5 typing test the call produced
    a user turn reading "Thank you. Bye. Bye." with no user speech -
    Whisper's stock hallucination over non-speech audio. The
    controller must drop known sign-off phrases before submitting,
    and they must not count as echo (they share no words with the
    spoken line, so the echo guard cannot catch them)."""
    source = VOICE_MODE_JS.read_text(encoding="utf-8")

    assert "SILENCE_HALLUCINATIONS" in source
    assert "thank you bye bye" in source
    assert "isSilenceHallucination(text)" in source
    utterance_body = source.split("handleUtterance(frames)", 1)[1]
    # Dropped before the turn is submitted, alongside the echo guard.
    assert utterance_body.index("isSilenceHallucination(") < utterance_body.index(
        "this.turnPending = true"
    )


def test_echo_guard_rejects_self_heard_turns():
    """Live-test finding (checklist C2-C4): on speakers, the companion's
    own playback crosses the barge gate and gets transcribed back as a
    user turn, which the model then answers. The controller must compare
    each transcribed utterance against the line it just spoke and drop
    the match instead of submitting it."""
    source = VOICE_MODE_JS.read_text(encoding="utf-8")

    assert "looksLikeEcho(text)" in source
    assert "this.noteEcho()" in source
    # The guard runs in handleUtterance after transcription succeeds
    # and before any turn is submitted.
    utterance_body = source.split("handleUtterance(frames)", 1)[1]
    assert utterance_body.index("looksLikeEcho(") < utterance_body.index(
        "this.turnPending = true"
    )
    # The comparison baseline is the reply text returned by the turn.
    assert "lastSpokenText" in source
    assert "response_text" in source


def test_echo_guard_requires_contiguous_run():
    """Live-test C2 finding: the original guard counted scattered word
    overlap, so on-topic replies sharing words with her line (talking
    about hugs -> 'send me one anyway') were dropped as echo and the
    call stopped recognizing speech. Echo must be a contiguous run of
    her words, not scattered overlap."""
    source = (WEB_DIR / "voice-mode.js").read_text(encoding="utf-8")
    body = source.split("looksLikeEcho(text) {", 1)[1]
    body = body.split("\n  }", 1)[0]
    # Contiguous-run detection, not a Set membership count.
    assert "bestRun" in body
    assert "minRun" in body
    assert "new Set(norm(spoken))" not in body
    # Genuine passes decay the counter so the hint needs repeated echo.
    assert "this.echoCount = 0;" in source


def test_echo_hint_surfaces_headphones_guidance():
    """Repeated echo detections must surface a one-time headphones
    hint in the call status line (user-chosen mitigation path)."""
    source = VOICE_MODE_JS.read_text(encoding="utf-8")

    assert "echoHint" in source
    assert "headphones" in source.lower()
    # The hint renders through the call status line, behind errors.
    bar_body = source.split("function updateVoiceCallBar", 1)[1]
    assert "controller.echoHint" in bar_body


def test_barge_gate_hardened_after_live_test():
    """The original 4x/0.012/4-frame gate let speaker output at the
    end of a line self-interrupt on the Dell. The hardened values are
    the recorded fix; this pins them so a future retune is deliberate."""
    source = VOICE_MODE_JS.read_text(encoding="utf-8")
    block = re.search(
        r"const BARGE_CONFIG = Object\.freeze\((.*?)\);",
        source,
        flags=re.DOTALL,
    )
    assert block
    values = {
        m.group(1): float(m.group(2))
        for m in re.finditer(r"(\w+):\s*([0-9.]+)", block.group(1))
    }
    assert values["floorMultiplier"] >= 6
    assert values["absoluteFloor"] >= 0.02
    assert values["startFrames"] >= 5
    assert values["graceMs"] >= 900


def test_thinking_row_pins_transcript_to_bottom():
    # Punch #27: the thinking row appeared below the fold (its height
    # exceeded the near-bottom threshold), so the non-forced follow
    # no-oped and the arriving reply was stranded off-screen too.
    # Showing the thinking indicator must pin the transcript to the
    # bottom with a forced scroll.
    source = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    start = source.index("function setThinking(enabled) {")
    end = source.index("\n}", start)
    body = source[start:end]

    assert "scrollTranscript({ force: true });" in body


def test_voice_toggle_gates_delivery_not_generation():
    # Punch #31: toggling voice off used to skip TTS entirely, so
    # messages sent while muted could never gain audio. The controller
    # must still synthesize + retain (deliver=False) and suppress
    # delivery instead.
    source = (Path(__file__).resolve().parents[1] / "app" / "output.py").read_text(
        encoding="utf-8"
    )

    assert "deliver=enabled" in source
    assert "if not enabled:\n            return False" not in source


def test_send_follows_transcript_to_bottom_for_reply():
    # Punch #27: the sync that lands the reply must follow to the
    # bottom even when the shrink-then-append dance leaves the view
    # just outside the near-bottom threshold. A send arms the follow
    # flag; a real user scroll cancels it.
    source = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    assert "let followNextSync = false;" in source
    assert "isTranscriptNearBottom() || followNextSync" in source
    assert "followNextSync = false;" in source

    settle = source[
        source.index("function cancelInitialSettle()"):
        source.index("function beginInitialScrollSettle()")
    ]
    assert "followNextSync = false;" in settle

    # Punch #30 removed the push-to-talk auto-send, so only the text
    # send site arms the follow flag in app.js now.
    assert source.count("followNextSync = true;") == 1


def test_speech_playback_single_active_and_gated():
    # Punches #32/#34: one playback at a time, replay obeys the voice
    # toggle and volume slider, the slider live-scales in-flight audio,
    # and polls must not rebuild the speech control of the same
    # artifact (that orphaned the playing element, reverting pause to
    # ▶ and letting one take loop over itself).
    source = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    assert "function stopOtherSpeechExcept(keep, keepSpeechQueue = false)" in source
    assert "stopOtherSpeechExcept(audio);" in source
    assert "stopOtherSpeechExcept(take);" in source

    control = source[
        source.index("function buildSpeechControl("):
        source.index("function applyEntrySpeech(")
    ]
    assert "if (!voiceToggle.checked)" in control
    assert "audio.volume = Math.min" in control
    assert "wrap.dataset.artifactId = String(artifactId);" in control

    # Backlog item 8: every retained-speech control carries a download
    # anchor to the stored WAV with a companion+message filename.
    assert 'download.className = "speech-download"' in control
    assert 'download.download = speechDownloadFilename(messageId);' in control
    assert "/api/speech?artifact_id=" in control

    filename = source[
        source.index("function speechDownloadFilename("):
        source.index("function buildSpeechControl(")
    ]
    assert '.wav"' in filename
    assert "companionName" in filename

    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert 'id="icon-download"' in html

    apply = source[
        source.index("function applyEntrySpeech("):
        source.index("function applyEntryImages(")
    ]
    assert "existing.dataset.artifactId === String(entry.speech)" in apply

    assert source.count('volumeSlider.addEventListener(\n  "input"') == 1
    slider = source[source.index('volumeSlider.addEventListener(\n  "input"'):]
    slider = slider[: slider.index("volumeSlider.addEventListener(\n  \"change\"")]
    assert "audio.volume = volume;" in slider
    assert "speechActiveChunk.volume = volume;" in slider


def test_volume_slider_drag_survives_polls():
    # The state poll writes the server volume into the slider; mid-drag
    # that write yanked the thumb back to the last committed value.
    # Poll writes must skip while the slider is being interacted with.
    source = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    assert "let volumeSliderActive = false;" in source
    assert source.count("if (!volumeSliderActive) {") == 2
    assert 'volumeSlider.addEventListener("pointerdown"' in source
    assert 'volumeSlider.addEventListener("change"' in source


def test_mic_denial_shows_plain_language():
    # Punch #29: a blocked microphone used to surface the raw platform
    # string ("The request is not allowed by the user agent...").
    # NotAllowedError/SecurityError must map to plain copy naming the
    # next step; other errors keep their message fallback.
    source = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    assert 'error.name === "NotAllowedError"' in source
    assert "Microphone access was blocked." in source
    assert "site settings" in source

    # The error banner renders below the composer, so the copy must
    # point at the text box as "above".
    assert "type your message above." in source
    assert "type your message below." not in source

    voice = (WEB_DIR / "voice-mode.js").read_text(encoding="utf-8")
    assert "continue in text above." in voice
    assert "continue in text below." not in voice


def test_push_to_talk_drafts_into_composer():
    # Punch #30 (decision: default behavior, no setting): the
    # transcription must land in the composer as an editable draft
    # instead of auto-sending, so imperfect transcription gets a
    # correction pass. The voice call remains the hands-free path.
    source = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    assert "function insertComposerDraft(text)" in source
    assert "insertComposerDraft(text);" in source

    stop = source[
        source.index("async function stopMicrophoneRecording()"):
        source.index("microphoneButton.addEventListener(")
    ]
    assert "/api/message" not in stop
    assert "addTemporaryUserMessage(text)" not in stop
    assert "drafted = true;" in stop
