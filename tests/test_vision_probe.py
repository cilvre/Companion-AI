"""M14 F2 increment 1: vision probe + stored per-model setting."""

import pytest

from app.application_settings import ApplicationSettingsStore
from app.model_selection import ModelSelection
from app.vision_probe import (
    VERDICT_NO,
    VERDICT_UNKNOWN,
    VERDICT_YES,
    VisionProbeState,
    completions_url,
    probe_endpoint,
    probe_payload,
)


class _Response:
    def __init__(self, status_code):
        self.status_code = status_code


def _transport(status_code):
    def post(url, json=None, timeout=None):
        return _Response(status_code)
    return post


def _raising_transport(exc):
    def post(url, json=None, timeout=None):
        raise exc
    return post


# ----------------------------------------------------------- classification


@pytest.mark.parametrize(
    "status,expected",
    [
        (200, VERDICT_YES),
        (400, VERDICT_NO),
        (404, VERDICT_NO),
        (415, VERDICT_NO),
        (422, VERDICT_NO),
        (401, VERDICT_UNKNOWN),   # auth fault is not capability evidence
        (403, VERDICT_UNKNOWN),
        (500, VERDICT_UNKNOWN),
        (503, VERDICT_UNKNOWN),
    ],
)
def test_probe_classification(status, expected):
    verdict = probe_endpoint(
        "http://example:1234", "some-model",
        transport=_transport(status),
    )
    assert verdict == expected


@pytest.mark.parametrize(
    "exc", [ConnectionError("offline"), TimeoutError("slow")]
)
def test_probe_network_faults_are_unknown(exc):
    verdict = probe_endpoint(
        "http://example:1234", "m",
        transport=_raising_transport(exc),
    )
    assert verdict == VERDICT_UNKNOWN


# -------------------------------------------------------------- url shaping


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("http://h:1234", "http://h:1234/v1/chat/completions"),
        ("http://h:1234/", "http://h:1234/v1/chat/completions"),
        ("http://h:1234/v1", "http://h:1234/v1/chat/completions"),
        (
            "http://h:1234/v1/chat/completions",
            "http://h:1234/v1/chat/completions",
        ),
    ],
)
def test_completions_url(raw, expected):
    assert completions_url(raw) == expected


def test_completions_url_requires_endpoint():
    with pytest.raises(ValueError):
        completions_url("")


def test_probe_payload_is_content_parts():
    payload = probe_payload("model-x")
    assert payload["model"] == "model-x"
    assert payload["max_tokens"] == 1
    content = payload["messages"][0]["content"]
    kinds = [part["type"] for part in content]
    assert kinds == ["text", "image_url"]
    assert content[1]["image_url"]["url"].startswith(
        "data:image/png;base64,"
    )


# ------------------------------------------------------- stored tri-state


def test_accepts_images_roundtrips_through_store(tmp_path):
    store = ApplicationSettingsStore(tmp_path / "settings.json")
    chat = {
        "provider_id": "lmstudio",
        "model_key": "vision-model",
        "endpoint_url": "http://127.0.0.1:1234",
        "accepts_images": True,
    }
    store.update(chat_model=chat)
    reloaded = ApplicationSettingsStore(tmp_path / "settings.json").state()
    assert reloaded.chat_model.accepts_images is True

    store.update(
        chat_model={**chat, "accepts_images": False}
    )
    reloaded = ApplicationSettingsStore(tmp_path / "settings.json").state()
    assert reloaded.chat_model.accepts_images is False


def test_accepts_images_defaults_to_null(tmp_path):
    store = ApplicationSettingsStore(tmp_path / "settings.json")
    store.update(
        chat_model={
            "provider_id": "lmstudio",
            "model_key": "plain-model",
            "endpoint_url": "http://127.0.0.1:1234",
        }
    )
    state = ApplicationSettingsStore(tmp_path / "settings.json").state()
    assert state.chat_model.accepts_images is None


def test_accepts_images_rejects_non_bool():
    with pytest.raises(TypeError):
        ModelSelection(
            provider_id="p", model_key="k", accepts_images="yes"
        )


# ---------------------------------------------------------- probe state


def _model(accepts=None, key="m1"):
    return ModelSelection(
        provider_id="lmstudio",
        model_key=key,
        endpoint_url="http://h:1234",
        accepts_images=accepts,
    )


class _SettingsLike:
    """Stand-in for ApplicationSettings: the state object carries
    the selection under .chat_model, exactly as the real store does."""

    def __init__(self, chat_model):
        self.chat_model = chat_model


def test_state_refresh_stores_verdict(monkeypatch):
    from app import vision_probe as vp

    monkeypatch.setattr(
        vp, "probe_endpoint", lambda url, key, **kw: VERDICT_YES
    )
    state = VisionProbeState(settings_provider=lambda: None)
    result = state.refresh(model=_model())
    assert result["verdict"] == VERDICT_YES
    assert result["model_key"] == "m1"
    assert result["probed_at"]


def test_state_skips_probe_when_setting_decided(monkeypatch):
    from app import vision_probe as vp

    calls = []
    monkeypatch.setattr(
        vp,
        "probe_endpoint",
        lambda url, key, **kw: calls.append(key) or VERDICT_YES,
    )
    decided = _model(accepts=True)
    state = VisionProbeState(
        settings_provider=lambda: _SettingsLike(decided)
    )
    state.ensure_started()
    assert calls == []  # confirmed model is never auto-reprobed


def test_state_probes_once_when_null(monkeypatch):
    from app import vision_probe as vp

    calls = []
    monkeypatch.setattr(
        vp,
        "probe_endpoint",
        lambda url, key, **kw: calls.append(key) or VERDICT_YES,
    )
    undecided = _model(accepts=None)
    state = VisionProbeState(
        settings_provider=lambda: _SettingsLike(undecided)
    )
    state.ensure_started()
    state.ensure_started()  # second call must not double-probe
    # one background thread may still be finishing; wait via result
    for _ in range(50):
        if state.result is not None:
            break
        import time
        time.sleep(0.02)
    assert state.result["verdict"] == VERDICT_YES
    assert calls == ["m1"]


# ------------------------------------------------------- /api/state gating


def _state_request(server):
    import http.client, json
    conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
    try:
        conn.request("GET", "/api/state")
        resp = conn.getresponse()
        body = json.loads(resp.read().decode("utf-8"))
        return resp.status, body
    finally:
        conn.close()


@pytest.fixture
def vision_server(tmp_path, monkeypatch):
    from app.companion import CompanionProfile
    import app.web_server as web_server
    from tests.chat_support import make_chat_server

    store = ApplicationSettingsStore(tmp_path / "settings.json")
    monkeypatch.setattr(web_server, "APPLICATION_SETTINGS", store)
    companion = CompanionProfile(
        id="ava",
        display_name="Ava",
        definition_dir=tmp_path / "definitions" / "ava",
        data_dir=tmp_path / "data" / "ava",
    )
    monkeypatch.setattr(web_server, "discover_companions", lambda: [companion])
    server = make_chat_server()
    try:
        yield server, store
    finally:
        server.shutdown()
        server.server_close()


def _chat(accepts):
    return {
        "provider_id": "lmstudio",
        "model_key": "m1",
        "endpoint_url": "http://127.0.0.1:9",
        "accepts_images": accepts,
    }


def test_state_gates_attach_on_stored_setting(vision_server, monkeypatch):
    from app import vision_probe as vp
    # No background seeding during tests: gating must depend on the
    # stored boolean alone.
    monkeypatch.setattr(vp.VISION_PROBE, "ensure_started", lambda: None)
    server, store = vision_server

    store.update(chat_model=_chat(None))
    status, payload = _state_request(server)
    assert status == 200
    assert payload["vision_attach_enabled"] is False

    store.update(chat_model=_chat(True))
    _, payload = _state_request(server)
    assert payload["vision_attach_enabled"] is True

    store.update(chat_model=_chat(False))
    _, payload = _state_request(server)
    assert payload["vision_attach_enabled"] is False
