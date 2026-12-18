import http.client
import json
from pathlib import Path
from types import SimpleNamespace
from threading import Thread

import pytest

import app.web_server as web_server
from app.image_generation.artifacts import ImageProvenance
from app.image_generation.gallery import CompanionGallery
from app.interaction import CompanionTurn
from app.output import CompanionAudioOutput
from app.session import TranscriptEntry


class FakeSession:
    def __init__(self):
        self.entries = []
        self.next_id = 1
        self._older_available = False

    def _append(
        self,
        *,
        role,
        text,
        source,
        kind,
    ):
        entry = TranscriptEntry(
            id=self.next_id,
            role=role,
            text=text,
            turn_source=source,
            kind=kind,
        )

        self.next_id += 1
        self.entries.append(entry)

    def submit(
        self,
        text,
        *,
        source="text",
        image=None,
    ):
        response = f"Reply to {text}"

        self._append(
            role="user",
            text=text,
            source=source,
            kind="conversation",
        )

        self._append(
            role="companion",
            text=response,
            source=source,
            kind="conversation",
        )

        return CompanionTurn(
            user_text=text,
            response_text=response,
            source=source,
            kind="conversation",
        )

    def entries_after(self, entry_id):
        return tuple(
            entry
            for entry in self.entries
            if entry.id > entry_id
        )

    @property
    def older_available(self):
        return self._older_available

    def older_messages(
        self,
        before_message_id,
        *,
        limit=100,
    ):
        return (), False


# The stdlib chat server was deleted; the shared chat_support adapter
# (uvicorn-backed) provides the socket surface this suite expects.
from tests.chat_support import make_chat_server
import re


@pytest.fixture
def web_app(
    monkeypatch,
    tmp_path,
):
    avatar = tmp_path / "default.png"
    avatar.write_bytes(b"avatar-bytes")

    def fake_avatar_for(state=None):
        # Mirrors CompanionProfile.avatar_for: an uploaded portrait in
        # the data directory overrides the definition's default.
        from app.portrait import find_portrait

        portrait = find_portrait(tmp_path / "companion-data")
        return portrait or avatar

    profile = SimpleNamespace(
        id="rowan",
        display_name="Rowan",
        data_dir=tmp_path / "companion-data",
        avatar_for=fake_avatar_for,
    )

    fake_session = FakeSession()

    audio_output = CompanionAudioOutput(
        voice_enabled=True,
        volume=0.8,
    )

    spoken = []

    monkeypatch.setattr(
        web_server,
        "ACTIVE_COMPANION",
        profile,
    )

    monkeypatch.setattr(
        web_server,
        "ACTIVE_SESSION",
        fake_session,
    )

    monkeypatch.setattr(
        web_server,
        "AUDIO_OUTPUT",
        audio_output,
    )

    monkeypatch.setattr(
        web_server,
        "_start_speech_background",
        lambda text, presentation=None, emotion=None, message_id=None: spoken.append(text),
    )

    monkeypatch.setattr(
        web_server,
        "RUNTIME_STATE",
        web_server.CompanionRuntimeState(),
    )

    server = make_chat_server()

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )
    thread.start()

    yield (
        server,
        fake_session,
        audio_output,
        spoken,
    )

    server.shutdown()
    server.server_close()
    thread.join(timeout=2)


def request(
    server,
    method,
    path,
    payload=None,
):
    connection = http.client.HTTPConnection(
        "127.0.0.1",
        server.server_port,
        timeout=2,
    )

    body = None
    headers = {}

    if payload is not None:
        body = json.dumps(payload)
        headers["Content-Type"] = (
            "application/json"
        )

    connection.request(
        method,
        path,
        body=body,
        headers=headers,
    )

    response = connection.getresponse()
    content = response.read()

    connection.close()

    return (
        response.status,
        response.getheader(
            "Content-Type"
        ),
        content,
    )


def raw_request(
    server,
    method,
    path,
    body=b"",
    content_type="application/octet-stream",
):
    connection = http.client.HTTPConnection(
        "127.0.0.1",
        server.server_port,
        timeout=2,
    )

    connection.request(
        method,
        path,
        body=body,
        headers={"Content-Type": content_type},
    )

    response = connection.getresponse()
    content = response.read()
    connection.close()

    return (
        response.status,
        response.getheader("Content-Type"),
        content,
    )


def json_request(
    server,
    method,
    path,
    payload=None,
):
    status, content_type, content = request(
        server,
        method,
        path,
        payload,
    )

    assert content_type.startswith(
        "application/json"
    )

    return (
        status,
        json.loads(
            content.decode("utf-8")
        ),
    )


def test_state_exposes_active_companion(
    web_app,
):
    server, _, _, _ = web_app

    status, payload = json_request(
        server,
        "GET",
        "/api/state",
    )

    assert status == 200
    assert payload["online"] is True
    assert payload["status"] == "ready"

    assert payload["companion"] == {
        "id": "rowan",
        "display_name": "Rowan",
        "avatar_url": "/api/avatar",
        # T6: mood-keyed portrait variants; no tagged reply yet.
        "emotion": None,
    }

    # Milestone 8 #33: the server-side pipewire fallback banner was
    # removed as dead UI - browser playback claims every speech chunk,
    # so fallback_active could never become true in the web process.
    assert payload["audio"] == {
        "voice_enabled": True,
        "volume": 0.8,
    }


def test_avatar_endpoint_serves_profile_asset(
    web_app,
):
    server, _, _, _ = web_app

    status, _, content = request(
        server,
        "GET",
        "/api/avatar",
    )

    assert status == 200
    assert content == b"avatar-bytes"


def test_message_uses_shared_session_and_schedules_tts(
    web_app,
):
    (
        server,
        fake_session,
        _,
        spoken,
    ) = web_app

    status, payload = json_request(
        server,
        "POST",
        "/api/message",
        {
            "text": "Hello Rowan",
        },
    )

    assert status == 200

    assert payload["turn"] == {
        "user_text": "Hello Rowan",
        "response_text": (
            "Reply to Hello Rowan"
        ),
        "source": "text",
        "kind": "conversation",
        "emotion": None,
        "photo_requests": [],
    }

    assert len(fake_session.entries) == 2

    assert spoken == [
        "Reply to Hello Rowan"
    ]


def test_transcript_supports_incremental_reads(
    web_app,
):
    server, fake_session, _, _ = web_app

    fake_session.submit(
        "First",
        source="voice",
    )

    fake_session.submit(
        "Second",
        source="text",
    )

    status, payload = json_request(
        server,
        "GET",
        "/api/transcript?after=2",
    )

    assert status == 200

    assert [
        entry["id"]
        for entry in payload["entries"]
    ] == [
        3,
        4,
    ]


def test_audio_settings_are_independent(
    web_app,
):
    server, _, audio_output, _ = web_app

    status, payload = json_request(
        server,
        "POST",
        "/api/audio",
        {
            "voice_enabled": False,
            "volume": 0.35,
        },
    )

    assert status == 200

    assert payload["audio"] == {
        "voice_enabled": False,
        "volume": 0.35,
    }

    state = audio_output.state()

    assert state.voice_enabled is False
    assert state.volume == 0.35


def test_invalid_audio_update_is_atomic(
    web_app,
):
    server, _, audio_output, _ = web_app

    status, _ = json_request(
        server,
        "POST",
        "/api/audio",
        {
            "voice_enabled": False,
            "volume": 2.0,
        },
    )

    assert status == 400

    state = audio_output.state()

    assert state.voice_enabled is True
    assert state.volume == 0.8


def test_blank_message_is_rejected(
    web_app,
):
    server, fake_session, _, _ = web_app

    status, payload = json_request(
        server,
        "POST",
        "/api/message",
        {
            "text": "   ",
        },
    )

    assert status == 400
    assert "error" in payload
    assert fake_session.entries == []


def test_root_serves_companion_interface(
    web_app,
):
    server, _, _, _ = web_app

    status, content_type, content = request(
        server,
        "GET",
        "/",
    )

    assert status == 200
    assert content_type.startswith(
        "text/html"
    )

    html = content.decode("utf-8")

    assert "Companion AI" in html
    assert "Voice output" in html
    assert "Microphone" in html


def test_transcribe_endpoint_returns_recognized_text(
    web_app,
    monkeypatch,
):
    server, _, _, _ = web_app

    seen = []

    def fake_transcribe(path):
        path = Path(path)

        seen.append(
            (
                path.exists(),
                path.read_bytes(),
            )
        )

        return "Hello from microphone"

    monkeypatch.setattr(
        web_server,
        "transcribe_audio",
        fake_transcribe,
    )

    monkeypatch.setattr(
        web_server,
        "has_speech_signal",
        lambda path: True,
    )

    wav = (
        b"RIFF"
        + b"\x00\x00\x00\x00"
        + b"WAVE"
        + b"fake-audio"
    )

    connection = http.client.HTTPConnection(
        "127.0.0.1",
        server.server_port,
        timeout=2,
    )

    connection.request(
        "POST",
        "/api/transcribe",
        body=wav,
        headers={
            "Content-Type": "audio/wav",
        },
    )

    response = connection.getresponse()
    content = response.read()
    connection.close()

    assert response.status == 200

    assert json.loads(
        content.decode("utf-8")
    ) == {
        "text": "Hello from microphone",
    }

    assert seen == [
        (
            True,
            wav,
        )
    ]


def test_transcribe_endpoint_rejects_non_wav(
    web_app,
):
    server, _, _, _ = web_app

    connection = http.client.HTTPConnection(
        "127.0.0.1",
        server.server_port,
        timeout=2,
    )

    connection.request(
        "POST",
        "/api/transcribe",
        body=b"not-a-wave-file",
        headers={
            "Content-Type": "audio/wav",
        },
    )

    response = connection.getresponse()
    content = response.read()
    connection.close()

    assert response.status == 400

    payload = json.loads(
        content.decode("utf-8")
    )

    assert "WAV" in payload["error"]


def test_voice_message_uses_voice_source(
    web_app,
):
    server, fake_session, _, _ = web_app

    status, payload = json_request(
        server,
        "POST",
        "/api/message",
        {
            "text": "Spoken message",
            "source": "voice",
        },
    )

    assert status == 200

    assert payload["turn"]["source"] == "voice"

    assert fake_session.entries[0].turn_source == (
        "voice"
    )

    assert fake_session.entries[1].turn_source == (
        "voice"
    )


def test_message_rejects_unknown_source(
    web_app,
):
    server, fake_session, _, _ = web_app

    status, payload = json_request(
        server,
        "POST",
        "/api/message",
        {
            "text": "Hello",
            "source": "telepathy",
        },
    )

    assert status == 400
    assert "source" in payload["error"]
    assert fake_session.entries == []


def test_settings_page_exposes_microphone_controls(
    web_app,
):
    server, _, _, _ = web_app

    status, content_type, content = request(
        server,
        "GET",
        "/settings",
    )

    assert status == 200

    assert content_type.startswith(
        "text/html"
    )

    html = content.decode("utf-8")

    assert "Microphone device" in html
    assert "Click to start / stop" in html
    assert "Push to talk" in html
    assert "Detect microphones" in html
    assert "/settings.js" in html


def test_settings_javascript_is_served(
    web_app,
):
    server, _, _, _ = web_app

    status, content_type, content = request(
        server,
        "GET",
        "/settings.js",
    )

    assert status == 200

    assert content_type.startswith(
        "application/javascript"
    )

    javascript = content.decode("utf-8")

    assert "enumerateDevices" in javascript
    assert "getUserMedia" in javascript
    assert "/api/settings" in javascript


def test_active_settings_page_excludes_preflight_infrastructure(
    web_app,
):
    server, _, _, _ = web_app

    status, content_type, content = request(
        server,
        "GET",
        "/settings",
    )

    assert status == 200

    assert content_type.startswith(
        "text/html"
    )

    html = content.decode(
        "utf-8"
    )

    assert "Creator model" not in html
    assert "Chat model" not in html
    assert "Refresh models" not in html
    assert "Save model settings" not in html

    assert "Microphone device" in html
    assert "Saved memories" in html

    # Punch #38: the PipeWire output-device card described the dead
    # server-side playback path; browser playback makes it meaningless
    # in the web app, so it must stay gone.
    assert "Voice output" not in html
    assert "output_device_id" not in html

    # Punch #37: the menu-level startup preference made the settings
    # page's companion-startup form dead weight; it must stay gone.
    assert "Companion startup" not in html
    assert "startup_companion_mode" not in html


def test_active_settings_javascript_excludes_preflight_model_controls(
    web_app,
):
    server, _, _, _ = web_app

    status, content_type, content = request(
        server,
        "GET",
        "/settings.js",
    )

    assert status == 200

    assert content_type.startswith(
        "application/javascript"
    )

    javascript = content.decode(
        "utf-8"
    )

    assert "/api/models" not in javascript
    assert "creator_model" not in javascript
    assert "chat_model" not in javascript

    assert "/api/memory/pending" in javascript
    assert "microphone_mode" in javascript
    # Punch #38: the output-device picker drove the dead server-side
    # playback path; settings.js must no longer reference it.
    assert "output_device_id" not in javascript
    assert "output-settings-form" not in javascript

    # Punch #37: the dead startup control's wiring is gone with it.
    assert "startup_companion_mode" not in javascript


def test_active_companion_server_does_not_expose_preflight_discovery(
    web_app,
):
    server, _, _, _ = web_app

    for path in (
        "/api/models",
        "/api/speech/providers",
    ):
        status, _content_type, _content = request(
            server,
            "GET",
            path,
        )

        assert status == 404


class ScrollbackFakeSession(FakeSession):
    """Fake session exposing a bounded restore plus older history."""

    def __init__(self):
        super().__init__()

        self._older_available = True
        self.older_calls = []
        self.newer_calls = []
        self.jump_calls = []

    def older_messages(
        self,
        before_message_id,
        *,
        limit=100,
    ):
        self.older_calls.append(
            (before_message_id, limit)
        )

        if before_message_id != "known-anchor":
            raise ValueError(
                "Scrollback anchor message does "
                "not exist."
            )

        if limit < 1 or limit > 200:
            raise ValueError(
                "limit must be an integer between "
                "1 and 200"
            )

        return (
            (
                {
                    "message_id": "older-2",
                    "exchange_id": "older-exchange",
                    "role": "user",
                    "text": "Older question",
                    "turn_source": "text",
                    "kind": "conversation",
                    "created_at": (
                        "2026-10-25T10:00:00+00:00"
                    ),
                },
                {
                    "message_id": "older-1",
                    "exchange_id": "older-exchange",
                    "role": "companion",
                    "text": "Older reply",
                    "turn_source": "text",
                    "kind": "conversation",
                    "created_at": (
                        "2026-10-25T10:00:05+00:00"
                    ),
                },
            ),
            True,
        )

    def newer_messages(
        self,
        after_message_id,
        *,
        limit=100,
    ):
        self.newer_calls.append(
            (after_message_id, limit)
        )

        if after_message_id != "known-anchor":
            raise ValueError(
                "Scrollback anchor message does "
                "not exist."
            )

        return (
            (
                {
                    "message_id": "newer-1",
                    "exchange_id": "newer-exchange",
                    "role": "user",
                    "text": "Newer question",
                    "turn_source": "text",
                    "kind": "conversation",
                    "created_at": (
                        "2026-10-26T10:00:00+00:00"
                    ),
                },
            ),
            False,
        )

    def available_dates(self):
        return ("2026-10-25", "2026-10-26")

    def jump_to_time(
        self,
        target,
        *,
        limit=100,
    ):
        self.jump_calls.append(
            (target, limit)
        )

        if target.year == 1999:
            return (), False, False

        return (
            (
                {
                    "message_id": "jump-1",
                    "exchange_id": "jump-exchange",
                    "role": "user",
                    "text": "Jumped question",
                    "turn_source": "text",
                    "kind": "conversation",
                    "created_at": (
                        "2026-10-25T10:00:00+00:00"
                    ),
                },
                {
                    "message_id": "jump-2",
                    "exchange_id": "jump-exchange",
                    "role": "companion",
                    "text": "Jumped reply",
                    "turn_source": "text",
                    "kind": "conversation",
                    "created_at": (
                        "2026-10-25T10:00:05+00:00"
                    ),
                },
            ),
            True,
            True,
        )


def test_transcript_poll_reports_older_availability(
    web_app,
    monkeypatch,
):
    server, _, _, _ = web_app

    monkeypatch.setattr(
        web_server,
        "ACTIVE_SESSION",
        ScrollbackFakeSession(),
    )

    status, payload = json_request(
        server,
        "GET",
        "/api/transcript?after=0",
    )

    assert status == 200
    assert payload["older_available"] is True


def test_transcript_older_window_returns_entries(
    web_app,
    monkeypatch,
):
    server, _, _, _ = web_app

    fake = ScrollbackFakeSession()

    monkeypatch.setattr(
        web_server,
        "ACTIVE_SESSION",
        fake,
    )

    status, payload = json_request(
        server,
        "GET",
        "/api/transcript"
        + "?before_message=known-anchor&limit=50",
    )

    assert status == 200
    assert payload["has_more"] is True
    assert [
        entry["message_id"]
        for entry in payload["entries"]
    ] == ["older-2", "older-1"]
    assert fake.older_calls == [("known-anchor", 50)]


def test_transcript_older_unknown_anchor_is_400(
    web_app,
    monkeypatch,
):
    server, _, _, _ = web_app

    monkeypatch.setattr(
        web_server,
        "ACTIVE_SESSION",
        ScrollbackFakeSession(),
    )

    status, payload = json_request(
        server,
        "GET",
        "/api/transcript"
        + "?before_message=unknown-anchor",
    )

    assert status == 400
    assert "does" in payload["error"]


def test_transcript_newer_window_returns_entries(
    web_app,
    monkeypatch,
):
    server, _, _, _ = web_app

    fake = ScrollbackFakeSession()

    monkeypatch.setattr(
        web_server,
        "ACTIVE_SESSION",
        fake,
    )

    status, payload = json_request(
        server,
        "GET",
        "/api/transcript"
        + "?after_message=known-anchor&limit=50",
    )

    assert status == 200
    assert payload["has_more"] is False
    assert [
        entry["message_id"]
        for entry in payload["entries"]
    ] == ["newer-1"]
    assert fake.newer_calls == [("known-anchor", 50)]


def test_transcript_jump_returns_window_and_flags(
    web_app,
    monkeypatch,
):
    server, _, _, _ = web_app

    fake = ScrollbackFakeSession()

    monkeypatch.setattr(
        web_server,
        "ACTIVE_SESSION",
        fake,
    )

    status, payload = json_request(
        server,
        "GET",
        "/api/transcript/jump"
        + "?date=2026-10-25&limit=10",
    )

    assert status == 200
    assert payload["has_older"] is True
    assert payload["has_newer"] is True
    assert [
        entry["message_id"]
        for entry in payload["entries"]
    ] == ["jump-1", "jump-2"]

    assert len(fake.jump_calls) == 1

    target, limit = fake.jump_calls[0]

    assert limit == 10
    assert target.year == 2026
    assert target.month == 10
    assert target.day == 25
    assert target.hour == 0


def test_transcript_jump_empty_window_is_valid(
    web_app,
    monkeypatch,
):
    server, _, _, _ = web_app

    fake = ScrollbackFakeSession()

    monkeypatch.setattr(
        web_server,
        "ACTIVE_SESSION",
        fake,
    )

    status, payload = json_request(
        server,
        "GET",
        "/api/transcript/jump"
        + "?date=1999-01-01",
    )

    assert status == 200
    assert payload["entries"] == []
    assert payload["has_older"] is False
    assert payload["has_newer"] is False


def test_transcript_jump_rejects_malformed_date(
    web_app,
    monkeypatch,
):
    server, _, _, _ = web_app

    monkeypatch.setattr(
        web_server,
        "ACTIVE_SESSION",
        ScrollbackFakeSession(),
    )

    status, payload = json_request(
        server,
        "GET",
        "/api/transcript/jump"
        + "?date=not-a-date",
    )

    assert status == 400
    assert "YYYY-MM-DD" in payload["error"]


def test_transcript_jump_requires_date(
    web_app,
    monkeypatch,
):
    server, _, _, _ = web_app

    monkeypatch.setattr(
        web_server,
        "ACTIVE_SESSION",
        ScrollbackFakeSession(),
    )

    status, payload = json_request(
        server,
        "GET",
        "/api/transcript/jump",
    )

    assert status == 400


def test_transcript_dates_returns_available_days(
    web_app,
    monkeypatch,
):
    server, _, _, _ = web_app

    monkeypatch.setattr(
        web_server,
        "ACTIVE_SESSION",
        ScrollbackFakeSession(),
    )

    status, payload = json_request(
        server,
        "GET",
        "/api/transcript/dates",
    )

    assert status == 200
    assert payload["dates"] == ["2026-10-25", "2026-10-26"]


def test_dead_audio_status_fallback_ui_is_removed():
    web_dir = Path(__file__).parent.parent / "web"

    html = (web_dir / "index.html").read_text(
        encoding="utf-8"
    )
    javascript = (web_dir / "app.js").read_text(
        encoding="utf-8"
    )

    # The fallback banner could never appear: browser playback claims
    # every speech chunk, so the server-side pipewire fallback state
    # it displayed was unreachable. It must not return.
    assert 'id="audio-status"' not in html
    assert "updateAudioPlaybackPresentation" not in javascript
    assert "fallback_active" not in javascript


def test_history_jump_ui_is_wired():
    web_dir = Path(__file__).parent.parent / "web"

    html = (web_dir / "index.html").read_text(
        encoding="utf-8"
    )
    javascript = (web_dir / "app.js").read_text(
        encoding="utf-8"
    )
    css = (web_dir / "styles.css").read_text(
        encoding="utf-8"
    )

    # The date jump control is a custom month-grid calendar popover
    # (a native date input cannot highlight which days have data).
    assert 'id="history-cal-button"' in html
    assert 'id="history-calendar"' in html
    assert 'id="history-cal-grid"' in html
    assert 'id="history-newer"' in html
    assert 'id="history-latest"' in html
    assert 'id="history-date"' not in html
    assert ".history-nav" in css
    assert ".history-cal-day--available" in css

    # The jump flow calls the jump endpoint, pages forward with the
    # newer anchor, and can return to the live conversation.
    assert "/api/transcript/jump" in javascript
    assert "/api/transcript/dates" in javascript
    assert "after_message=" in javascript
    assert "jumpToHistoryDate" in javascript
    assert "loadHistoryDates" in javascript
    assert "renderHistoryCalendar" in javascript
    assert "loadNewerMessages" in javascript
    assert "resetHistoryView" in javascript

    # A history window is frozen: live sync must not append into it,
    # and sending a message exits it.
    assert "if (historyViewing)" in javascript


def test_message_timestamps_are_displayed():
    web_dir = Path(__file__).parent.parent / "web"
    javascript = (web_dir / "app.js").read_text(encoding="utf-8")
    css = (web_dir / "styles.css").read_text(encoding="utf-8")

    # Each message row shows a muted time beside the name (with the
    # date once the message predates today) and the full stamp on
    # hover, built from the entry's durable created_at.
    assert "formatMessageTime" in javascript
    assert "formatMessageTimestamp" in javascript
    assert "message-time" in javascript
    assert "entry.created_at" in javascript
    assert ".message-time" in css


def test_conversation_panel_grid_rows_match_children():
    # The panel grid must keep one row track per direct child. When #28
    # added history-nav the panel still declared three rows for four
    # children, so the transcript fell into an auto row and the nav
    # collapsed behind the message boxes in chats with real history.
    web_dir = Path(__file__).parent.parent / "web"
    html = (web_dir / "index.html").read_text(encoding="utf-8")
    css = (web_dir / "styles.css").read_text(encoding="utf-8")

    panel = html.split('class="conversation-panel"', 1)[1].split(
        "</section>", 1
    )[0]
    # Direct children: header, history-nav, transcript, composer-area.
    depth = 0
    children = 0
    for match in re.finditer(r"<(/?)(header|div|form|nav|section|main)\b", panel):
        if match.group(1):
            depth -= 1
        else:
            if depth == 0:
                children += 1
            depth += 1
    assert children == 4, f"panel child count changed: {children}"

    rows = re.search(
        r"\.conversation-panel\s*\{[^}]*grid-template-rows:\s*([^;]+);",
        css,
    )
    assert rows is not None, "conversation-panel grid-template-rows missing"
    tracks = [line.strip() for line in rows.group(1).splitlines() if line.strip()]
    assert len(tracks) == children, (
        f"grid rows ({len(tracks)}) no longer match panel children ({children})"
    )


def test_transcript_older_invalid_limit_is_400(
    web_app,
    monkeypatch,
):
    server, _, _, _ = web_app

    monkeypatch.setattr(
        web_server,
        "ACTIVE_SESSION",
        ScrollbackFakeSession(),
    )

    status, payload = json_request(
        server,
        "GET",
        "/api/transcript"
        + "?before_message=known-anchor&limit=0",
    )

    assert status == 400

    status, payload = json_request(
        server,
        "GET",
        "/api/transcript"
        + "?before_message=known-anchor&limit=abc",
    )

    assert status == 400
    assert "limit" in payload["error"]


PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def png_test_bytes():
    return PNG_MAGIC + b"fake-payload-bytes"


@pytest.fixture
def gallery_app(web_app, monkeypatch, tmp_path):
    server, _, _, _ = web_app

    gallery_root = tmp_path / "gallery-data"

    monkeypatch.setattr(
        web_server,
        "_active_gallery",
        lambda: CompanionGallery(
            "rowan",
            root=gallery_root,
        ),
    )

    return server, CompanionGallery(
        "rowan",
        root=gallery_root,
    )


def store_test_image(gallery, artifact_id="artifact-1"):
    return gallery.store_image(
        data=png_test_bytes(),
        width=8,
        height=8,
        provenance=ImageProvenance(
            provider_id="test-provider",
            model="test-model",
            workflow_version="v1",
            prompt="a tiny test image",
        ),
        artifact_id=artifact_id,
    )


def test_gallery_list_is_empty_by_default(gallery_app):
    server, _ = gallery_app

    status, payload = json_request(
        server,
        "GET",
        "/api/gallery",
    )

    assert status == 200
    assert payload == {"images": []}


def test_gallery_list_returns_stored_images(gallery_app):
    server, gallery = gallery_app

    record = store_test_image(gallery)

    status, payload = json_request(
        server,
        "GET",
        "/api/gallery",
    )

    assert status == 200

    images = payload["images"]

    assert len(images) == 1
    assert images[0]["artifact_id"] == record.artifact_id
    assert images[0]["format"] == "png"
    assert images[0]["width"] == 8
    assert images[0]["prompt"] == "a tiny test image"
    assert images[0]["url"] == (
        "/api/gallery/image?artifact_id="
        + record.artifact_id
    )


def test_gallery_image_download_returns_bytes(gallery_app):
    server, gallery = gallery_app

    record = store_test_image(gallery)

    status, content_type, content = request(
        server,
        "GET",
        "/api/gallery/image?artifact_id="
        + record.artifact_id,
    )

    assert status == 200
    assert content_type == "image/png"
    assert content == png_test_bytes()


def test_gallery_image_unknown_artifact_is_404(gallery_app):
    server, _ = gallery_app

    status, payload = json_request(
        server,
        "GET",
        "/api/gallery/image?artifact_id=missing",
    )

    assert status == 404
    assert payload["error"] == "Image not found"


def test_gallery_image_requires_artifact_id(gallery_app):
    server, _ = gallery_app

    status, payload = json_request(
        server,
        "GET",
        "/api/gallery/image",
    )

    assert status == 400
    assert "artifact_id" in payload["error"]


def test_gallery_delete_removes_image(gallery_app):
    server, gallery = gallery_app

    record = store_test_image(gallery)

    status, payload = json_request(
        server,
        "POST",
        "/api/gallery/delete",
        {"artifact_id": record.artifact_id},
    )

    assert status == 200
    assert payload == {
        "ok": True,
        "artifact_id": record.artifact_id,
    }

    assert gallery.get_image(record.artifact_id) is None

    status, payload = json_request(
        server,
        "GET",
        "/api/gallery",
    )

    assert payload == {"images": []}


def test_gallery_delete_unknown_artifact_is_404(gallery_app):
    server, _ = gallery_app

    status, payload = json_request(
        server,
        "POST",
        "/api/gallery/delete",
        {"artifact_id": "missing"},
    )

    assert status == 404
    assert payload["error"] == "Image not found"


def test_gallery_delete_rejects_bad_payload(gallery_app):
    server, _ = gallery_app

    status, payload = json_request(
        server,
        "POST",
        "/api/gallery/delete",
        {"artifact_id": "   "},
    )

    assert status == 400

    status, payload = json_request(
        server,
        "POST",
        "/api/gallery/delete",
        {"artifact_id": "a", "extra": True},
    )

    assert status == 400
    assert "extra" in payload["error"]


class ImageLinkFakeSession(FakeSession):
    """Session whose one durable message owns one image."""

    def __init__(self):
        super().__init__()

        self.entries.append(
            TranscriptEntry(
                id=1,
                role="companion",
                text="Here is the picture.",
                turn_source="text",
                kind="conversation",
                message_id="msg-1",
                exchange_id="exchange-1",
            )
        )

        self.next_id = 2

    def message_images_map(self, message_ids):
        if "msg-1" in message_ids:
            return {"msg-1": ("artifact-9",)}

        return {}


def test_transcript_entries_carry_empty_images_by_default(
    web_app,
):
    server, fake_session, _, _ = web_app

    json_request(
        server,
        "POST",
        "/api/message",
        {"text": "Hello"},
    )

    status, payload = json_request(
        server,
        "GET",
        "/api/transcript?after=0",
    )

    assert status == 200
    assert [entry["images"] for entry in payload["entries"]] == [
        [],
        [],
    ]


def test_transcript_entries_include_linked_images(
    web_app,
    monkeypatch,
):
    server, _, _, _ = web_app

    monkeypatch.setattr(
        web_server,
        "ACTIVE_SESSION",
        ImageLinkFakeSession(),
    )

    status, payload = json_request(
        server,
        "GET",
        "/api/transcript?after=0",
    )

    assert status == 200
    assert payload["entries"][0]["message_id"] == "msg-1"
    assert payload["entries"][0]["images"] == ["artifact-9"]


def test_runtime_state_tracks_photo_progress():
    # Punch #35: the browser learns a photo is in flight (and whether
    # the batch failed) from the state poll's photo counters.
    state = web_server.CompanionRuntimeState()

    assert state.photo_status() == {"pending": 0, "failed": 0}

    state.begin_photos(2)
    assert state.photo_status() == {"pending": 2, "failed": 0}

    state.end_photo()
    assert state.photo_status() == {"pending": 1, "failed": 0}

    state.end_photo(failed=True)
    assert state.photo_status() == {"pending": 0, "failed": 1}

    # A stray end can never drive the counter negative.
    state.end_photo()
    assert state.photo_status() == {"pending": 0, "failed": 1}

    # A new batch resets the failure flag so the placeholder can
    # report the next batch truthfully.
    state.begin_photos(1)
    assert state.photo_status() == {"pending": 1, "failed": 0}


def test_runtime_state_tracks_speech_pending():
    # Milestone-13 punch: synthesis outlives the turn on cold/slow
    # models; the state poll's speech counter lets the browser show
    # a pending hint instead of an instant retry affordance.
    state = web_server.CompanionRuntimeState()

    assert state.speech_status() == {"pending": 0}

    state.begin_speech()
    state.begin_speech()
    assert state.speech_status() == {"pending": 2}

    state.end_speech()
    assert state.speech_status() == {"pending": 1}

    # A stray end can never drive the counter negative.
    state.end_speech()
    state.end_speech()
    assert state.speech_status() == {"pending": 0}


def test_state_endpoint_exposes_speech_status(web_app):
    server, _, _, _ = web_app

    status, payload = json_request(server, "GET", "/api/state")

    assert status == 200
    assert payload["speech"] == {"pending": 0}


def test_state_endpoint_exposes_photo_status(web_app):
    server, _, _, _ = web_app

    status, payload = json_request(server, "GET", "/api/state")

    assert status == 200
    assert payload["photos"] == {"pending": 0, "failed": 0}


def test_transcript_page_carries_photo_placeholder(web_app):
    # Punch #35: the placeholder markup ships with the page, and the
    # served script drives it from the state poll.
    server, _, _, _ = web_app

    status, _, content = request(server, "GET", "/")
    assert status == 200
    html = content.decode("utf-8")

    assert 'id="photo-row"' in html
    assert "Receiving image…" in html
    assert 'href="/gallery"' in html

    status, _, content = request(server, "GET", "/app.js")
    assert status == 200
    javascript = content.decode("utf-8")

    assert "updatePhotoPresentation" in javascript
    assert "The photo didn't come out." in javascript


def test_gallery_page_is_served(web_app):
    # Punch #36: the camera roll surface over the existing gallery API.
    server, _, _, _ = web_app

    status, content_type, content = request(server, "GET", "/gallery")

    assert status == 200
    assert content_type.startswith("text/html")

    html = content.decode("utf-8")

    assert "Camera roll" in html
    assert 'id="gallery-grid"' in html
    assert "/gallery.js" in html

    # Click-to-enlarge preview ships with the page.
    assert 'id="lightbox"' in html
    assert 'id="lightbox-image"' in html
    assert 'role="dialog"' in html


def test_gallery_javascript_is_served(web_app):
    server, _, _, _ = web_app

    status, content_type, content = request(server, "GET", "/gallery.js")

    assert status == 200
    assert content_type.startswith("application/javascript")

    javascript = content.decode("utf-8")

    assert "/api/gallery" in javascript
    assert "/api/gallery/delete" in javascript
    assert "download" in javascript


PORTRAIT_PNG = b"\x89PNG\r\n\x1a\n" + b"portrait-png" * 4
PORTRAIT_JPEG = b"\xff\xd8\xff\xe0" + b"portrait-jpeg" * 4


def test_portrait_upload_overrides_served_avatar(
    web_app,
    tmp_path,
):
    server, _, _, _ = web_app

    status, payload = json_request(
        server,
        "GET",
        "/api/portrait",
    )
    assert status == 200
    assert payload["has_portrait"] is False

    status, _, content = raw_request(
        server,
        "GET",
        "/api/avatar",
    )
    assert content == b"avatar-bytes"

    status, content_type, content = raw_request(
        server,
        "POST",
        "/api/portrait",
        body=PORTRAIT_PNG,
    )
    assert status == 200
    payload = json.loads(content.decode("utf-8"))
    assert payload["ok"] is True
    assert payload["format"] == "png"

    stored = tmp_path / "companion-data" / "portrait.png"
    assert stored.read_bytes() == PORTRAIT_PNG

    status, payload = json_request(
        server,
        "GET",
        "/api/portrait",
    )
    assert payload["has_portrait"] is True

    status, content_type, content = raw_request(
        server,
        "GET",
        "/api/avatar",
    )
    assert status == 200
    assert content == PORTRAIT_PNG


EMOTION_PNG = b"\x89PNG\r\n\x1a\n" + b"emotion-png" * 4


def test_emotion_variant_upload_and_avatar(
    web_app,
    tmp_path,
):
    server, _, _, _ = web_app

    status, _, content = raw_request(
        server,
        "POST",
        "/api/portrait/emotion?emotion=playful",
        body=EMOTION_PNG,
    )
    assert status == 200
    payload = json.loads(content.decode("utf-8"))
    assert payload["ok"] is True
    assert payload["emotion"] == "playful"

    stored = tmp_path / "companion-data" / "portrait.playful.png"
    assert stored.read_bytes() == EMOTION_PNG

    # The variant is served for its mood...
    status, _, content = raw_request(
        server,
        "GET",
        "/api/avatar?e=playful",
    )
    assert status == 200
    assert content == EMOTION_PNG

    # ...while other moods fall back to the canon portrait.
    status, _, content = raw_request(
        server,
        "GET",
        "/api/avatar?e=sad",
    )
    assert status == 200
    assert content == b"avatar-bytes"

    status, payload = json_request(
        server,
        "GET",
        "/api/portrait",
    )
    assert payload["emotions"] == {"playful": "png"}
    assert "playful" in payload["emotion_labels"]


def test_emotion_variant_upload_rejects_bad_label(web_app):
    server, _, _, _ = web_app

    status, payload = json_request(
        server,
        "POST",
        "/api/portrait/emotion?emotion=enjoyment",
    )
    assert status == 400

    status, payload = json_request(
        server,
        "POST",
        "/api/portrait/emotion",
    )
    assert status == 400


def test_emotion_variant_remove(web_app, tmp_path):
    server, _, _, _ = web_app

    raw_request(
        server,
        "POST",
        "/api/portrait/emotion?emotion=warm",
        body=EMOTION_PNG,
    )

    status, payload = json_request(
        server,
        "POST",
        "/api/portrait/emotion/remove",
        {"emotion": "warm"},
    )
    assert status == 200
    assert payload["removed"] is True

    assert not (
        tmp_path / "companion-data" / "portrait.warm.png"
    ).exists()

    status, payload = json_request(
        server,
        "POST",
        "/api/portrait/emotion/remove",
        {"emotion": "warm"},
    )
    assert payload["removed"] is False


def test_emotion_variant_remove_rejects_bad_label(web_app):
    server, _, _, _ = web_app

    status, payload = json_request(
        server,
        "POST",
        "/api/portrait/emotion/remove",
        {"emotion": "nope"},
    )
    assert status == 400


def test_turn_records_emotion_in_state(
    web_app,
    monkeypatch,
):
    server, fake_session, _, _ = web_app

    def submit_with_emotion(text, *, source="text"):
        return CompanionTurn(
            user_text=text,
            response_text="hi",
            source=source,
            kind="conversation",
            emotion="teasing",
        )

    monkeypatch.setattr(
        fake_session,
        "submit",
        submit_with_emotion,
    )

    status, payload = json_request(
        server,
        "POST",
        "/api/message",
        {"text": "hello"},
    )
    assert status == 200

    status, payload = json_request(
        server,
        "GET",
        "/api/state",
    )
    assert payload["companion"]["emotion"] == "teasing"


def test_settings_ui_has_emotive_photo_card(web_app):
    server, _, _, _ = web_app

    status, _, content = request(
        server,
        "GET",
        "/settings",
    )
    html = content.decode("utf-8")

    assert status == 200
    assert "emotion-variants-form" in html
    assert "emotion-select" in html

    status, _, content = request(
        server,
        "GET",
        "/settings.js",
    )
    script = content.decode("utf-8")

    assert "loadEmotionVariants" in script
    assert "/api/portrait/emotion" in script


def test_portrait_upload_rejects_non_image(web_app):
    server, _, _, _ = web_app

    status, payload = json_request(
        server,
        "POST",
        "/api/portrait",
    )
    assert status == 400

    status, _, content = raw_request(
        server,
        "POST",
        "/api/portrait",
        body=b"GIF89a" + b"x" * 32,
    )
    assert status == 400
    assert "PNG, JPEG" in json.loads(
        content.decode("utf-8")
    )["error"]


def test_portrait_remove_restores_default_avatar(
    web_app,
    tmp_path,
):
    server, _, _, _ = web_app

    raw_request(
        server,
        "POST",
        "/api/portrait",
        body=PORTRAIT_JPEG,
    )

    status, payload = json_request(
        server,
        "POST",
        "/api/portrait/remove",
    )
    assert status == 200
    assert payload["removed"] is True

    assert not (
        tmp_path / "companion-data" / "portrait.jpeg"
    ).exists()

    status, _, content = raw_request(
        server,
        "GET",
        "/api/avatar",
    )
    assert content == b"avatar-bytes"

    status, payload = json_request(
        server,
        "POST",
        "/api/portrait/remove",
    )
    assert payload["removed"] is False


def test_image_identity_roundtrip(web_app):
    server, _, _, _ = web_app

    status, payload = json_request(
        server,
        "GET",
        "/api/image-identity",
    )
    assert status == 200
    assert payload["configured"] is False
    # image generation is disabled in tests: listing is "unknown".
    assert payload["available_loras"] is None

    status, payload = json_request(
        server,
        "POST",
        "/api/image-identity",
        {
            "lora": "ava_v1.safetensors",
            "trigger": "Ava Woman",
            "strength": "0.85",
            "hair": "platinum blonde hair",
        },
    )
    assert status == 200
    assert payload == {"ok": True, "configured": True}

    status, payload = json_request(
        server,
        "GET",
        "/api/image-identity",
    )
    assert payload["configured"] is True
    assert payload["lora"] == "ava_v1.safetensors"
    assert payload["trigger"] == "ava woman"
    assert payload["strength"] == 0.85
    assert payload["hair"] == "platinum blonde hair"

    status, payload = json_request(
        server,
        "POST",
        "/api/image-identity",
        {"clear": True},
    )
    assert status == 200
    assert payload["configured"] is False

    status, payload = json_request(
        server,
        "GET",
        "/api/image-identity",
    )
    assert payload["configured"] is False


def test_image_identity_validation(web_app):
    server, _, _, _ = web_app

    status, payload = json_request(
        server,
        "POST",
        "/api/image-identity",
        {"trigger": "ava woman"},
    )
    assert status == 400

    status, payload = json_request(
        server,
        "POST",
        "/api/image-identity",
        {"lora": "v.safetensors"},
    )
    assert status == 400

    status, payload = json_request(
        server,
        "POST",
        "/api/image-identity",
        {"lora": "v.safetensors", "trigger": "t", "strength": 9},
    )
    assert status == 400

    status, payload = json_request(
        server,
        "POST",
        "/api/image-identity",
        {"lora": "v.safetensors", "trigger": "t", "strength": "nope"},
    )
    assert status == 400


def test_image_identity_blank_strength_is_unset(web_app):
    # The browser posts "" for an untouched number input; that must
    # mean "use the app default", not a validation error.
    server, _, _, _ = web_app

    status, payload = json_request(
        server,
        "POST",
        "/api/image-identity",
        {
            "lora": "v.safetensors",
            "trigger": "ava woman",
            "strength": "",
        },
    )
    assert status == 200

    status, payload = json_request(
        server,
        "GET",
        "/api/image-identity",
    )
    assert payload["strength"] is None


def test_generate_photo_refuses_without_identity(web_app, monkeypatch):
    server, _, _, _ = web_app
    profile = web_server.ACTIVE_COMPANION

    # No identity on the profile and no overlay: the companion simply
    # cannot take photos yet — never a silent render as someone else.
    result = web_server._generate_photo("a selfie")
    assert result["ok"] is False
    assert "can't take photos yet" in result["detail"]


def test_generate_photo_refuses_missing_lora(web_app, monkeypatch):
    server, _, _, _ = web_app
    profile = web_server.ACTIVE_COMPANION

    from app.companion import write_image_identity_overlay

    write_image_identity_overlay(
        profile.data_dir,
        {"lora": "missing.safetensors", "trigger": "ava woman"},
    )

    class FakeService:
        def list_loras(self):
            return ["other.safetensors"]

        def request_photo(self, *args, **kwargs):
            raise AssertionError("must not generate with a missing LoRA")

    monkeypatch.setattr(
        web_server, "_photo_service", lambda identity=None: FakeService()
    )

    result = web_server._generate_photo("a selfie")
    assert result["ok"] is False
    assert "wasn't found on the image server" in result["detail"]


def test_generate_photo_passes_identity_through(web_app, monkeypatch):
    server, _, _, _ = web_app
    profile = web_server.ACTIVE_COMPANION

    from app.companion import write_image_identity_overlay

    write_image_identity_overlay(
        profile.data_dir,
        {"lora": "present.safetensors", "trigger": "ava woman"},
    )

    seen = {}

    class FakeService:
        def list_loras(self):
            return ["present.safetensors"]

        def request_photo(self, companion_id, **kwargs):
            seen["companion_id"] = companion_id
            seen.update(kwargs)
            return {"ok": True, "artifact": {}, "prompt": "p", "seed": 1}

    monkeypatch.setattr(
        web_server, "_photo_service", lambda identity=None: FakeService()
    )

    result = web_server._generate_photo("a selfie")
    assert result["ok"] is True
    assert seen["companion_id"] == profile.id
    assert seen["identity"].lora == "present.safetensors"


def test_generate_photo_unknown_listing_passes_through(web_app, monkeypatch):
    # An unreadable LoRA listing is "unknown", not "missing": the
    # request must still go through rather than falsely refuse.
    server, _, _, _ = web_app
    profile = web_server.ACTIVE_COMPANION

    from app.companion import write_image_identity_overlay

    write_image_identity_overlay(
        profile.data_dir,
        {"lora": "any.safetensors", "trigger": "ava woman"},
    )

    class FakeService:
        def list_loras(self):
            return None

        def request_photo(self, companion_id, **kwargs):
            return {"ok": True, "artifact": {}, "prompt": "p", "seed": 1}

    monkeypatch.setattr(
        web_server, "_photo_service", lambda identity=None: FakeService()
    )

    result = web_server._generate_photo("a selfie")
    assert result["ok"] is True


def test_image_identity_settings_ui_is_wired(web_app):
    server, _, _, _ = web_app

    _, _, html = request(
        server,
        "GET",
        "/settings",
    )
    html = html.decode("utf-8")

    assert "image-identity-form" in html
    assert "identity-lora" in html
    assert "identity-trigger" in html
    assert "identity-strength" in html
    assert "save-identity" in html
    assert "clear-identity" in html

    _, _, javascript = request(
        server,
        "GET",
        "/settings.js",
    )
    javascript = javascript.decode("utf-8")

    assert "/api/image-identity" in javascript
    assert "loadImageIdentity" in javascript


def test_portrait_settings_ui_is_wired(web_app):
    server, _, _, _ = web_app

    _, _, html = request(
        server,
        "GET",
        "/settings",
    )
    html = html.decode("utf-8")

    assert "portrait-settings-form" in html
    assert "portrait-file" in html
    assert "save-portrait" in html
    assert "remove-portrait" in html

    _, _, javascript = request(
        server,
        "GET",
        "/settings.js",
    )
    javascript = javascript.decode("utf-8")

    assert "/api/portrait" in javascript
    assert "/api/portrait/remove" in javascript


def test_failed_speech_message_offers_retry():
    """Milestone-12 punch: a companion message whose speech synthesis
    failed had no retry affordance - the regenerate button only ever
    appeared on messages that already had retained speech. The newest
    spoken-text companion message without a speech control must get a
    retry button (shared factory with 'say it differently')."""
    web_dir = Path(__file__).parent.parent / "web"
    javascript = (web_dir / "app.js").read_text(encoding="utf-8")

    # Shared factory used by both affordances.
    assert "function buildRegenerateButton(" in javascript
    assert "retry speech" in javascript

    # The no-audio path: newest companion row with a messageId but no
    # speech control gets the retry button.
    assert '!row.querySelector(".message-speech")' in javascript
    assert 'noSpeech' in javascript
    assert "buildRegenerateButton(\n            noSpeech.dataset.messageId" in javascript

    # Milestone-13 punch: while the server still has synthesis in
    # flight the row shows a pending hint instead of the retry button.
    assert "speechPendingCount" in javascript
    assert "speech-pending-hint" in javascript
