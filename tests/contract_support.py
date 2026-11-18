"""Contract-capture harnesses for the web-server migration (increment 7).

Both stdlib servers are started in-process with the same fakes the existing
test suites use, so captured fixtures are deterministic and replayable
offline. The live servers are the contract reference; a read-only parity
spot-check (docs/webserver-route-inventory.md) proves the harness matches
reality on the safe GET surface.
"""

import http.client
import json
import re
from threading import Thread
from types import SimpleNamespace

import app.web_server as web_server
from app.interaction import CompanionTurn
from app.output import CompanionAudioOutput
from app.session import TranscriptEntry

from tests.chooser_support import (
    FakeCreatorSynthesisBackend,
    make_profile,
)


VOLATILE_KEYS = frozenset(
    {
        "artifact_id",
        "completed_at",
        "content_hash",
        "created_at",
        "draft_id",
        "exchange_id",
        "generation_seconds",
        "message_id",
        "operation_id",
        "seed",
        "session_id",
        "timestamp",
        "updated_at",
    }
)

_PORT_RE = re.compile(r"127\.0\.0\.1:\d+")


def normalize(value):
    """Replace volatile values so fixtures compare stably."""

    if isinstance(value, dict):
        return {
            key: (
                "<VOLATILE>"
                if key in VOLATILE_KEYS
                else normalize(item)
            )
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [normalize(item) for item in value]

    if isinstance(value, str):
        return _PORT_RE.sub("127.0.0.1:<PORT>", value)

    return value


def request(server, method, path, payload=None, raw_body=None):
    connection = http.client.HTTPConnection(
        "127.0.0.1",
        server.server_port,
        timeout=5,
    )

    body = None
    headers = {}

    if payload is not None:
        body = json.dumps(payload)
        headers["Content-Type"] = "application/json"
    elif raw_body is not None:
        body = raw_body
        headers["Content-Type"] = "application/octet-stream"

    connection.request(method, path, body=body, headers=headers)
    response = connection.getresponse()
    content = response.read()
    status = response.status
    content_type = response.getheader("Content-Type", "")

    connection.close()

    parsed = None
    if "application/json" in content_type:
        try:
            parsed = json.loads(content)
        except ValueError:
            parsed = None

    return {
        "status": status,
        "content_type": content_type,
        "json": parsed,
        "body_len": len(content),
    }


class _ContractSession:
    """Deterministic transcript double for the chat server."""

    def __init__(self):
        self.entries = []
        self.next_id = 1

    def _append(self, *, role, text, source, kind):
        entry = TranscriptEntry(
            id=self.next_id,
            role=role,
            text=text,
            turn_source=source,
            kind=kind,
        )
        self.next_id += 1
        self.entries.append(entry)

    def submit(self, text, *, source="text"):
        response = f"Reply to {text}"
        self._append(role="user", text=text, source=source, kind="conversation")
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
        return tuple(e for e in self.entries if e.id > entry_id)

    def entries_at_or_after(self, entry_id):
        return tuple(e for e in self.entries if e.id >= entry_id)

    def message_images_map(self, message_ids):
        return {}

    def message_speech_map(self, message_ids):
        return {}

    def attach_last_image_to_message(self, artifact_id):
        return False

    def attach_last_speech_to_message(self, artifact_id):
        return False

    def attach_speech_to_message(self, message_id, artifact_id):
        return False

    def companion_message_text(self, message_id):
        return None

    def older_messages(self, before_message_id, *, limit=100):
        return (), False

    @property
    def older_available(self):
        return False


def patch_chat_doubles(monkeypatch, tmp_path):
    """Install the deterministic chat doubles on app.web_server.

    Shared by both replay suites: the stdlib server and the FastAPI port
    read these module attributes at request time, so one patch backs both.
    """

    avatar = tmp_path / "default.png"
    avatar.write_bytes(b"avatar-bytes")

    profile = SimpleNamespace(
        id="contractcompanion",
        display_name="Contract",
        avatar_for=lambda state=None: avatar,
    )

    monkeypatch.setattr(web_server, "ACTIVE_COMPANION", profile)
    monkeypatch.setattr(web_server, "ACTIVE_SESSION", _ContractSession())
    monkeypatch.setattr(
        web_server,
        "AUDIO_OUTPUT",
        CompanionAudioOutput(voice_enabled=True, volume=0.8),
    )
    monkeypatch.setattr(
        web_server,
        "_start_speech_background",
        lambda text, presentation=None, emotion=None: None,
    )
    monkeypatch.setattr(
        web_server,
        "_start_photos_background",
        lambda turn: None,
    )
    monkeypatch.setattr(
        web_server,
        "RUNTIME_STATE",
        web_server.CompanionRuntimeState(),
    )



def start_chat_server(monkeypatch, tmp_path):
    """Chat server on an ephemeral port with deterministic doubles."""

    patch_chat_doubles(monkeypatch, tmp_path)

    server = web_server.create_server(host="127.0.0.1", port=0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()

    return server


def start_chooser_server(tmp_path):
    """Chooser server built directly, mirroring the shared fixture.

    The chooser_server pytest fixture cannot be invoked outside pytest, so
    the same construction is done here: two fake companion profiles, a fake
    creator synthesis backend, a bootstrap model info pointing at a dummy
    endpoint, and a draft store under tmp_path.
    """

    import app.companion_chooser as chooser

    profiles = [
        make_profile(tmp_path, "rowan", "Rowan"),
        make_profile(tmp_path, "ember", "Ember", avatar=True),
    ]

    draft_store = chooser.CreatorDraftStore(tmp_path / "creator-drafts")

    server = chooser.create_companion_chooser_server(
        profiles,
        synthesis_backend=FakeCreatorSynthesisBackend(),
        model_info=chooser.BootstrapModelInfo(
            host="127.0.0.1:1234",
            endpoint="/v1/chat/completions",
            requested_model="test-model",
        ),
        draft_store=draft_store,
        host="127.0.0.1",
        port=0,
    )

    server.creator_draft_store = draft_store
    server.chooser_state.refresh_model_readiness()

    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    server._contract_thread = thread
    return server


def stop(server):
    server.shutdown()
    server.server_close()
    thread = getattr(server, "_contract_thread", None)
    if thread is not None:
        thread.join(timeout=2)


def build_chooser_container_for_contract(tmp_path):
    """Chooser container with the same doubles as start_chooser_server.

    Mirrors the stdlib construction (two fake profiles, fake synthesis
    backend, bootstrap model info, draft store under tmp_path) without
    binding a socket, for the FastAPI chooser replay suite.
    """

    import app.companion_chooser as chooser

    from app.webapp.chooser import build_chooser_container

    profiles = [
        make_profile(tmp_path, "rowan", "Rowan"),
        make_profile(tmp_path, "ember", "Ember", avatar=True),
    ]

    draft_store = chooser.CreatorDraftStore(tmp_path / "creator-drafts")

    container = build_chooser_container(
        companions=profiles,
        synthesis_backend=FakeCreatorSynthesisBackend(),
        model_info=chooser.BootstrapModelInfo(
            host="127.0.0.1:1234",
            endpoint="/v1/chat/completions",
            requested_model="test-model",
        ),
        draft_store=draft_store,
    )

    container.chooser_state.refresh_model_readiness()
    return container
