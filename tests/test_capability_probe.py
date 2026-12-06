"""Unit tests for the startup capability probe (milestone 13 inc 2)."""

from types import SimpleNamespace

import pytest

from app import capability_probe as cp


def settings_stub(**overrides):
    base = dict(
        chat_model=None,
        speech_provider=None,
        image_enabled=False,
        image_endpoint="http://127.0.0.1:8189",
        deployment_profile="auto",
    )
    base.update(overrides)
    return SimpleNamespace(**base)


CPU_INJECTIONS = {
    "system": "Linux",
    "machine": "x86_64",
    "which": lambda name: None,
    "path_exists": lambda path: False,
}


def test_detect_hardware_classes():
    assert cp.detect_hardware(**CPU_INJECTIONS)[0] == "cpu"
    assert (
        cp.detect_hardware(
            system="Darwin",
            machine="arm64",
            which=lambda n: None,
            path_exists=lambda p: False,
        )[0]
        == "mps"
    )


def test_detect_hardware_nvidia(monkeypatch):
    from app.doctor import CheckResult, OK

    monkeypatch.setattr(
        cp,
        "classify_gpu",
        lambda **kw: CheckResult("gpu", OK, "nvidia: GPU 0: RTX 3090"),
    )
    assert cp.detect_hardware()[0] == "nvidia"


def test_resolve_profile_auto_uses_detection():
    resolved = cp.resolve_profile("auto", "nvidia")
    assert resolved == {
        "configured": "auto",
        "effective": "nvidia",
        "source": "detected",
    }


def test_resolve_profile_explicit_wins_over_detection():
    resolved = cp.resolve_profile("cpu", "nvidia")
    assert resolved["effective"] == "cpu"
    assert resolved["source"] == "configured"


def test_resolve_profile_amd_hardware_maps_to_rocm():
    assert cp.resolve_profile("auto", "amd")["effective"] == "amd-rocm"


def test_build_report_all_unconfigured(monkeypatch):
    monkeypatch.setattr(cp, "detect_hardware", lambda **kw: ("cpu", "cpu"))
    report = cp.build_report(settings_stub())
    assert report["services"]["chat"]["status"] == "unconfigured"
    assert report["services"]["voice"]["status"] == "unconfigured"
    assert report["services"]["image"]["status"] == "disabled"
    assert report["degraded"] == []
    assert report["profile"]["effective"] == "cpu"


def test_build_report_degraded_chat(monkeypatch):
    from app.doctor import CheckResult, FAIL

    monkeypatch.setattr(cp, "detect_hardware", lambda **kw: ("nvidia", "nvidia"))
    monkeypatch.setattr(
        cp,
        "check_lm_endpoint",
        lambda sel: CheckResult("lm-endpoint", FAIL, "http://x unreachable"),
    )
    report = cp.build_report(settings_stub(chat_model=object()))
    assert report["services"]["chat"]["status"] == "degraded"
    assert report["degraded"] == ["chat"]


def test_advisory_none_when_healthy():
    report = {"degraded": [], "services": {}}
    assert cp.advisory_from_report(report) is None


def test_advisory_names_degraded_services():
    report = {
        "degraded": ["voice"],
        "services": {"voice": {"status": "degraded", "detail": "refused"}},
    }
    advisory = cp.advisory_from_report(report)
    assert advisory is not None
    assert "voice" in advisory["message"]
    assert "refused" in advisory["message"]


def test_capability_state_refresh_and_advisory(monkeypatch):
    monkeypatch.setattr(cp, "detect_hardware", lambda **kw: ("cpu", "cpu"))
    state = cp.CapabilityState(settings_provider=lambda: settings_stub())
    report = state.refresh()
    assert report["hardware"] == "cpu"
    assert state.report is report
    assert state.advisory is None


def test_capability_state_never_raises_from_probe(monkeypatch):
    def boom():
        raise RuntimeError("settings exploded")

    state = cp.CapabilityState(settings_provider=boom)
    state._probe()  # background-thread body must swallow exceptions
    assert state.report is None
    assert state.advisory is None


def test_deployment_profile_setting_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPANION_DATA_HOME", str(tmp_path))
    from app.application_settings import ApplicationSettingsStore

    store = ApplicationSettingsStore(tmp_path / "settings.json")
    updated = store.update(deployment_profile="mac-mps")
    assert updated.deployment_profile == "mac-mps"

    reloaded = ApplicationSettingsStore(tmp_path / "settings.json")
    assert reloaded.state().deployment_profile == "mac-mps"


def test_deployment_profile_rejects_unknown_value(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPANION_DATA_HOME", str(tmp_path))
    from app.application_settings import ApplicationSettingsStore

    store = ApplicationSettingsStore(tmp_path / "settings.json")
    with pytest.raises(ValueError, match="deployment_profile"):
        store.update(deployment_profile="quantum")


def test_shared_capability_route_mounts_on_any_app():
    """Both webapp phases mount GET /api/capability from shared_routes."""

    from fastapi import FastAPI

    from app.webapp.shared_routes import mount_capability_route

    app = FastAPI()
    mount_capability_route(app, lambda: {"hardware": "cpu"})
    paths = {
        route.path
        for route in app.routes
        if hasattr(route, "path")
    }
    assert "/api/capability" in paths
