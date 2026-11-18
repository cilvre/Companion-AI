"""FastAPI web application package (milestone 7 migration).

The port reproduces the stdlib servers' JSON contracts exactly; the golden
fixture replay suites (tests/test_contract_replay*.py) are the proof.
Chat handlers reference the app.web_server module attributes at request
time rather than binding them at import, so the same singletons (and the
same test doubles) back both servers. The chooser port dispatches through
the stdlib chooser handler code itself via a socket-free shim.
"""

from app.webapp.chat import create_chat_app
from app.webapp.chooser import (
    ChooserContainer,
    build_chooser_container,
    create_chooser_app,
)

__all__ = [
    "create_chat_app",
    "ChooserContainer",
    "build_chooser_container",
    "create_chooser_app",
]
