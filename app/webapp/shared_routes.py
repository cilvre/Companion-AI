"""Routes shared by both webapp phases.

The app runs as two sequential FastAPI phases on one port: the
chooser/preflight app (System Setup, creator) and, after a companion
is selected, the chat/runtime app. That split is deliberate - it
structurally enforces the preflight-vs-runtime settings boundary.

But cross-cutting endpoints must not be implemented twice. Route
factories here are mounted by BOTH apps, each passing its own probe
callable so the phase-specific state source stays explicit. Response
serialization matches the frozen contract byte-for-byte (stdlib
json.dumps defaults, no-store).
"""

from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response


def _json_response(payload, *, status=200):
    content = json.dumps(payload).encode("utf-8")
    return Response(
        content=content,
        status_code=status,
        media_type="application/json; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


def _json_error(message, *, status):
    return _json_response({"error": message}, status=status)


def mount_capability_route(app: FastAPI, probe) -> None:
    """Register GET /api/capability on ``app``.

    probe: zero-argument callable returning the capability report
    dict. It performs network probes, so it runs in a threadpool;
    exceptions surface as a 500 with the probe's message.
    """

    @app.get("/api/capability")
    async def _capability():
        try:
            report = await run_in_threadpool(probe)
        except Exception as exc:
            return _json_error(
                f"Capability probe failed: {exc}", status=500
            )
        return _json_response({"capability": report})
