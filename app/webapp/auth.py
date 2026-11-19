"""Optional bearer-token auth for the FastAPI web apps (increment 3).

Disabled unless COMPANION_WEB_TOKEN is set in the environment. The frozen
contract has no auth headers and the loopback deployment stays plain HTTP,
so the default is pass-through; enabling auth is a deliberate deployment
choice (set the env var before launching with COMPANION_WEB_IMPL=fastapi).

When enabled, every request must carry ``Authorization: Bearer <token>``,
compared in constant time. The scheme is header-based so fetch-based SSE
readers work (no token-in-URL), per the migration auth constraints.
"""

import hmac
import os

from starlette.responses import JSONResponse

TOKEN_ENV_VAR = "COMPANION_WEB_TOKEN"


def configured_token():
    """Return the configured token, or None when auth is disabled."""

    token = os.environ.get(TOKEN_ENV_VAR, "").strip()
    return token or None


def install_token_auth(app):
    """Install the pass-through-unless-configured auth middleware."""

    @app.middleware("http")
    async def _check_token(request, call_next):
        token = configured_token()
        if token is None:
            return await call_next(request)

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
