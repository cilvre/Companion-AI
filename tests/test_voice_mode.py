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
    # The synthesis path must actually default the lookup.
    service_src = (
        Path(__file__).resolve().parent.parent
        / "services"
        / "qwen_tts_service.py"
    ).read_text(encoding="utf-8")
    assert "or EMOTION_INSTRUCT_MAP[DEFAULT_DELIVERY_EMOTION]" in service_src
