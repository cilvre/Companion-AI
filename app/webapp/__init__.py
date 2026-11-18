"""FastAPI web application package (milestone 7 migration).

The port reproduces the stdlib servers' JSON contracts exactly; the golden
fixture replay suite (tests/test_contract_replay.py) is the proof. Handlers
reference the app.web_server module attributes at request time rather than
binding them at import, so the same singletons (and the same test doubles)
back both servers.
"""

from app.webapp.chat import create_chat_app

__all__ = ["create_chat_app"]
