"""Speech health watchdog: detect wedged TTS and surface restart guidance.

After a GPU-pressure episode the Qwen TTS CUDA allocator can stay
fragmented: the service still answers /health with ready=True (the model
is loaded) but every synthesis call fails until the service is restarted.
That failure mode was otherwise silent - the companion simply stopped
speaking with no explanation.

This watchdog counts consecutive synthesis failures. Once a threshold is
crossed it probes the provider's health endpoint (throttled) and derives
an advisory:

  * health reachable + ready, yet synthesis keeps failing  -> the
    allocator-wedge signature -> "restart the voice service".
  * health unreachable                                     -> "offline".

The application intentionally holds no lifecycle authority over the TTS
service (it never starts, stops, or restarts it), so this module only
observes and advises. The advisory clears on the next successful
synthesis.
"""

from __future__ import annotations

import threading
import time


# Consecutive synthesis failures before the watchdog probes health.
DEFAULT_FAILURE_THRESHOLD = 3

# Minimum seconds between health probes so a burst of failures does not
# hammer the service.
DEFAULT_PROBE_COOLDOWN_SECONDS = 60.0

RESTART_VOICE_SERVICE = "restart_voice_service"
VOICE_SERVICE_OFFLINE = "voice_service_offline"


class SpeechHealthWatchdog:
    """Consecutive-failure counter that probes health and advises restart.

    ``health_probe`` is a zero-argument callable returning a mapping with
    at least ``{"reachable": bool, "ready": bool}``. It may raise; a
    raising probe is treated as unreachable. When no probe is supplied the
    watchdog still counts failures but can only advise the generic
    offline case (it cannot confirm the wedge without a probe).
    """

    def __init__(
        self,
        *,
        failure_threshold=DEFAULT_FAILURE_THRESHOLD,
        health_probe=None,
        probe_cooldown_seconds=DEFAULT_PROBE_COOLDOWN_SECONDS,
        clock=None,
    ):
        if int(failure_threshold) < 1:
            raise ValueError("failure_threshold must be >= 1")

        self._failure_threshold = int(failure_threshold)
        self._health_probe = health_probe
        self._probe_cooldown_seconds = float(
            probe_cooldown_seconds
        )
        self._clock = clock or time.monotonic

        self._lock = threading.RLock()
        self._consecutive_failures = 0
        self._advisory = None
        self._last_probe_monotonic = None

    # ---- observation surface ----

    def record_success(self):
        """A synthesis succeeded: clear failures and any advisory."""

        with self._lock:
            self._consecutive_failures = 0
            self._advisory = None

    def record_failure(self):
        """A synthesis failed: maybe probe health and set an advisory.

        Returns the current advisory (or None) so callers can log or
        surface it immediately without a second read.
        """

        with self._lock:
            self._consecutive_failures += 1

            if self._consecutive_failures < self._failure_threshold:
                return self._advisory

            # Threshold crossed. Probe health, but only if the cooldown
            # has elapsed since the last probe (or we have no advisory
            # yet, so the first crossing always probes).
            now = self._clock()

            cooldown_elapsed = (
                self._last_probe_monotonic is None
                or (now - self._last_probe_monotonic)
                >= self._probe_cooldown_seconds
            )

            if cooldown_elapsed or self._advisory is None:
                self._last_probe_monotonic = now
                self._advisory = self._probe_and_classify(
                    self._consecutive_failures
                )

            return self._advisory

    @property
    def consecutive_failures(self):
        with self._lock:
            return self._consecutive_failures

    @property
    def advisory(self):
        with self._lock:
            return self._advisory

    # ---- internals ----

    def _probe_and_classify(self, failures):
        reachable = False
        ready = False

        if self._health_probe is not None:
            try:
                health = self._health_probe() or {}
            except Exception:
                health = {}

            reachable = bool(health.get("reachable"))
            ready = bool(health.get("ready"))

        if reachable and ready:
            # The service claims to be healthy yet synthesis keeps
            # failing: the allocator-wedge signature.
            return {
                "kind": RESTART_VOICE_SERVICE,
                "consecutive_failures": failures,
                "message": (
                    "Speech has failed "
                    f"{failures} times in a row even though the "
                    "voice service reports itself ready. The "
                    "service may be wedged after heavy load "
                    "(restarting the voice service usually "
                    "clears that), but a request error can look "
                    "identical - check the voice service logs for "
                    "the actual failure before restarting."
                ),
            }

        return {
            "kind": VOICE_SERVICE_OFFLINE,
            "consecutive_failures": failures,
            "message": (
                "Speech has failed "
                f"{failures} times in a row and the voice service "
                "is not responding. Check that it is running."
            ),
        }


def make_qwen_health_probe(*, timeout=3.0):
    """Build a health probe bound to the currently configured provider.

    Resolution is deferred to call time so the probe follows settings
    changes (endpoint edits in System Setup) without re-wiring. A
    non-Qwen provider, missing endpoint, or any transport error yields
    an unreachable result.
    """

    def probe():
        try:
            import requests

            from app.application_settings import APPLICATION_SETTINGS
            from app.qwen_speech_workload_state import (
                _qwen_health_url,
            )

            selection = APPLICATION_SETTINGS.state().speech_provider

            if selection is None or selection.provider_id != "qwen":
                return {"reachable": False, "ready": False}

            if not selection.endpoint_url:
                return {"reachable": False, "ready": False}

            response = requests.get(
                _qwen_health_url(selection.endpoint_url),
                timeout=timeout,
            )

            if response.status_code != 200:
                return {"reachable": False, "ready": False}

            payload = response.json()

            return {
                "reachable": True,
                "ready": bool(payload.get("ready")),
            }
        except Exception:
            return {"reachable": False, "ready": False}

    return probe


# Process-wide watchdog used by the runtime speech paths. The chat app
# surfaces its advisory; synthesis paths record outcomes.
SPEECH_HEALTH = SpeechHealthWatchdog(
    health_probe=make_qwen_health_probe(),
)
