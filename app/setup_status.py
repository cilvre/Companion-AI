"""
First-run setup checklist for the chooser page.

Composes a guided checklist from probes that already exist (doctor
endpoint checks, model readiness, companion presence) so a fresh
install sees what is missing and how to fix it instead of a dead
System Setup page. Strictly read-only: like every other probe in the
app, this never starts, stops, or configures anything - it reports
and links; System Setup stays the control surface.

The result is cached briefly because the chooser fetches it on every
page load and the probes hit network endpoints.
"""

import platform
import time

from app import doctor


PROBE_CACHE_SECONDS = 10.0

LM_STUDIO_URL = "https://lmstudio.ai"

_BOOTSTRAP_COMMANDS = {
    "Windows": "powershell -ExecutionPolicy Bypass -File scripts\\bootstrap.ps1",
    "Darwin": "scripts/bootstrap.sh",
}

_cache = {"payload": None, "built_at": 0.0}


def _os_name():
    return platform.system().lower()


def _bootstrap_command():
    return _BOOTSTRAP_COMMANDS.get(platform.system(), "scripts/bootstrap.sh")


def _item(item_id, label, status, remediation=None):
    return {
        "id": item_id,
        "label": label,
        "status": status,
        "remediation": remediation,
    }


def _build_items(container):
    settings = container.application_settings.state()
    items = []

    # --- chat endpoint (blocking) ---
    lm = doctor.check_lm_endpoint(settings.chat_model)

    if lm.status == doctor.OK:
        items.append(_item("chat_endpoint", "Chat server reachable", "done"))
    elif lm.status == doctor.SKIP:
        items.append(
            _item(
                "chat_endpoint",
                "Chat server reachable",
                "todo",
                {
                    "text": (
                        "Install LM Studio, load a chat model, and "
                        "start its local server (port 1234), then "
                        "pick the model in System Setup."
                    ),
                    "url": LM_STUDIO_URL,
                    "route": "/settings",
                },
            )
        )
    else:
        items.append(
            _item(
                "chat_endpoint",
                "Chat server reachable",
                "blocked",
                {
                    "text": (
                        "No chat server answered on the configured "
                        "endpoint. Start LM Studio's local server "
                        "(port 1234) and re-check."
                    ),
                    "url": LM_STUDIO_URL,
                    "route": "/settings",
                },
            )
        )

    # --- chat model readiness (blocking) ---
    model_status = container.chooser_state.serialized_model_status()

    if model_status.get("state") == "unchecked":
        model_status = container.chooser_state.refresh_model_readiness()

    if model_status.get("ready"):
        items.append(_item("chat_model_ready", "Chat model loaded", "done"))
    else:
        message = model_status.get("message") or (
            "No chat model is loaded on the server yet."
        )
        items.append(
            _item(
                "chat_model_ready",
                "Chat model loaded",
                "blocked"
                if model_status.get("state") == "unavailable"
                else "todo",
                {
                    "text": (
                        f"{message} Load a model in LM Studio and "
                        "select it in System Setup."
                    ),
                    "route": "/settings",
                },
            )
        )

    # Vision/mmproj is intentionally NOT a checklist item: System
    # Setup already flags an active projector, and re-deriving it here
    # would duplicate the whole fitment orchestration (hardware
    # snapshot + provider catalog + model discovery). The wizard points
    # at System Setup rather than rebuilding its probes.

    # --- speech provider (optional; manual setup on Windows) ---
    # The sidecar is validated on all three OSes (Linux CUDA lock,
    # macOS MPS lock, Windows cu130 lock - see services/). On Windows
    # bootstrap.ps1 does not create the sidecar venv yet, so the item
    # stays skipped rather than pointing at a Linux-only script.
    if platform.system() == "Windows":
        items.append(
            _item(
                "speech_provider",
                "Voice replies",
                "skipped",
                {
                    "text": (
                        "Optional: voice works on Windows via the "
                        "Qwen-TTS sidecar, but setup is manual for "
                        "now (services/requirements-qwen-tts-"
                        "windows.txt)."
                    )
                },
            )
        )
    else:
        tts = doctor.check_tts_endpoint(settings.speech_provider)

        if tts.status == doctor.OK:
            items.append(_item("speech_provider", "Voice replies", "done"))
        elif tts.status == doctor.SKIP:
            items.append(
                _item(
                    "speech_provider",
                    "Voice replies",
                    "todo",
                    {
                        "text": (
                            "Optional: run scripts/run-tts.sh to "
                            "enable voice replies."
                        )
                    },
                )
            )
        else:
            items.append(
                _item(
                    "speech_provider",
                    "Voice replies",
                    "warn",
                    {
                        "text": (
                            "Speech provider is configured but not "
                            "reachable; chat works, voice does not."
                        )
                    },
                )
            )

    # --- companion presence (drives the Create CTA) ---
    companions = container.chooser_state.serialized_companions()

    if companions:
        items.append(
            _item("companion_exists", "Companion created", "done")
        )
    else:
        items.append(
            _item(
                "companion_exists",
                "Companion created",
                "todo",
                {
                    "text": (
                        "Use the Creator to build your first "
                        "companion."
                    ),
                    "route": "/creator",
                },
            )
        )

    return items


def build_setup_status(container, *, force=False):
    """
    Checklist payload: {os, items, ready, bootstrap_command}.

    `ready` is true when every blocking item (chat endpoint + model)
    passes; non-blocking items never gate it.
    """

    now = time.monotonic()

    if (
        not force
        and _cache["payload"] is not None
        and now - _cache["built_at"] < PROBE_CACHE_SECONDS
    ):
        return _cache["payload"]

    items = _build_items(container)

    blocking = {"chat_endpoint", "chat_model_ready"}

    payload = {
        "os": _os_name(),
        "bootstrap_command": _bootstrap_command(),
        "items": items,
        "ready": all(
            item["status"] == "done"
            for item in items
            if item["id"] in blocking
        ),
    }

    _cache["payload"] = payload
    _cache["built_at"] = now

    return payload


def clear_cache():
    _cache["payload"] = None
    _cache["built_at"] = 0.0
