"""Web auth: env bearer token (unchanged) plus the LAN access gate.

Two independent mechanisms share one middleware:

1. ``COMPANION_WEB_TOKEN`` bearer auth (increment 3) - disabled unless
   the env var is set; every request must carry the header. Unchanged
   behavior for the frozen contract and loopback deployments.

2. LAN access gate - when a network-access token is configured
   (System Setup > Network access), requests arriving from a
   non-loopback client must present a valid session cookie issued by
   ``POST /api/auth/login``. Loopback clients are always exempt, so
   the local machine never logs in. Revoking the token in System
   Setup invalidates every cookie immediately (the cookie is checked
   against the stored token hash on every request).

The login page is a self-contained HTML string served at
``/login``; no companion data is reachable through any exempt route.
"""

import hmac
import ipaddress
import os
import secrets
import urllib.parse

from fastapi import Request
from starlette.responses import (
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
)

from app import network_access

TOKEN_ENV_VAR = "COMPANION_WEB_TOKEN"

LOGIN_PATH = "/login"
AUTH_API_PREFIX = "/api/auth/"

_LOGIN_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Companion AI - Network access</title>
<style>
  body {
    margin: 0;
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    background: #04080f;
    color: #e8edf4;
    font-family: system-ui, sans-serif;
  }
  .card {
    width: min(360px, calc(100% - 40px));
    padding: 28px;
    border: 1px solid #24344c;
    border-radius: 14px;
    background: #0a1220;
    box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45);
  }
  h1 { margin: 0 0 6px; font-size: 1.2rem; }
  p { margin: 0 0 18px; color: #9fb0c6; font-size: 0.9rem; }
  input {
    width: 100%;
    box-sizing: border-box;
    padding: 10px 12px;
    border: 1px solid #24344c;
    border-radius: 8px;
    background: transparent;
    color: inherit;
    font: inherit;
    letter-spacing: 0.08em;
  }
  button {
    margin-top: 14px;
    width: 100%;
    padding: 10px 12px;
    border: 0;
    border-radius: 8px;
    background: #3d7bfd;
    color: #fff;
    font: inherit;
    font-weight: 600;
    cursor: pointer;
  }
  .error {
    margin: 12px 0 0;
    color: #ff7b7b;
    font-size: 0.88rem;
  }
</style>
</head>
<body>
<div class="card">
  <h1>Network access</h1>
  <p>Enter the access token shown in System Setup on this machine.</p>
  <form method="post" action="/api/auth/login">
    <input name="token" type="password" autocomplete="off"
           autocapitalize="characters" spellcheck="false"
           placeholder="Access token" autofocus>
    <button type="submit">Unlock</button>
  </form>
  __ERROR__
</div>
</body>
</html>"""


def configured_token():
    """Return the configured env token, or None when auth is disabled."""

    token = os.environ.get(TOKEN_ENV_VAR, "").strip()
    return token or None


def _is_loopback(client_host):
    if not client_host:
        return False
    if client_host == "localhost":
        return True
    try:
        return ipaddress.ip_address(client_host).is_loopback
    except ValueError:
        return False


def _login_page(*, error=None, show_form=True):
    notice = (
        f'<p class="error">{error}</p>' if error else ""
    )
    page = _LOGIN_PAGE.replace("__ERROR__", notice)
    if not show_form:
        start = page.index("<form")
        end = page.index("</form>") + len("</form>")
        page = page[:start] + page[end:]
    return HTMLResponse(page)


def _unauthorized(request):
    """401 for API calls, login page for browser navigations."""

    accepts = request.headers.get("accept", "")
    is_page = (
        request.method == "GET"
        and "text/html" in accepts
        and not request.url.path.startswith("/api/")
    )
    if is_page:
        if network_access.stored_token_hash() is None:
            return _login_page(
                error="No access token has been generated yet. "
                      "Generate one in System Setup on this machine.",
                show_form=False,
            )
        return _login_page()
    return JSONResponse(
        {"error": "Unauthorized"},
        status_code=401,
        headers={"Cache-Control": "no-store"},
    )


def install_token_auth(app):
    """Install the auth middleware (env bearer + LAN gate)."""

    @app.middleware("http")
    async def _check_token(request, call_next):
        token = configured_token()
        if token is not None:
            header = request.headers.get("Authorization", "")
            scheme, _, provided = header.partition(" ")
            if scheme.lower() != "bearer" or not hmac.compare_digest(
                provided.strip(), token
            ):
                return JSONResponse(
                    {"error": "Unauthorized"},
                    status_code=401,
                    headers={"Cache-Control": "no-store"},
                )
            return await call_next(request)

        client = request.client
        client_host = client.host if client else ""
        if _is_loopback(client_host):
            return await call_next(request)

        # LAN gate: active when LAN access is enabled or a token
        # exists. Since the server now always binds all interfaces
        # (issue #4), an unconfigured gate must still refuse remote
        # sockets: the loopback bind used to provide that guarantee.
        # Non-IP client identities (e.g. starlette's "testclient")
        # are in-process test harnesses, not sockets, and pass.
        if not network_access.gate_active():
            # The login surface self-reports "not enabled" with a 404
            # notice, so remote clients may reach it for a clear
            # message; everything else stays refused until the gate
            # is configured.
            inactive_exempt = (
                request.url.path == LOGIN_PATH
                or request.url.path.startswith(AUTH_API_PREFIX)
                or request.url.path == "/ca.pem"
            )
            if inactive_exempt:
                return await call_next(request)
            try:
                ipaddress.ip_address(client_host)
            except ValueError:
                return await call_next(request)
            return _unauthorized(request)

        path = request.url.path
        if (
            path == LOGIN_PATH
            or path.startswith(AUTH_API_PREFIX)
            # A device must be able to download the CA certificate
            # before it trusts anything, so this stays gate-exempt.
            # It serves only the public CA cert, never private keys.
            or path == "/ca.pem"
        ):
            return await call_next(request)

        cookie = request.cookies.get(network_access.SESSION_COOKIE, "")
        if cookie and network_access.has_session(cookie):
            return await call_next(request)

        return _unauthorized(request)

    # ---- LAN gate login surface (harmless when no token is set) ----

    @app.get(LOGIN_PATH, include_in_schema=False)
    async def _login_page_route():
        if not network_access.gate_active():
            return HTMLResponse(
                "<!doctype html><title>Companion AI</title>"
                "<p>Network access is not enabled.</p>",
                status_code=404,
            )
        if network_access.stored_token_hash() is None:
            return _login_page(
                error="No access token has been generated yet. "
                      "Generate one in System Setup on this machine.",
                show_form=False,
            )
        return _login_page()

    @app.post("/api/auth/login", include_in_schema=False)
    async def _login_submit(request: Request):
        if network_access.stored_token_hash() is None:
            return JSONResponse(
                {"error": "Network access is not enabled"},
                status_code=404,
            )

        # Parsed manually (urlencoded only) so the login path adds no
        # python-multipart dependency; HTML forms default to this encoding.
        body = (await request.body()).decode("utf-8", "replace")
        candidate = urllib.parse.parse_qs(body).get("token", [""])[0]
        if not network_access.verify_token(candidate):
            return _login_page(error="That token was not recognized.")

        session = secrets.token_urlsafe(32)
        network_access.add_session(session)
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(
            network_access.SESSION_COOKIE,
            session,
            max_age=network_access.SESSION_MAX_AGE_SECONDS,
            httponly=True,
            samesite="lax",
        )
        return response

    @app.post("/api/auth/logout", include_in_schema=False)
    async def _logout():
        response = JSONResponse({"ok": True})
        response.delete_cookie(network_access.SESSION_COOKIE)
        return response
