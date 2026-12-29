"""LAN access gate: token store + middleware behavior.

The gate only engages for non-loopback clients when LAN access is
enabled or a token exists; loopback stays exempt so the local machine
never logs in. Revoking the token invalidates every session cookie.
"""

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import network_access
from app.webapp.auth import install_token_auth


def _mini_app():
    app = FastAPI()
    install_token_auth(app)

    @app.get("/ping")
    async def _ping():
        return {"ok": True}

    @app.get("/page")
    async def _page():
        return {"ok": True}

    return app


def _client(app, host="127.0.0.1"):
    return TestClient(app, client=(host, 50000))


def _isolate_data_home(monkeypatch, tmp_path):
    monkeypatch.setenv("COMPANION_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(
        network_access,
        "_lan_enabled_provider",
        lambda: False,
    )


def test_token_roundtrip_and_hash_only_storage(monkeypatch, tmp_path):
    _isolate_data_home(monkeypatch, tmp_path)

    assert network_access.stored_token_hash() is None

    token = network_access.generate_token()

    assert network_access.verify_token(token)
    # Entry style must not matter.
    assert network_access.verify_token(token.lower().replace("-", ""))
    assert not network_access.verify_token("0000-0000-0000")

    raw = network_access.token_file().read_text(encoding="utf-8")
    payload = json.loads(raw)
    # Only the hash is persisted; the plaintext never touches disk.
    assert "token_sha256" in payload
    assert token not in raw
    assert token.replace("-", "") not in raw


def test_revoke_clears_verification(monkeypatch, tmp_path):
    _isolate_data_home(monkeypatch, tmp_path)

    token = network_access.generate_token()
    network_access.clear_token()

    assert network_access.stored_token_hash() is None
    assert not network_access.verify_token(token)


def test_gate_inactive_refuses_remote_sockets(monkeypatch, tmp_path):
    # Issue #4: the server always binds all interfaces now, so an
    # unconfigured gate must refuse remote IPs at the middleware
    # (the loopback bind used to provide this guarantee). Loopback
    # and in-process test clients stay exempt.
    _isolate_data_home(monkeypatch, tmp_path)

    remote = _client(_mini_app(), host="192.168.1.50")
    assert remote.get("/ping").status_code == 401

    page = remote.get("/page", headers={"accept": "text/html"})
    assert page.status_code == 200
    assert "Network access" in page.text

    # The login surface self-reports the inactive gate with a notice.
    assert remote.get("/login").status_code == 404

    local = _client(_mini_app(), host="127.0.0.1")
    assert local.get("/ping").status_code == 200


def test_loopback_exempt_when_gate_active(monkeypatch, tmp_path):
    _isolate_data_home(monkeypatch, tmp_path)
    network_access.generate_token()

    client = _client(_mini_app(), host="127.0.0.1")
    assert client.get("/ping").status_code == 200


def test_non_loopback_blocked_until_login(monkeypatch, tmp_path):
    _isolate_data_home(monkeypatch, tmp_path)
    token = network_access.generate_token()

    app = _mini_app()
    blocked = _client(app, host="192.168.1.50")

    api = blocked.get("/ping")
    assert api.status_code == 401
    assert api.json() == {"error": "Unauthorized"}

    page = blocked.get("/page", headers={"accept": "text/html"})
    assert page.status_code == 200
    assert "Network access" in page.text

    wrong = blocked.post("/api/auth/login", data={"token": "nope"})
    assert "not recognized" in wrong.text

    ok = blocked.post(
        "/api/auth/login",
        data={"token": token},
        follow_redirects=False,
    )
    assert ok.status_code == 303
    assert network_access.SESSION_COOKIE in ok.headers.get(
        "set-cookie", ""
    )

    assert blocked.get("/ping").status_code == 200


def test_revocation_invalidates_live_cookie(monkeypatch, tmp_path):
    # LAN enabled stays gated after revocation: the toggle owns the
    # gate, the token owns the credential.
    _isolate_data_home(monkeypatch, tmp_path)
    monkeypatch.setattr(
        network_access,
        "_lan_enabled_provider",
        lambda: True,
    )
    token = network_access.generate_token()

    client = _client(_mini_app(), host="192.168.1.50")
    client.post("/api/auth/login", data={"token": token})
    assert client.get("/ping").status_code == 200

    network_access.clear_token()
    assert client.get("/ping").status_code == 401


def test_lan_enabled_without_token_denies_and_explains(monkeypatch, tmp_path):
    _isolate_data_home(monkeypatch, tmp_path)
    monkeypatch.setattr(
        network_access,
        "_lan_enabled_provider",
        lambda: True,
    )

    client = _client(_mini_app(), host="192.168.1.50")
    assert client.get("/ping").status_code == 401

    page = client.get("/page", headers={"accept": "text/html"})
    assert "Generate one in System Setup" in page.text


def test_login_routes_absent_notice_without_gate(monkeypatch, tmp_path):
    _isolate_data_home(monkeypatch, tmp_path)

    client = _client(_mini_app(), host="192.168.1.50")
    assert client.get("/login").status_code == 404
