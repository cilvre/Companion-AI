"""Startup capability probe and deployment profile resolution.

Milestone 13 increment 2: detect what this machine can run
(nvidia/amd/mps/cpu hardware class), probe the configured service
endpoints, and surface degraded services in the UI instead of letting
users discover them at first use.

The probe reuses app.doctor's read-only checks (same probes, same
injection seams) so there is exactly one implementation of "is this
reachable".

The deployment_profile setting is the user's explicit choice; "auto"
(defult) means "use whatever the probe detects". The probe never
writes settings - it only advises.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

from app.doctor import (
    FAIL,
    OK,
    SKIP,
    WARN,
    check_comfyui,
    check_lm_endpoint,
    check_tts_endpoint,
    classify_gpu,
)

VALID_DEPLOYMENT_PROFILES = frozenset(
    {
        "auto",
        "nvidia",
        "amd-rocm",
        "mac-mps",
        "cpu",
        "external",
    }
)

# Hardware class (from classify_gpu detail) -> profile name.
HARDWARE_TO_PROFILE = {
    "nvidia": "nvidia",
    "amd": "amd-rocm",
    "mps": "mac-mps",
    "cpu": "cpu",
}

SERVICE_NAMES = ("chat", "voice", "image")


def detect_hardware(**injections) -> tuple[str, str]:
    """Return (hardware_class, detail). Class is one of
    nvidia/amd/mps/cpu."""

    result = classify_gpu(**injections)
    detail = result.detail

    if detail.startswith("nvidia"):
        return "nvidia", detail
    if detail.startswith("mps"):
        return "mps", detail
    if detail.startswith("amd"):
        return "amd", detail
    return "cpu", detail


def resolve_profile(configured: str, hardware: str) -> dict:
    """Resolve the effective profile from the configured setting and
    the detected hardware class."""

    if configured and configured != "auto":
        return {
            "configured": configured,
            "effective": configured,
            "source": "configured",
        }

    return {
        "configured": "auto",
        "effective": HARDWARE_TO_PROFILE.get(hardware, "cpu"),
        "source": "detected",
    }


def _service_from_check(check_status: str, detail: str) -> dict:
    """Map a doctor CheckResult status to a service status."""

    if check_status == SKIP:
        if "disabled" in detail:
            return {"status": "disabled", "detail": detail}
        return {"status": "unconfigured", "detail": detail}
    if check_status == OK:
        return {"status": "ok", "detail": detail}
    # WARN and FAIL both mean: configured but not healthy.
    return {"status": "degraded", "detail": detail}


def build_report(settings, *, hardware_injections=None) -> dict:
    """Probe this machine and the configured endpoints. Read-only."""

    hardware, hardware_detail = detect_hardware(
        **(hardware_injections or {})
    )

    chat = check_lm_endpoint(settings.chat_model)
    voice = check_tts_endpoint(settings.speech_provider)
    image = check_comfyui(settings)

    services = {
        "chat": _service_from_check(chat.status, chat.detail),
        "voice": _service_from_check(voice.status, voice.detail),
        "image": _service_from_check(image.status, image.detail),
    }

    degraded = [
        name
        for name in SERVICE_NAMES
        if services[name]["status"] == "degraded"
    ]

    return {
        "hardware": hardware,
        "hardware_detail": hardware_detail,
        "profile": resolve_profile(
            getattr(settings, "deployment_profile", "auto"),
            hardware,
        ),
        "services": services,
        "degraded": degraded,
    }


def advisory_from_report(report: dict):
    """Advisory payload for /api/state, mirroring the speech advisory
    shape ({message}). None when nothing is wrong."""

    degraded = report.get("degraded") or []
    if not degraded:
        return None

    parts = [
        f"{name} ({report['services'][name]['detail']})"
        for name in degraded
    ]
    return {
        "message": (
            "Some services are unavailable: "
            + "; ".join(parts)
            + ". Check System Setup."
        )
    }


class CapabilityState:
    """Cached probe result, computed once in a background thread.

    /api/state reads it without ever blocking on network probes: the
    first call kicks off a daemon thread and reports None until the
    probe completes.
    """

    def __init__(self, settings_provider=None):
        self._settings_provider = settings_provider
        self._lock = threading.Lock()
        self._started = False
        self._report = None
        self._advisory = None

    def set_settings_provider(self, provider):
        self._settings_provider = provider

    def ensure_started(self):
        with self._lock:
            if self._started:
                return
            self._started = True
        thread = threading.Thread(
            target=self._probe,
            name="capability-probe",
            daemon=True,
        )
        thread.start()

    def _probe(self):
        try:
            settings = self._settings_provider()
            report = build_report(settings)
        except Exception as exc:  # probe must never crash the server
            report = None
            self._probe_error = str(exc)
        with self._lock:
            self._report = report
            self._advisory = (
                advisory_from_report(report) if report else None
            )

    def refresh(self):
        """Re-probe synchronously (used by the settings page and tests)."""

        settings = self._settings_provider()
        report = build_report(settings)
        with self._lock:
            self._report = report
            self._advisory = advisory_from_report(report)
        return report

    @property
    def report(self):
        with self._lock:
            return self._report

    @property
    def advisory(self):
        with self._lock:
            return self._advisory


# Process-wide singleton wired by the web server.
CAPABILITY = CapabilityState()
