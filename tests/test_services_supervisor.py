"""Unit tests for the cross-platform service supervisor (milestone 13 inc 3).

No real processes are launched: pid liveness and port checks are
monkeypatched, and the state dir points at a tmp data home.
"""

import os

import pytest

from app import services as svc


@pytest.fixture
def state_home(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPANION_DATA_HOME", str(tmp_path))
    return tmp_path / "services"


def _spec(name="web", port=8765):
    return svc.ServiceSpec(
        name=name,
        argv=["python", "x.py"],
        cwd=svc.REPO_ROOT,
        port=port,
    )


def test_pid_roundtrip(state_home):
    assert svc.read_pid("web") is None
    svc.write_pid("web", 4242)
    assert svc.read_pid("web") == 4242
    svc.clear_pid("web")
    assert svc.read_pid("web") is None


def test_read_pid_ignores_garbage(state_home):
    svc.write_pid("web", 1)
    svc.pid_path("web").write_text("not-a-pid")
    assert svc.read_pid("web") is None


def test_pid_alive_rejects_nonpositive():
    assert svc.pid_alive(0) is False
    assert svc.pid_alive(-1) is False


def test_status_stopped(state_home, monkeypatch):
    monkeypatch.setattr(svc, "pid_alive", lambda pid: False)
    monkeypatch.setattr(svc, "port_open", lambda **kw: False)
    assert _spec().status()["state"] == "stopped"


def test_status_running(state_home, monkeypatch):
    svc.write_pid("web", 555)
    monkeypatch.setattr(svc, "pid_alive", lambda pid: True)
    monkeypatch.setattr(svc, "port_open", lambda **kw: True)
    assert _spec().status()["state"] == "running"


def test_status_starting(state_home, monkeypatch):
    svc.write_pid("web", 555)
    monkeypatch.setattr(svc, "pid_alive", lambda pid: True)
    monkeypatch.setattr(svc, "port_open", lambda **kw: False)
    assert _spec().status()["state"] == "starting"


def test_status_running_external(state_home, monkeypatch):
    # Port held but no live pid of ours -> external.
    monkeypatch.setattr(svc, "pid_alive", lambda pid: False)
    monkeypatch.setattr(svc, "port_open", lambda **kw: True)
    assert _spec().status()["state"] == "running-external"


def test_start_dry_run_launches_nothing(state_home, monkeypatch):
    monkeypatch.setattr(svc, "pid_alive", lambda pid: False)
    monkeypatch.setattr(svc, "port_open", lambda **kw: False)

    def boom(*a, **k):
        raise AssertionError("_spawn must not run on dry-run")

    monkeypatch.setattr(svc, "_spawn", boom)
    result = svc.start_service(_spec(), dry_run=True)
    assert result["action"] == "dry-run"
    assert result["argv"] == ["python", "x.py"]


def test_start_already_running(state_home, monkeypatch):
    svc.write_pid("web", 555)
    monkeypatch.setattr(svc, "pid_alive", lambda pid: True)
    monkeypatch.setattr(svc, "port_open", lambda **kw: True)
    result = svc.start_service(_spec())
    assert result["action"] == "already-running"


def test_start_refuses_external(state_home, monkeypatch):
    monkeypatch.setattr(svc, "pid_alive", lambda pid: False)
    monkeypatch.setattr(svc, "port_open", lambda **kw: True)
    result = svc.start_service(_spec())
    assert result["action"] == "refused-external"


def test_start_reports_failed_on_early_exit(state_home, monkeypatch):
    monkeypatch.setattr(svc, "pid_alive", lambda pid: False)
    monkeypatch.setattr(svc, "port_open", lambda **kw: False)
    monkeypatch.setattr(svc, "_spawn", lambda spec: 999)
    monkeypatch.setattr(svc.time, "sleep", lambda s: None)
    result = svc.start_service(_spec())
    assert result["action"] == "failed"
    assert "exited early" in result["detail"]


def test_start_success_when_port_opens(state_home, monkeypatch):
    # Port closed until the service is spawned, then it accepts.
    state = {"spawned": False}

    def fake_port_open(**kw):
        return state["spawned"]

    def fake_spawn(spec):
        state["spawned"] = True
        return 999

    monkeypatch.setattr(svc, "port_open", fake_port_open)
    monkeypatch.setattr(svc, "_spawn", fake_spawn)
    monkeypatch.setattr(svc, "pid_alive", lambda pid: True)
    result = svc.start_service(_spec())
    assert result["action"] == "started"
    assert svc.read_pid("web") == 999


def test_stop_not_running(state_home, monkeypatch):
    monkeypatch.setattr(svc, "pid_alive", lambda pid: False)
    monkeypatch.setattr(svc, "port_open", lambda **kw: False)
    result = svc.stop_service(_spec())
    assert result["action"] == "not-running"


def test_stop_refuses_external_without_force(state_home, monkeypatch):
    monkeypatch.setattr(svc, "pid_alive", lambda pid: False)
    monkeypatch.setattr(svc, "port_open", lambda **kw: True)
    monkeypatch.setattr(svc, "pid_listening_on", lambda port: 777)
    result = svc.stop_service(_spec())
    assert result["action"] == "refused-external"
    assert "--force" in result["detail"]


def test_stop_force_adopts_external(state_home, monkeypatch):
    monkeypatch.setattr(svc, "pid_alive", lambda pid: False)
    monkeypatch.setattr(svc, "port_open", lambda **kw: True)
    monkeypatch.setattr(svc, "pid_listening_on", lambda port: 777)
    terminated = []
    monkeypatch.setattr(svc, "_terminate", lambda pid: terminated.append(pid))
    monkeypatch.setattr(svc.time, "sleep", lambda s: None)
    result = svc.stop_service(_spec(), force=True)
    assert result["action"] == "stopped-external"
    assert terminated == [777]


def test_stop_graceful(state_home, monkeypatch):
    svc.write_pid("web", 555)
    state = {"alive": True}
    monkeypatch.setattr(svc, "port_open", lambda **kw: True)

    def fake_alive(pid):
        return state["alive"]

    def fake_terminate(pid):
        state["alive"] = False

    monkeypatch.setattr(svc, "pid_alive", fake_alive)
    monkeypatch.setattr(svc, "_terminate", fake_terminate)
    monkeypatch.setattr(svc.time, "sleep", lambda s: None)
    result = svc.stop_service(_spec())
    assert result["action"] == "stopped"
    assert svc.read_pid("web") is None


def test_tail_log_missing_file(state_home):
    # Use tts (log lives under the tmp data home) not web (whose
    # default log is the historical /tmp path that may exist).
    assert "(no log at" in svc.tail_log("tts")


def test_tail_log_returns_last_lines(state_home, monkeypatch):
    log = svc.log_path("tts")
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("l1\nl2\nl3\nl4\n")
    assert svc.tail_log("tts", lines=2) == "l3\nl4"


def test_profile_tts_args_map():
    assert svc.PROFILE_TTS_ARGS["cpu"] == ["--device", "cpu", "--dtype", "float32"]
    assert svc.PROFILE_TTS_ARGS["mac-mps"] == ["--device", "mps", "--dtype", "float32"]
    assert svc.PROFILE_TTS_ARGS["nvidia"] == []

def test_tts_extra_args_env_and_file(monkeypatch, tmp_path):
    # Env wins.
    monkeypatch.setenv(
        "QWEN_TTS_EXTRA_ARGS",
        "--runtime faster-qwen3-tts --backend ggml",
    )
    assert svc.tts_extra_args() == [
        "--runtime",
        "faster-qwen3-tts",
        "--backend",
        "ggml",
    ]

    # Otherwise the first line of <home>/tts-extra-args.
    monkeypatch.delenv("QWEN_TTS_EXTRA_ARGS")
    monkeypatch.setenv("QWEN_TTS_HOME", str(tmp_path))
    assert svc.tts_extra_args() == []

    (tmp_path / "tts-extra-args").write_text(
        "--runtime faster-qwen3-tts --backend ggml"
        " --model-id Qwen/Qwen3-TTS-12Hz-1.7B-Base\n"
        "# second line ignored\n",
    )
    assert svc.tts_extra_args() == [
        "--runtime",
        "faster-qwen3-tts",
        "--backend",
        "ggml",
        "--model-id",
        "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
    ]


def test_build_specs_appends_extra_args(monkeypatch, tmp_path):
    monkeypatch.setenv(
        "QWEN_TTS_EXTRA_ARGS",
        "--runtime faster-qwen3-tts --backend ggml",
    )
    monkeypatch.setenv("COMPANION_TTS_MODEL_PATH", str(tmp_path))
    monkeypatch.setattr(
        svc, "resolve_tts_model", lambda: str(tmp_path)
    )
    monkeypatch.setattr(
        svc, "effective_profile", lambda: "mac-mps"
    )
    specs = svc.build_specs()
    argv = specs["tts"].argv
    assert argv[-4:] == [
        "--runtime",
        "faster-qwen3-tts",
        "--backend",
        "ggml",
    ]
    # appended AFTER the profile flags (argparse: later wins)
    assert argv.index("--device") < argv.index("--runtime")



def test_external_profile_omits_tts(monkeypatch):
    monkeypatch.setattr(svc, "effective_profile", lambda: "external")
    specs = svc.build_specs()
    assert "web" in specs
    assert "tts" not in specs


def test_build_specs_web_port_from_env(monkeypatch):
    monkeypatch.setenv("COMPANION_WEB_PORT", "9999")
    monkeypatch.setattr(svc, "effective_profile", lambda: "external")
    specs = svc.build_specs()
    assert specs["web"].port == 9999


def test_web_python_windows_path(state_home, monkeypatch):
    """On Windows the web service must resolve .venv\\Scripts\\python.exe."""
    import app.services as services
    monkeypatch.delenv("COMPANION_WEB_PYTHON", raising=False)
    monkeypatch.setattr(services.os, "name", "nt")
    path = services.web_python()
    assert path.parts[-3:] == (".venv", "Scripts", "python.exe")
    monkeypatch.setattr(services.os, "name", "posix")
    path = services.web_python()
    assert path.parts[-3:] == (".venv", "bin", "python")


def test_log_rotation_renames_oversized_log(state_home, monkeypatch):
    monkeypatch.setattr(svc, "MAX_LOG_BYTES", 10)
    log = svc.log_path("tts")
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_bytes(b"x" * 11)

    svc.rotate_log_if_needed("tts")

    assert not log.exists()
    rotated = log.with_name(log.name + ".1")
    assert rotated.exists()
    assert rotated.stat().st_size == 11


def test_log_rotation_keeps_small_log(state_home, monkeypatch):
    monkeypatch.setattr(svc, "MAX_LOG_BYTES", 10)
    log = svc.log_path("tts")
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_bytes(b"small")

    svc.rotate_log_if_needed("tts")

    assert log.exists()
    assert not log.with_name(log.name + ".1").exists()


def test_log_rotation_replaces_previous_generation(state_home, monkeypatch):
    monkeypatch.setattr(svc, "MAX_LOG_BYTES", 10)
    log = svc.log_path("tts")
    log.parent.mkdir(parents=True, exist_ok=True)
    rotated = log.with_name(log.name + ".1")
    rotated.write_bytes(b"old generation")

    log.write_bytes(b"x" * 11)
    svc.rotate_log_if_needed("tts")

    assert not log.exists()
    assert rotated.stat().st_size == 11


def test_log_rotation_missing_file_is_noop(state_home):
    # Never raises for a service that has never logged.
    svc.rotate_log_if_needed("tts")


def test_log_rotation_swallows_oserror(state_home, monkeypatch):
    # A locked log (Windows tail open on the file) must not block start.
    def boom(*args, **kwargs):
        raise OSError("locked")

    monkeypatch.setattr(svc, "log_path", boom)
    svc.rotate_log_if_needed("tts")


def test_powershell_launcher_matches_bash_wrapper():
    # run_web.ps1 must keep the same supervisor contract as run_web.sh:
    # same four actions, same supervisor subcommands, same env vars.
    ps_text = (svc.REPO_ROOT / "run_web.ps1").read_text()
    sh_text = (svc.REPO_ROOT / "run_web.sh").read_text()

    for action in ("start", "stop", "restart", "status"):
        assert action in ps_text
        assert action in sh_text

    assert "-m app.services up web" in ps_text
    assert "-m app.services down web --force" in ps_text
    assert "-m app.services status" in ps_text

    for env_var in (
        "COMPANION_WEB_PORT",
        "COMPANION_WEB_LOG",
        "COMPANION_WEB_PYTHON",
    ):
        assert env_var in ps_text
        assert env_var in sh_text


def test_powershell_tts_launcher_matches_bash_wrapper():
    # run-tts.ps1 must keep the same supervisor contract as
    # scripts/tts.sh: same four actions, same supervisor subcommands
    # against the tts service.
    ps_text = (svc.REPO_ROOT / "run-tts.ps1").read_text()
    sh_text = (svc.REPO_ROOT / "scripts" / "tts.sh").read_text()

    for action in ("start", "stop", "restart", "status"):
        assert action in ps_text
        assert action in sh_text

    assert "-m app.services up tts" in ps_text
    assert "-m app.services down tts --force" in ps_text
    assert "-m app.services status" in ps_text


def test_bootstrap_powershell_creates_sidecar_and_models():
    # bootstrap.ps1 must be the Windows counterpart of bootstrap.sh:
    # sidecar venv from the Windows lock, model weights, and skip
    # flags matching the bash script's --skip-sidecar/--skip-models.
    ps_text = (svc.REPO_ROOT / "scripts" / "bootstrap.ps1").read_text()

    assert "requirements-qwen-tts-windows.txt" in ps_text
    assert "Qwen3-TTS-12Hz-1.7B-CustomVoice" in ps_text
    # Model downloads must use the venv hf executable (same contract
    # as setup-qwen-tts-models.sh), not the deprecated module form.
    assert "Scripts\\hf.exe" in ps_text
    assert "huggingface_hub.commands" not in ps_text
    assert "$SkipSidecar" in ps_text
    assert "$SkipModels" in ps_text
    assert "$RuntimeOnly" in ps_text

    # The stale "sidecar is Linux-only" claim must not come back.
    lowered = ps_text.lower()
    assert "linux-only" not in lowered
    assert "chat-only" not in lowered
