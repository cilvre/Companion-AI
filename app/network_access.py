"""LAN access token store for the web UI network gate.

The gate in app/webapp/auth.py protects non-loopback requests when a
token is configured here. The plaintext token is shown exactly once at
generation time; only its SHA-256 hash is persisted, so the data-home
file never contains a usable credential. Revoking clears the file,
which invalidates every issued session cookie at once.

The file lives beside the other app state under the data home and is
written with owner-only permissions.
"""

import hashlib
import hmac
import json
import os
import secrets
import threading

from app.paths import companion_data_home

SESSION_COOKIE = "companion_session"
SESSION_MAX_AGE_SECONDS = 30 * 24 * 3600

_LOCK = threading.Lock()

# Set at startup by the web entry point so the gate can be active even
# before any token exists (LAN on + no token = deny, never pass-through).
_lan_enabled_provider = lambda: False


def set_lan_enabled_provider(provider):
    global _lan_enabled_provider
    _lan_enabled_provider = provider


def lan_enabled():
    try:
        return bool(_lan_enabled_provider())
    except Exception:
        return False


def gate_active():
    """True when non-loopback clients must authenticate."""

    return lan_enabled() or stored_token_hash() is not None


def normalize_token(candidate):
    """Uppercase and strip separators so entry style does not matter."""

    return "".join(
        character
        for character in str(candidate).upper()
        if character.isalnum()
    )


def token_file():
    return companion_data_home() / "network_access.json"


def hash_token(candidate):
    normalized = normalize_token(candidate)
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def stored_token_hash():
    """Return the persisted token hash, or None when none is set."""

    try:
        payload = json.loads(
            token_file().read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None

    stored = payload.get("token_sha256") if isinstance(payload, dict) else None
    return stored if isinstance(stored, str) and stored else None


def _write_payload(payload):
    path = token_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    descriptor = os.open(
        temporary,
        os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
        0o600,
    )
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
    os.replace(temporary, path)


def generate_token():
    """Create a fresh access token, replacing any previous one.

    Returns the display token (XXXX-XXXX-XXXX hex). Only its hash is
    stored; the plaintext is shown once and never returned again.
    """

    raw = secrets.token_hex(6).upper()
    display = "-".join(raw[offset:offset + 4] for offset in range(0, 12, 4))

    with _LOCK:
        _write_payload({"token_sha256": hash_token(display)})

    return display


def verify_token(candidate):
    """Constant-time check of a candidate against the stored hash."""

    stored = stored_token_hash()
    if stored is None:
        return False

    candidate_hash = hash_token(candidate)
    if not candidate_hash:
        return False

    return hmac.compare_digest(candidate_hash, stored)


MAX_SESSIONS = 50


def _read_payload():
    try:
        payload = json.loads(
            token_file().read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def add_session(value):
    """Persist a session credential (hash only) issued at login."""

    session_hash = hashlib.sha256(str(value).encode("utf-8")).hexdigest()

    with _LOCK:
        payload = _read_payload() or {}
        sessions = payload.get("sessions")
        if not isinstance(sessions, list):
            sessions = []
        sessions.append(session_hash)
        payload["sessions"] = sessions[-MAX_SESSIONS:]
        _write_payload(payload)


def has_session(value):
    """True when a session credential matches a stored session hash."""

    payload = _read_payload()
    if payload is None:
        return False

    sessions = payload.get("sessions")
    if not isinstance(sessions, list):
        return False

    session_hash = hashlib.sha256(str(value).encode("utf-8")).hexdigest()
    return any(
        isinstance(stored, str)
        and hmac.compare_digest(stored, session_hash)
        for stored in sessions
    )


def clear_token():
    """Revoke access: removes the stored hash and every live cookie."""

    with _LOCK:
        try:
            token_file().unlink()
        except FileNotFoundError:
            pass

    return True
