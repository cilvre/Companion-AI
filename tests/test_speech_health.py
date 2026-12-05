"""Speech health watchdog: wedge detection + restart guidance."""

import pytest

from app.speech_health import (
    RESTART_VOICE_SERVICE,
    VOICE_SERVICE_OFFLINE,
    SpeechHealthWatchdog,
)


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def healthy_probe():
    return {"reachable": True, "ready": True}


def offline_probe():
    return {"reachable": False, "ready": False}


def raising_probe():
    raise RuntimeError("connection refused")


def test_no_advisory_below_threshold():
    watchdog = SpeechHealthWatchdog(failure_threshold=3, health_probe=healthy_probe)

    assert watchdog.record_failure() is None
    assert watchdog.record_failure() is None
    assert watchdog.advisory is None
    assert watchdog.consecutive_failures == 2


def test_threshold_crossing_with_healthy_service_advises_restart():
    watchdog = SpeechHealthWatchdog(failure_threshold=3, health_probe=healthy_probe)

    watchdog.record_failure()
    watchdog.record_failure()
    advisory = watchdog.record_failure()

    assert advisory is not None
    assert advisory["kind"] == RESTART_VOICE_SERVICE
    assert advisory["consecutive_failures"] == 3
    assert "restart" in advisory["message"].lower()


def test_threshold_crossing_with_offline_service_advises_offline():
    watchdog = SpeechHealthWatchdog(failure_threshold=2, health_probe=offline_probe)

    watchdog.record_failure()
    advisory = watchdog.record_failure()

    assert advisory["kind"] == VOICE_SERVICE_OFFLINE


def test_raising_probe_treated_as_offline():
    watchdog = SpeechHealthWatchdog(failure_threshold=1, health_probe=raising_probe)

    advisory = watchdog.record_failure()
    assert advisory["kind"] == VOICE_SERVICE_OFFLINE


def test_success_clears_failures_and_advisory():
    watchdog = SpeechHealthWatchdog(failure_threshold=2, health_probe=healthy_probe)

    watchdog.record_failure()
    watchdog.record_failure()
    assert watchdog.advisory is not None

    watchdog.record_success()

    assert watchdog.advisory is None
    assert watchdog.consecutive_failures == 0


def test_probe_is_throttled_by_cooldown():
    clock = FakeClock()
    probes = []

    def counting_probe():
        probes.append(clock.now)
        return healthy_probe()

    watchdog = SpeechHealthWatchdog(
        failure_threshold=3,
        health_probe=counting_probe,
        probe_cooldown_seconds=60.0,
        clock=clock,
    )

    watchdog.record_failure()
    watchdog.record_failure()
    watchdog.record_failure()   # probe 1 (threshold crossing)
    assert len(probes) == 1

    watchdog.record_failure()   # within cooldown: no new probe
    watchdog.record_failure()
    assert len(probes) == 1

    clock.advance(61.0)
    watchdog.record_failure()   # cooldown elapsed: re-probe
    assert len(probes) == 2


def test_advisory_refreshes_after_cooldown():
    clock = FakeClock()

    state = {"healthy": True}

    def probe():
        if state["healthy"]:
            return {"reachable": True, "ready": True}
        return {"reachable": False, "ready": False}

    watchdog = SpeechHealthWatchdog(
        failure_threshold=1,
        health_probe=probe,
        probe_cooldown_seconds=60.0,
        clock=clock,
    )

    assert watchdog.record_failure()["kind"] == RESTART_VOICE_SERVICE

    # Service dies; after the cooldown the advisory flips to offline.
    state["healthy"] = False
    clock.advance(61.0)
    assert watchdog.record_failure()["kind"] == VOICE_SERVICE_OFFLINE


def test_threshold_must_be_positive():
    with pytest.raises(ValueError):
        SpeechHealthWatchdog(failure_threshold=0)


def test_no_probe_advises_offline_conservatively():
    """Without a probe the watchdog cannot confirm a wedge, so it must
    not falsely claim the service is ready; it reports the generic
    offline guidance instead."""
    watchdog = SpeechHealthWatchdog(failure_threshold=1)

    advisory = watchdog.record_failure()
    assert advisory["kind"] == VOICE_SERVICE_OFFLINE


def test_runtime_paths_record_into_watchdog():
    """Source guard: synthesis boundaries must feed the watchdog and
    /api/state must carry the advisory."""
    from pathlib import Path as _Path

    root = _Path(__file__).parent.parent
    speech_output = (root / "app/speech_output.py").read_text(
        encoding="utf-8"
    )
    chat = (root / "app/webapp/chat.py").read_text(encoding="utf-8")
    app_js = (root / "web/app.js").read_text(encoding="utf-8")
    index_html = (root / "web/index.html").read_text(encoding="utf-8")

    assert "SPEECH_HEALTH.record_failure()" in speech_output
    assert "SPEECH_HEALTH.record_success()" in speech_output
    assert "speech_advisory" in chat
    assert "speech-advisory" in index_html
    assert "updateSpeechAdvisory" in app_js
