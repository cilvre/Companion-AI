"""FastAPI port of the chooser server (milestone 7, increment 2).

The chooser's domain logic already lives in CompanionChooserState; the
stdlib handler methods are thin HTTP wrappers over self.server.* state.
Rather than transcribe ~26 handlers (drift risk, no gain), this port runs
the EXISTING dispatch code verbatim through a shim: a handler instance
built without BaseHTTPRequestHandler.__init__, whose low-level send_*
methods capture into a buffer instead of a socket. The frozen contract is
satisfied by construction - it is literally the same code.

The shim reproduces stdlib wire behavior: send_error bodies, header
capture, and rfile reads from an in-memory body.
"""

import io
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import Response

from app.companion_chooser import CompanionChooserRequestHandler


def _stdlib_error_body(code, message, explain):
    # BaseHTTPRequestHandler.error_message_format, byte-exact.
    return (
        "<!DOCTYPE HTML>\n"
        '<html lang="en">\n'
        "    <head>\n"
        '        <meta charset="utf-8">\n'
        "        <title>Error response</title>\n"
        "    </head>\n"
        "    <body>\n"
        "        <h1>Error response</h1>\n"
        f"        <p>Error code: {code}</p>\n"
        f"        <p>Message: {message}.</p>\n"
        f"        <p>Error code explanation: {code} - {explain}</p>\n"
        "    </body>\n"
        "</html>\n"
    ).encode("utf-8")


class _ResponseBuffer(io.RawIOBase):
    """wfile stand-in: collects the handler's written bytes."""

    def __init__(self):
        self._buf = io.BytesIO()

    def writable(self):
        return True

    def write(self, data):
        self._buf.write(data)
        return len(data)

    def flush(self):
        pass

    def value(self):
        return self._buf.getvalue()


class _HandlerShim(CompanionChooserRequestHandler):
    """Runs the stdlib chooser dispatch without a socket."""

    def __init__(self, container, method, path, headers, body):
        # Deliberately skip BaseHTTPRequestHandler.__init__; we supply
        # exactly the attributes the dispatch reads.
        self.server = container
        self.command = method
        self.path = path
        self.headers = headers
        self.rfile = io.BytesIO(body)
        self.wfile = _ResponseBuffer()
        self.close_connection = True
        self.request_version = "HTTP/1.1"
        self._status = None
        self._headers = []

    # --- captured wire primitives ---
    def send_response(self, code, message=None):
        self._status = int(code)

    def send_header(self, keyword, value):
        self._headers.append((keyword, value))

    def end_headers(self):
        pass

    def send_error(self, code, message=None, explain=None):
        # Mirror stdlib send_error: status + text/html body from the
        # standard error_message_format.
        # Same lookup the stdlib uses: BaseHTTPRequestHandler.responses
        # maps code -> (short message, long explanation).
        try:
            shortmsg, longmsg = self.responses[code]
        except KeyError:
            shortmsg, longmsg = "???", "???"
        if message is None:
            message = shortmsg
        if explain is None:
            explain = longmsg
        body = _stdlib_error_body(code, message, explain)
        self._status = int(code)
        self._headers = [
            ("Content-Type", "text/html;charset=utf-8"),
            ("Content-Length", str(len(body))),
        ]
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


class ChooserContainer:
    """Socket-free stand-in for the chooser ThreadingHTTPServer.

    Carries exactly the attributes the handler dispatch reads off
    self.server, so the same handler code runs unchanged.
    """

    def __init__(
        self,
        state,
        *,
        application_settings,
        model_catalog_factory,
        model_workload_estimator_resolver,
        speech_provider_catalog,
        speech_workload_state_resolver,
        hardware_snapshot_factory,
    ):
        self.chooser_state = state
        self.application_settings = application_settings
        self.model_catalog_factory = model_catalog_factory
        self.model_workload_estimator_resolver = (
            model_workload_estimator_resolver
        )
        self.speech_provider_catalog = speech_provider_catalog
        self.speech_workload_state_resolver = (
            speech_workload_state_resolver
        )
        self.hardware_snapshot_factory = hardware_snapshot_factory


def build_chooser_container(**kwargs):
    """Mirror create_companion_chooser_server without the socket.

    Accepts the same keyword arguments as the stdlib factory (minus
    host/port). The caller runs refresh_model_readiness() the same way
    the stdlib harness does.
    """

    from app.companion_chooser import (
        APPLICATION_SETTINGS,
        CompanionChooserState,
        CreatorDraftStore,
    )

    # Server-level attributes (read by handlers off self.server), not
    # CompanionChooserState constructor args.
    application_settings = kwargs.pop("application_settings", None)
    model_catalog_factory = kwargs.pop("model_catalog_factory", None)
    model_workload_estimator_resolver = kwargs.pop(
        "model_workload_estimator_resolver", None
    )
    speech_provider_catalog = kwargs.pop(
        "speech_provider_catalog", None
    )
    speech_workload_state_resolver = kwargs.pop(
        "speech_workload_state_resolver", None
    )
    hardware_snapshot_factory = kwargs.pop(
        "hardware_snapshot_factory", None
    )

    for name in (
        "model_workload_estimator_resolver",
        "speech_workload_state_resolver",
        "hardware_snapshot_factory",
    ):
        value = locals()[name]
        if value is not None and not callable(value):
            raise TypeError(f"{name} must be callable or None")

    kwargs.pop("host", None)
    kwargs.pop("port", None)

    draft_store = kwargs.pop("draft_store", None)
    if draft_store is None:
        draft_store = CreatorDraftStore()

    companions = kwargs.pop("companions")

    state = CompanionChooserState(
        companions,
        draft_store=draft_store,
        **kwargs,
    )

    return ChooserContainer(
        state,
        application_settings=(
            application_settings
            if application_settings is not None
            else APPLICATION_SETTINGS
        ),
        model_catalog_factory=model_catalog_factory,
        model_workload_estimator_resolver=(
            model_workload_estimator_resolver
        ),
        speech_provider_catalog=speech_provider_catalog,
        speech_workload_state_resolver=(
            speech_workload_state_resolver
        ),
        hardware_snapshot_factory=hardware_snapshot_factory,
    )


def create_chooser_app(container):
    """FastAPI app dispatching every request through the stdlib chooser."""

    app = FastAPI()

    @app.api_route("/{path:path}", methods=["GET", "POST"])
    async def _dispatch(request: Request):
        body = await request.body()

        query = request.url.query
        raw_path = request.url.path
        if query:
            raw_path = f"{raw_path}?{query}"

        shim = _HandlerShim(
            container,
            request.method,
            raw_path,
            request.headers,
            body,
        )

        if request.method == "GET":
            shim.do_GET()
        else:
            shim.do_POST()

        headers = {}
        content_type = None
        for key, value in shim._headers:
            lowered = key.lower()
            if lowered == "content-length":
                continue
            if lowered == "content-type":
                # Passed via media_type below; do not duplicate.
                content_type = value
                continue
            headers[key] = value

        return Response(
            content=shim.wfile.value(),
            status_code=shim._status or 500,
            headers=headers,
            media_type=content_type,
        )

    return app
