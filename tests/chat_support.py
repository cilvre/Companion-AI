"""Shared FastAPI chat-server adapter for the web test suites.

The stdlib chat server was deleted when the FastAPI port became the only
implementation (increment 7). This adapter reproduces the socket surface
the suites use (server_port, server_address, serve_forever, shutdown,
server_close) on top of uvicorn serving the FastAPI chat app.

The chat handlers read app.web_server module attributes at request time,
so the same monkeypatched doubles that backed the stdlib server back this
adapter unchanged.
"""

import http.client as _http
import socket as _socket
import time
from threading import Thread

import uvicorn

from app.webapp.chat import create_chat_app


class FastAPIChatServerAdapter:
    """uvicorn-backed stand-in for the deleted stdlib chat server."""

    def __init__(self):
        self._sock = _socket.socket()
        self._sock.bind(("127.0.0.1", 0))
        self.server_port = self._sock.getsockname()[1]

        self._server = uvicorn.Server(
            uvicorn.Config(
                create_chat_app(),
                log_level="warning",
                timeout_graceful_shutdown=1,
            )
        )
        self._thread = Thread(
            target=self._server.run,
            kwargs={"sockets": [self._sock]},
            daemon=True,
        )
        self._thread.start()

        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                conn = _http.HTTPConnection(
                    "127.0.0.1", self.server_port, timeout=1
                )
                conn.request("GET", "/api/state")
                conn.getresponse().read()
                conn.close()
                break
            except OSError:
                time.sleep(0.05)
        else:
            raise RuntimeError("FastAPI chat adapter never came up")

    @property
    def server_address(self):
        # Mirrors socketserver.TCPServer.server_address so suites that
        # read server_address[1] keep working unchanged.
        return ("127.0.0.1", self.server_port)

    def serve_forever(self):
        self._thread.join()

    def shutdown(self):
        self._server.should_exit = True

    def server_close(self):
        self._thread.join(timeout=5)


def make_chat_server():
    """Start a FastAPI chat server on an ephemeral port."""
    return FastAPIChatServerAdapter()
