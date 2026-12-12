"""Unit tests for the read-only environment doctor."""

from types import SimpleNamespace

import pytest

from app import doctor


def test_check_python_current_interpreter_is_ok():
    result = doctor.check_python()
    assert result.status == doctor.OK


def test_check_python_too_old(monkeypatch):
    monkeypatch.setattr(doctor.sys, "version_info", (3, 8, 12))
    result = doctor.check_python()
    assert result.status == doctor.FAIL


def test_check_python_between_min_and_recommended_warns(monkeypatch):
    monkeypatch.setattr(doctor.sys, "version_info", (3, 11, 4))
    result = doctor.check_python()
    assert result.status == doctor.WARN


def test_classify_gpu_apple_silicon_is_mps():
    result = doctor.classify_gpu(
        system="Darwin",
        machine="arm64",
        which=lambda name: None,
        path_exists=lambda path: False,
    )
    assert result.status == doctor.OK
    assert "mps" in result.detail


def test_classify_gpu_nvidia_detected(monkeypatch):
    monkeypatch.setattr(
        doctor.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(
            returncode=0, stdout="GPU 0: NVIDIA GeForce RTX 3090\n"
        ),
    )
    result = doctor.classify_gpu(
        system="Linux",
        machine="x86_64",
        which=lambda name: "/usr/bin/nvidia-smi",
        path_exists=lambda path: False,
    )
    assert result.status == doctor.OK
    assert "3090" in result.detail


def test_classify_gpu_amd_detected():
    result = doctor.classify_gpu(
        system="Linux",
        machine="x86_64",
        which=lambda name: None,
        path_exists=lambda path: path == "/dev/kfd",
    )
    assert result.status == doctor.OK
    assert "amd" in result.detail


def test_classify_gpu_none_warns_cpu():
    result = doctor.classify_gpu(
        system="Linux",
        machine="x86_64",
        which=lambda name: None,
        path_exists=lambda path: False,
    )
    assert result.status == doctor.WARN
    assert "cpu" in result.detail


def test_probe_http_counts_http_error_as_reachable(monkeypatch):
    def fake_urlopen(url, timeout=None):
        raise doctor.urllib.error.HTTPError(
            url, 404, "Not Found", None, None
        )

    monkeypatch.setattr(doctor.urllib.request, "urlopen", fake_urlopen)
    reachable, detail = doctor.probe_http("http://example.invalid/x")
    assert reachable is True
    assert detail == 404


def test_probe_http_connection_refused(monkeypatch):
    def fake_urlopen(url, timeout=None):
        raise OSError("connection refused")

    monkeypatch.setattr(doctor.urllib.request, "urlopen", fake_urlopen)
    reachable, detail = doctor.probe_http("http://example.invalid/x")
    assert reachable is False


def test_check_lm_endpoint_skips_without_config():
    assert doctor.check_lm_endpoint(None).status == doctor.SKIP


def test_check_lm_endpoint_ok_on_response(monkeypatch):
    monkeypatch.setattr(
        doctor, "probe_http", lambda url, **k: (True, 200)
    )
    selection = SimpleNamespace(endpoint_url="http://127.0.0.1:1234/v1")
    result = doctor.check_lm_endpoint(selection)
    assert result.status == doctor.OK


def test_check_lm_endpoint_fails_when_unreachable(monkeypatch):
    monkeypatch.setattr(
        doctor, "probe_http", lambda url, **k: (False, "refused")
    )
    selection = SimpleNamespace(endpoint_url="http://127.0.0.1:1234/v1")
    result = doctor.check_lm_endpoint(selection)
    assert result.status == doctor.FAIL


def test_check_tts_endpoint_reports_ready_device(monkeypatch):
    payload = b'{"ready": true, "device": "cuda:0"}'

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return payload

    monkeypatch.setattr(doctor, "probe_http", lambda url, **k: (True, 200))
    monkeypatch.setattr(
        doctor.urllib.request, "urlopen", lambda url, timeout=None: FakeResponse()
    )
    selection = SimpleNamespace(endpoint_url="http://127.0.0.1:9000/")
    result = doctor.check_tts_endpoint(selection)
    assert result.status == doctor.OK
    assert "cuda:0" in result.detail


def test_check_tts_endpoint_warns_when_not_ready(monkeypatch):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"ready": false}'

    monkeypatch.setattr(doctor, "probe_http", lambda url, **k: (True, 200))
    monkeypatch.setattr(
        doctor.urllib.request, "urlopen", lambda url, timeout=None: FakeResponse()
    )
    selection = SimpleNamespace(endpoint_url="http://127.0.0.1:9000/")
    result = doctor.check_tts_endpoint(selection)
    assert result.status == doctor.WARN


def test_check_comfyui_skips_when_images_disabled():
    settings = SimpleNamespace(image_enabled=False, image_endpoint="http://x")
    assert doctor.check_comfyui(settings).status == doctor.SKIP


def test_check_comfyui_fails_when_enabled_and_unreachable(monkeypatch):
    monkeypatch.setattr(
        doctor, "probe_http", lambda url, **k: (False, "refused")
    )
    settings = SimpleNamespace(
        image_enabled=True, image_endpoint="http://127.0.0.1:8189"
    )
    assert doctor.check_comfyui(settings).status == doctor.FAIL


def test_check_paths_uses_env_overrides(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPANION_DEFINITIONS_DIR", str(tmp_path))
    monkeypatch.setenv("COMPANION_DATA_HOME", str(tmp_path / "data"))
    results = doctor.check_paths()
    by_name = {r.name: r for r in results}
    assert by_name["definitions-dir"].status == doctor.OK
    # data home does not exist yet -> warn, not fail
    assert by_name["data-home"].status == doctor.WARN


def test_main_exit_code_zero_without_failures(monkeypatch, capsys):
    monkeypatch.setattr(
        doctor,
        "run_checks",
        lambda: [
            doctor.CheckResult("a", doctor.OK, "fine"),
            doctor.CheckResult("b", doctor.WARN, "hmm"),
            doctor.CheckResult("c", doctor.SKIP, "n/a"),
        ],
    )
    assert doctor.main([]) == 0
    printed = capsys.readouterr().out
    assert "0 failed, 1 warnings" in printed


def test_main_exit_code_one_with_failure(monkeypatch):
    monkeypatch.setattr(
        doctor,
        "run_checks",
        lambda: [doctor.CheckResult("a", doctor.FAIL, "broken")],
    )
    assert doctor.main([]) == 1


def test_main_json_mode(capsys, monkeypatch):
    """--json emits the machine-readable report with the same exit code."""

    import json

    from app import doctor

    def fake_checks():
        return [
            doctor.CheckResult("a", doctor.OK, "fine"),
            doctor.CheckResult("b", doctor.WARN, "hmm"),
            doctor.CheckResult("c", doctor.FAIL, "broken"),
        ]

    monkeypatch.setattr(doctor, "run_checks", fake_checks)

    exit_code = doctor.main(["--json"])

    assert exit_code == 1  # one failure

    payload = json.loads(capsys.readouterr().out)

    assert payload["failures"] == 1
    assert payload["warnings"] == 1
    assert [c["name"] for c in payload["checks"]] == ["a", "b", "c"]
    assert payload["checks"][2] == {
        "name": "c",
        "status": doctor.FAIL,
        "detail": "broken",
    }


def test_main_json_mode_green(capsys, monkeypatch):
    """No failures -> exit 0 and a parseable payload."""

    import json

    from app import doctor

    monkeypatch.setattr(
        doctor,
        "run_checks",
        lambda: [doctor.CheckResult("a", doctor.OK, "fine")],
    )

    assert doctor.main(["--json"]) == 0

    payload = json.loads(capsys.readouterr().out)

    assert payload["failures"] == 0
    assert payload["checks"][0]["status"] == doctor.OK
