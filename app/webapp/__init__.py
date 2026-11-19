"""FastAPI web application package (milestone 7 migration).

The port reproduces the stdlib servers' JSON contracts exactly; the golden
fixture replay suites (tests/test_contract_replay*.py) are the proof.
Chat handlers reference the app.web_server module attributes at request
time rather than binding them at import, so the same singletons (and the
same test doubles) back both servers.

Submodules are intentionally NOT re-exported here: importing chat pulls in
app.web_server, which resolves the active companion at import time. The
chooser runs before any companion is active, so an eager import here would
crash startup in startup_companion_mode=choose. Import the submodules
directly (app.webapp.chat / app.webapp.chooser) instead.
"""
