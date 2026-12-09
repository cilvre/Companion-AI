"""M14 F2 increment 2: user-attached message images."""

import base64
import json
import tempfile
from types import SimpleNamespace

import pytest

from app.application_settings import ApplicationSettingsStore
from app.conversation import attach_image_to_messages, image_context_note
from app.message_images import (
    MAX_UPLOAD_BYTES,
    MessageImageError,
    MessageImageStore,
    decode_upload,
    magic_mime,
)

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
    "YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 40
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 "


def _upload(mime="image/png", data=PNG, name=None):
    payload = {"data_b64": base64.b64encode(data).decode(), "mime": mime}
    if name is not None:
        payload["name"] = name
    return payload


# ------------------------------------------------------------- validation


def test_magic_mime_detects_formats():
    assert magic_mime(PNG) == "image/png"
    assert magic_mime(JPEG) == "image/jpeg"
    assert magic_mime(WEBP) == "image/webp"
    assert magic_mime(b"<svg onload=alert(1)>") is None


def test_decode_upload_accepts_valid_png():
    result = decode_upload(_upload(name="pic.png"))
    assert result["mime"] == "image/png"
    assert result["data"] == PNG
    assert result["name"] == "pic.png"


@pytest.mark.parametrize(
    "payload,fragment",
    [
        ({"data_b64": "!!!not base64!!!", "mime": "image/png"}, "base64"),
        ({"data_b64": "", "mime": "image/png"}, "required"),
        ({"mime": "image/png"}, "required"),
        ({"data_b64": base64.b64encode(b"plain text").decode(),
          "mime": "image/png"}, "recognized"),
        ({"data_b64": base64.b64encode(PNG).decode(),
          "mime": "image/jpeg"}, "does not match"),
        ({"data_b64": base64.b64encode(PNG).decode(),
          "mime": "image/svg+xml"}, "does not match"),
        ({"data_b64": base64.b64encode(b"\x00" * 100).decode(),
          "mime": "image/png"}, "recognized"),
        ("not a dict", "must be an object"),
    ],
)
def test_decode_upload_rejects_bad_payloads(payload, fragment):
    with pytest.raises(MessageImageError) as exc:
        decode_upload(payload)
    assert fragment in str(exc.value)


def test_decode_upload_enforces_size_cap():
    huge = PNG + b"\x00" * MAX_UPLOAD_BYTES
    with pytest.raises(MessageImageError) as exc:
        decode_upload(_upload(data=huge))
    assert "MB limit" in str(exc.value)


# ----------------------------------------------------------------- store


def test_store_roundtrip_and_rejections():
    store = MessageImageStore("rowan", root=tempfile.mkdtemp())
    artifact_id = store.store(data=PNG, mime="image/png", name="a.png")
    loaded, record = store.load(artifact_id)
    assert loaded == PNG
    assert record["mime"] == "image/png"
    assert record["bytes"] == len(PNG)
    assert record["name"] == "a.png"

    with pytest.raises(MessageImageError):
        store.store(data=b"garbage", mime="image/png")

    assert store.load("does-not-exist") is None
    assert store.load("../etc/passwd") is None
    assert store.load("") is None
    assert store.load(None) is None


# ------------------------------------------------------- model injection


def test_attach_image_rewrites_last_user_message_only():
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "older"},
        {"role": "assistant", "content": "reply"},
        {"role": "user", "content": "look at this"},
    ]
    updated, attached = attach_image_to_messages(
        messages, {"data": PNG, "mime": "image/png"}
    )
    assert attached is True
    assert updated[1]["content"] == "older"  # history untouched
    content = updated[3]["content"]
    assert isinstance(content, list)
    assert content[0] == {"type": "text", "text": "look at this"}
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"].startswith(
        "data:image/png;base64,"
    )
    # original list untouched
    assert messages[3]["content"] == "look at this"


def test_attach_image_without_user_message():
    updated, attached = attach_image_to_messages(
        [{"role": "system", "content": "sys"}],
        {"data": PNG, "mime": "image/png"},
    )
    assert attached is False


def test_notes_are_distinct():
    assert image_context_note(True) != image_context_note(False)


# ------------------------------------------- deep guard in conversation


class _AdapterCtx:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_context_length(self):
        return 8192

    def count_context_tokens(self, messages):
        return 10


def _run_durable(monkeypatch, image, accepts_images):
    """Drive _generate_durable_response with stubbed model plumbing."""
    from app import conversation as conv

    captured = {}

    def fake_generate(messages):
        captured["messages"] = messages
        return "ok", None

    def fake_build(**kwargs):
        return SimpleNamespace(
            messages=[
                SimpleNamespace(
                    role="user",
                    content=kwargs["current_user_text"],
                )
            ]
        )

    monkeypatch.setattr(
        conv, "LMStudioContextAdapter", lambda **kw: _AdapterCtx()
    )
    monkeypatch.setattr(conv, "build_conversation_context", fake_build)
    monkeypatch.setattr(
        conv,
        "serialize_lmstudio_context",
        lambda msgs: [{"role": "user", "content": m.content} for m in msgs],
    )
    monkeypatch.setattr(conv, "generate_response", fake_generate)
    monkeypatch.setattr(
        conv.APPLICATION_SETTINGS,
        "state",
        lambda: SimpleNamespace(
            context_max_history_exchanges=12,
            chat_model=SimpleNamespace(accepts_images=accepts_images),
        ),
    )

    conv._generate_durable_response(
        "look", turn_guidance=None, runtime_store=object(), image=image
    )
    return captured["messages"]


def test_guard_sends_parts_only_when_confirmed(monkeypatch):
    image = {"data": PNG, "mime": "image/png"}

    confirmed = _run_durable(monkeypatch, image, True)
    assert isinstance(confirmed[0]["content"], list)

    unconfirmed = _run_durable(monkeypatch, image, None)
    assert unconfirmed[0]["content"] == "look"

    refused = _run_durable(monkeypatch, image, False)
    assert refused[0]["content"] == "look"

    plain = _run_durable(monkeypatch, None, True)
    assert plain[0]["content"] == "look"


# ------------------------------------------------------ POST /api/message


class ImageRecordingSession:
    """Minimal session double that records the image kwarg."""

    def __init__(self):
        self.submitted = []
        self.attached = []

    def submit(self, text, *, source="text", image=None):
        from app.interaction import CompanionTurn

        self.submitted.append({"text": text, "image": image})
        return CompanionTurn(
            user_text=text,
            response_text="I see it",
            source=source,
            kind="conversation",
        )

    def attach_image_to_last_user_message(self, artifact_id, caption=None):
        self.attached.append((artifact_id, caption))
        return True


class _NoGallery:
    def get_image(self, artifact_id):
        return None

    def read_image_bytes(self, artifact_id):
        return None


@pytest.fixture
def image_web(monkeypatch, tmp_path):
    import http.client  # noqa: F401  (documents dependency of request)
    from threading import Thread

    from app.application_settings import ApplicationSettingsStore
    import app.web_server as web_server
    from tests.chat_support import make_chat_server

    profile = SimpleNamespace(
        id="rowan", display_name="Rowan", data_dir=tmp_path / "data"
    )
    session = ImageRecordingSession()
    store = ApplicationSettingsStore(tmp_path / "settings.json")

    monkeypatch.setattr(web_server, "ACTIVE_COMPANION", profile)
    monkeypatch.setattr(web_server, "ACTIVE_SESSION", session)
    monkeypatch.setattr(web_server, "APPLICATION_SETTINGS", store)
    monkeypatch.setattr(web_server, "_active_gallery", lambda: _NoGallery())
    monkeypatch.setattr(
        web_server,
        "_start_speech_background",
        lambda text, presentation=None, emotion=None, message_id=None: None,
    )
    monkeypatch.setattr(
        web_server, "RUNTIME_STATE", web_server.CompanionRuntimeState()
    )

    server = make_chat_server()
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, session, store
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)


def http_json(server, method, path, payload=None):
    import http.client
    import json as _json

    body = None
    headers = {}
    if payload is not None:
        body = _json.dumps(payload)
        headers["Content-Type"] = "application/json"
    conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
    try:
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        return resp.status, resp.getheader("Content-Type", ""), resp.read()
    finally:
        conn.close()


def _set_vision(store, accepts):
    store.update(
        chat_model={
            "provider_id": "lmstudio",
            "model_key": "m",
            "endpoint_url": "http://127.0.0.1:9",
            "accepts_images": accepts,
        }
    )


def test_message_with_image_when_confirmed(image_web):
    server, session, store = image_web
    _set_vision(store, True)

    status, _, raw = http_json(
        server,
        "POST",
        "/api/message",
        {"text": "look", "image": _upload(name="pic.png")},
    )
    assert status == 200
    turn = json.loads(raw)["turn"]
    assert turn["image_note"] == image_context_note(True)
    assert turn["image_sent"] is True

    # the model path received the decoded image
    assert session.submitted[0]["image"]["mime"] == "image/png"
    assert session.submitted[0]["image"]["data"] == PNG

    # the upload was stored and attached to the user message
    assert len(session.attached) == 1
    artifact_id, caption = session.attached[0]
    assert caption == "pic.png"

    # and the same route serves it back with the right mime
    status, ctype, content = http_json(
        server,
        "GET",
        f"/api/gallery/image?artifact_id={artifact_id}",
    )
    assert status == 200
    assert ctype.startswith("image/png")
    assert content == PNG


def test_message_image_degrades_when_unconfirmed(image_web):
    server, session, store = image_web
    _set_vision(store, None)

    status, _, raw = http_json(
        server,
        "POST",
        "/api/message",
        {"text": "look", "image": _upload()},
    )
    assert status == 200
    turn = json.loads(raw)["turn"]
    assert turn["image_note"] == image_context_note(False)
    assert turn["image_sent"] is False
    # never sent to the model...
    assert session.submitted[0]["image"] is None
    # ...but still stored + attached so the user sees their own send
    assert len(session.attached) == 1


def test_message_rejects_bad_image(image_web):
    server, session, store = image_web
    _set_vision(store, True)

    status, _, raw = http_json(
        server,
        "POST",
        "/api/message",
        {
            "text": "look",
            "image": {
                "data_b64": base64.b64encode(b"not an image").decode(),
                "mime": "image/png",
            },
        },
    )
    assert status == 400
    assert session.submitted == []


def test_message_without_image_unchanged(image_web):
    server, session, store = image_web
    _set_vision(store, True)

    status, _, raw = http_json(
        server, "POST", "/api/message", {"text": "hello"}
    )
    assert status == 200
    turn = json.loads(raw)["turn"]
    assert "image_note" not in turn
    assert session.submitted[0]["image"] is None
