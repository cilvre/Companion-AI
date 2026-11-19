"""Token-auth middleware tests (increment 3).

The middleware is disabled unless COMPANION_WEB_TOKEN is set, so the
frozen contract and the loopback deployment are unaffected by default.
"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.webapp.auth import TOKEN_ENV_VAR, install_token_auth


def _mini_app():
    app = FastAPI()
    install_token_auth(app)

    @app.get("/ping")
    async def _ping():
        return {"ok": True}

    return app


def test_auth_disabled_by_default(monkeypatch):
    monkeypatch.delenv(TOKEN_ENV_VAR, raising=False)
    client = TestClient(_mini_app())
    response = client.get("/ping")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_blank_token_is_treated_as_disabled(monkeypatch):
    monkeypatch.setenv(TOKEN_ENV_VAR, "   ")
    client = TestClient(_mini_app())
    assert client.get("/ping").status_code == 200


def test_missing_header_rejected(monkeypatch):
    monkeypatch.setenv(TOKEN_ENV_VAR, "s3cret")
    client = TestClient(_mini_app())
    response = client.get("/ping")
    assert response.status_code == 401
    assert response.json() == {"error": "Unauthorized"}
    assert response.headers["cache-control"] == "no-store"


def test_wrong_token_rejected(monkeypatch):
    monkeypatch.setenv(TOKEN_ENV_VAR, "s3cret")
    client = TestClient(_mini_app())
    response = client.get("/ping", headers={"Authorization": "Bearer nope"})
    assert response.status_code == 401


def test_wrong_scheme_rejected(monkeypatch):
    monkeypatch.setenv(TOKEN_ENV_VAR, "s3cret")
    client = TestClient(_mini_app())
    response = client.get("/ping", headers={"Authorization": "Basic s3cret"})
    assert response.status_code == 401


def test_correct_bearer_token_accepted(monkeypatch):
    monkeypatch.setenv(TOKEN_ENV_VAR, "s3cret")
    client = TestClient(_mini_app())
    response = client.get("/ping", headers={"Authorization": "Bearer s3cret"})
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_scheme_case_insensitive(monkeypatch):
    monkeypatch.setenv(TOKEN_ENV_VAR, "s3cret")
    client = TestClient(_mini_app())
    response = client.get("/ping", headers={"Authorization": "bearer s3cret"})
    assert response.status_code == 200


# ---- /api/exit route ----


class _FakeUvicornServer:
    def __init__(self):
        self.should_exit = False


def test_exit_route_unavailable_without_server_holder():
    from fastapi.testclient import TestClient

    from app.webapp.chat import create_chat_app

    client = TestClient(create_chat_app())
    response = client.post("/api/exit")
    assert response.status_code == 409


def test_exit_route_requests_graceful_shutdown(monkeypatch):
    from fastapi.testclient import TestClient

    from app.webapp.chat import create_chat_app

    monkeypatch.delenv("COMPANION_EXIT_TO_MENU", raising=False)
    monkeypatch.delenv("COMPANION_ACTIVE_ID", raising=False)

    server = _FakeUvicornServer()
    create_chat_app._server_holder = {"server": server}
    try:
        client = TestClient(create_chat_app())
        response = client.post("/api/exit")
        assert response.status_code == 200
        assert response.json() == {"exiting": True}
        assert server.should_exit is True
        import os

        assert os.environ.get("COMPANION_EXIT_TO_MENU") == "1"
    finally:
        del create_chat_app._server_holder
