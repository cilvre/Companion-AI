"""Tests for the first-run setup checklist (P1 wizard, piece B)."""

import pytest

from app import setup_status


class FakeSelection:
    def __init__(self, endpoint_url=None):
        self.endpoint_url = endpoint_url


class FakeSettingsStore:
    def __init__(self, chat_model=None, speech_provider=None):
        self._state = type(
            "S",
            (),
            {"chat_model": chat_model, "speech_provider": speech_provider},
        )()

    def state(self):
        return self._state


class FakeChooserState:
    def __init__(self, model_status, companions):
        self._model_status = model_status
        self._companions = companions
        self.refresh_calls = 0

    def serialized_model_status(self):
        return self._model_status

    def refresh_model_readiness(self):
        self.refresh_calls += 1
        return self._model_status

    def serialized_companions(self):
        return self._companions


class FakeContainer:
    def __init__(self, settings, chooser_state):
        self.application_settings = settings
        self.chooser_state = chooser_state


def _items_by_id(payload):
    return {item["id"]: item for item in payload["items"]}


@pytest.fixture(autouse=True)
def _clear_probe_cache():
    setup_status.clear_cache()
    yield
    setup_status.clear_cache()


def _container(monkeypatch, *, lm_ok, model_ready, companions):
    """Container + doctor probes stubbed to fixed outcomes."""

    monkeypatch.setattr(
        setup_status.doctor,
        "check_lm_endpoint",
        lambda selection: setup_status.doctor.CheckResult(
            "lm-endpoint",
            setup_status.doctor.OK if lm_ok else setup_status.doctor.FAIL,
            "stub",
        ),
    )
    monkeypatch.setattr(
        setup_status.doctor,
        "check_tts_endpoint",
        lambda selection: setup_status.doctor.CheckResult(
            "tts-endpoint", setup_status.doctor.SKIP, "stub"
        ),
    )

    model_status = {
        "state": "ready" if model_ready else "unavailable",
        "ready": model_ready,
        "message": "" if model_ready else "No model loaded.",
    }

    return FakeContainer(
        FakeSettingsStore(chat_model=FakeSelection("http://x:1234")),
        FakeChooserState(model_status, companions),
    )


def test_all_green_is_ready(monkeypatch):
    container = _container(
        monkeypatch, lm_ok=True, model_ready=True, companions=[{"id": "a"}]
    )

    payload = setup_status.build_setup_status(container)

    assert payload["ready"] is True
    items = _items_by_id(payload)
    assert items["chat_endpoint"]["status"] == "done"
    assert items["chat_model_ready"]["status"] == "done"
    assert items["companion_exists"]["status"] == "done"
    # Non-blocking items never gate readiness.
    assert items["speech_provider"]["status"] in ("done", "todo", "warn", "skipped")


def test_endpoint_down_blocks(monkeypatch):
    container = _container(
        monkeypatch, lm_ok=False, model_ready=False, companions=[]
    )

    payload = setup_status.build_setup_status(container)

    assert payload["ready"] is False
    items = _items_by_id(payload)
    assert items["chat_endpoint"]["status"] == "blocked"
    assert items["chat_endpoint"]["remediation"]["url"]
    assert items["companion_exists"]["status"] == "todo"
    assert items["companion_exists"]["remediation"]["route"] == "/creator"


def test_windows_reports_os_and_bootstraps_with_powershell(monkeypatch):
    monkeypatch.setattr(setup_status.platform, "system", lambda: "Windows")

    container = _container(
        monkeypatch, lm_ok=True, model_ready=True, companions=[{"id": "a"}]
    )

    payload = setup_status.build_setup_status(container)

    items = _items_by_id(payload)
    # Voice is optional everywhere: unconfigured stays "skipped", never
    # a pending item, on Windows exactly like on Linux/macOS.
    assert items["speech_provider"]["status"] == "skipped"
    assert payload["os"] == "windows"
    assert "bootstrap.ps1" in payload["bootstrap_command"]


def test_windows_speech_warns_when_configured_but_down(monkeypatch):
    """Windows is no longer exempt from the speech probe."""

    monkeypatch.setattr(setup_status.platform, "system", lambda: "Windows")

    container = _container(
        monkeypatch, lm_ok=True, model_ready=True, companions=[{"id": "a"}]
    )

    # Override the stubbed SKIP with a FAIL (provider configured, down).
    monkeypatch.setattr(
        setup_status.doctor,
        "check_tts_endpoint",
        lambda selection: setup_status.doctor.CheckResult(
            "tts-endpoint", setup_status.doctor.FAIL, "down"
        ),
    )

    payload = setup_status.build_setup_status(container)

    items = _items_by_id(payload)
    assert items["speech_provider"]["status"] == "warn"
    # A broken optional voice must not gate readiness.
    assert payload["ready"] is True


def test_unconfigured_speech_names_the_platform_launcher(monkeypatch):
    """The skipped hint must name the launcher that exists on this OS."""

    for system, expected in (
        ("Windows", "run-tts.ps1"),
        ("Linux", "run-tts.sh"),
        ("Darwin", "run-tts.sh"),
    ):
        setup_status.clear_cache()
        monkeypatch.setattr(setup_status.platform, "system", lambda s=system: s)

        container = _container(
            monkeypatch, lm_ok=True, model_ready=True, companions=[{"id": "a"}]
        )

        payload = setup_status.build_setup_status(container)

        item = _items_by_id(payload)["speech_provider"]
        assert item["status"] == "skipped"
        assert expected in item["remediation"]["text"]


def test_unchecked_model_triggers_refresh(monkeypatch):
    container = _container(
        monkeypatch, lm_ok=True, model_ready=True, companions=[{"id": "a"}]
    )
    container.chooser_state._model_status = {
        "state": "unchecked",
        "ready": False,
        "message": "",
    }

    payload = setup_status.build_setup_status(container)

    assert container.chooser_state.refresh_calls == 1
    # The refreshed (still not ready) status gates readiness.
    assert payload["ready"] is False


def test_cache_and_force(monkeypatch):
    container = _container(
        monkeypatch, lm_ok=True, model_ready=True, companions=[{"id": "a"}]
    )

    first = setup_status.build_setup_status(container)
    second = setup_status.build_setup_status(container)
    assert first is second  # served from cache

    third = setup_status.build_setup_status(container, force=True)
    assert third is not first
    assert third["ready"] == first["ready"]
