"""Cross-platform service supervisor (milestone 13 increment 3).

Owns the lifecycle of the python services this project launches:

- ``web``  - the companion web server (run_web.py)
- ``tts``  - the Qwen runtime speech service

LM Studio and ComfyUI are deliberately NOT owned: they are external
services the app probes (see app.capability_probe), never starts or
stops.

State lives under the data home:

    <data_home>/services/<name>.pid   pid of the managed process
    <data_home>/services/logs/<name>.log   captured stdout+stderr

Detachment is cross-platform: POSIX uses a new session (the Python
equivalent of ``setsid --fork``), Windows uses detached-process
creation flags. No bash-only assumptions anywhere.

The deployment profile (app.capability_probe) decides how tts is
launched: device/dtype flags per profile, and ``external`` means the
voice service is remote so the supervisor does not launch it locally.
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

STATE_DIR_NAME = "services"
LOG_DIR_NAME = "logs"

# Profile -> extra CLI args for the TTS service.
# nvidia/amd-rocm: torch's "auto" device logic already prefers CUDA
# (ROCm torch also exposes cuda device strings), so no flags needed.
PROFILE_TTS_ARGS = {
    "nvidia": [],
    "amd-rocm": [],
    "mac-mps": ["--device", "mps", "--dtype", "float32"],
    "cpu": ["--device", "cpu", "--dtype", "float32"],
}

# How long `up` waits for the port to accept connections before
# reporting "starting" (not a failure - model loads can be slow).
READY_TIMEOUT_SECONDS = {
    "web": 20.0,
    "tts": 10.0,
}

# Log rotation: a service log over this many bytes is renamed to
# <name>.log.1 (replacing any previous rotation) before the next
# spawn, so an always-on box cannot fill its disk with old stdout.
# One generation is deliberate: these logs are for debugging the last
# crash, not an audit trail.
MAX_LOG_BYTES = 10 * 1024 * 1024


def state_dir() -> Path:
    from app.paths import companion_data_home

    return companion_data_home() / STATE_DIR_NAME


def log_dir() -> Path:
    return state_dir() / LOG_DIR_NAME


def pid_path(name: str) -> Path:
    return state_dir() / f"{name}.pid"


def log_path(name: str) -> Path:
    override = os.environ.get(f"COMPANION_{name.upper()}_LOG")
    if override:
        return Path(override).expanduser()
    if name == "web":
        # Keep the historical default so existing muscle memory and
        # log grepping keep working (POSIX only; /tmp is not a
        # Windows convention).
        if os.name == "nt":
            return log_dir() / "web.log"
        return Path("/tmp/companion-web.log")
    return log_dir() / f"{name}.log"


def port_open(host: str = "127.0.0.1", port: int = 0, timeout: float = 0.5) -> bool:
    if not port:
        return False
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        return _windows_pid_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _windows_pid_alive(pid: int) -> bool:
    import ctypes

    STILL_ACTIVE = 259
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION, False, pid
    )
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def read_pid(name: str) -> int | None:
    try:
        return int(pid_path(name).read_text().strip())
    except (OSError, ValueError):
        return None


def write_pid(name: str, pid: int) -> None:
    path = pid_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(pid))


def clear_pid(name: str) -> None:
    try:
        pid_path(name).unlink()
    except OSError:
        pass


@dataclass
class ServiceSpec:
    """Everything needed to launch, probe, and stop one service."""

    name: str
    argv: list
    cwd: Path
    port: int
    env: dict = field(default_factory=dict)
    owned: bool = True

    def status(self) -> dict:
        pid = read_pid(self.name)
        alive = pid is not None and pid_alive(pid)
        listening = port_open(port=self.port)
        if alive and listening:
            state = "running"
        elif alive:
            state = "starting"
        elif listening:
            # Something holds our port but it is not our pid: started
            # outside the supervisor (e.g. the pre-upgrade run_web.sh).
            state = "running-external"
        else:
            state = "stopped"
        return {
            "name": self.name,
            "state": state,
            "pid": pid,
            "port": self.port,
            "log": str(log_path(self.name)),
        }


# ---- model resolution (mirrors scripts/run-tts.sh) ----


def resolve_tts_model() -> str | None:
    explicit = os.environ.get("QWEN_TTS_MODEL_PATH")
    if explicit:
        return explicit

    home = Path(
        os.environ.get(
            "QWEN_TTS_HOME",
            Path.home() / "companion-workspace" / "qwen-tts",
        )
    )
    candidate = home / "models" / "Qwen3-TTS-12Hz-1.7B-CustomVoice"
    if candidate.is_dir():
        return str(candidate)

    hf = Path(
        os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface" / "hub")
    )
    snapshots = sorted(
        (
            hf
            / "models--Qwen--Qwen3-TTS-12Hz-1.7B-CustomVoice"
            / "snapshots"
        ).glob("*/"),
        key=lambda p: p.name,
    )
    if snapshots:
        return str(snapshots[-1])
    return None


def tts_venv_python() -> Path:
    home = Path(
        os.environ.get(
            "QWEN_TTS_HOME",
            Path.home() / "companion-workspace" / "qwen-tts",
        )
    )
    venv = Path(os.environ.get("QWEN_TTS_VENV", home / "venv"))
    if os.name == "nt":
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


def tts_extra_args() -> list[str]:
    """
    Operator-wide extra flags appended to every sidecar launch.

    Mirrors scripts/run-tts.sh: $QWEN_TTS_EXTRA_ARGS wins, else the
    first line of <qwen-tts home>/tts-extra-args. This is how a
    machine pins its engine (e.g. Apple Silicon GGML) across every
    launch path - manual, supervisor, and voice-design swap.
    """

    raw = os.environ.get("QWEN_TTS_EXTRA_ARGS")
    if raw is None:
        home = Path(
            os.environ.get(
                "QWEN_TTS_HOME",
                Path.home() / "companion-workspace" / "qwen-tts",
            )
        )
        try:
            first = (home / "tts-extra-args").read_text().splitlines()
        except OSError:
            return []
        raw = first[0] if first else ""
    return raw.split()


def web_python() -> Path:
    configured = os.environ.get("COMPANION_WEB_PYTHON")
    if configured:
        return Path(configured)
    if os.name == "nt":
        return REPO_ROOT / ".venv" / "Scripts" / "python.exe"
    return REPO_ROOT / ".venv" / "bin" / "python"


def effective_profile() -> str:
    """The deployment profile this machine should launch services with."""

    from app.application_settings import APPLICATION_SETTINGS
    from app.capability_probe import detect_hardware, resolve_profile

    settings = APPLICATION_SETTINGS.state()
    configured = getattr(settings, "deployment_profile", "auto")
    if configured and configured != "auto":
        return configured
    hardware, _ = detect_hardware()
    from app.capability_probe import HARDWARE_TO_PROFILE

    return HARDWARE_TO_PROFILE.get(hardware, "cpu")


def build_specs() -> dict:
    """Registry of owned services for the current settings/env."""

    specs = {}

    web_port = int(os.environ.get("COMPANION_WEB_PORT", "8765"))
    specs["web"] = ServiceSpec(
        name="web",
        argv=[str(web_python()), str(REPO_ROOT / "run_web.py")],
        cwd=REPO_ROOT,
        port=web_port,
    )

    profile = effective_profile()
    if profile == "external":
        # Voice lives on another machine: nothing local to launch.
        pass
    else:
        model = resolve_tts_model()
        if model:
            env = {"PYTHONPATH": str(REPO_ROOT)}
            from app.paths import companion_data_home

            voice_root = (
                companion_data_home()
                / "speech"
                / "qwen"
                / "voices"
            )
            argv = [
                str(tts_venv_python()),
                str(REPO_ROOT / "services" / "qwen_tts_service.py"),
                "--model-path",
                model,
                "--voice-root",
                str(voice_root),
                "--host",
                "127.0.0.1",
                "--port",
                "9000",
            ] + list(PROFILE_TTS_ARGS.get(profile, []))
            argv = argv + tts_extra_args()
            specs["tts"] = ServiceSpec(
                name="tts",
                argv=argv,
                cwd=REPO_ROOT,
                port=9000,
                env=env,
            )

    return specs


# ---- lifecycle ----


def rotate_log_if_needed(name: str) -> None:
    """Rename an oversized service log to <name>.log.1 before spawn.

    Best-effort: a failed rotation (locked file on Windows, permissions)
    must never block starting a service.
    """

    try:
        log = log_path(name)
        if not log.exists() or log.stat().st_size <= MAX_LOG_BYTES:
            return
        rotated = log.with_name(log.name + ".1")
        try:
            rotated.unlink()
        except FileNotFoundError:
            pass
        log.rename(rotated)
    except OSError:
        return


def _spawn(spec: ServiceSpec) -> int:
    log = log_path(spec.name)
    log.parent.mkdir(parents=True, exist_ok=True)
    rotate_log_if_needed(spec.name)
    env = dict(os.environ)
    env.update(spec.env)

    kwargs = {
        "cwd": str(spec.cwd),
        "stdin": subprocess.DEVNULL,
        "stdout": open(log, "ab"),
        "stderr": subprocess.STDOUT,
        "env": env,
    }
    if os.name == "posix":
        kwargs["start_new_session"] = True
    else:
        DETACHED_PROCESS = 0x00000008
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        kwargs["creationflags"] = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP

    process = subprocess.Popen(spec.argv, **kwargs)
    return process.pid


def start_service(spec: ServiceSpec, *, dry_run: bool = False) -> dict:
    current = spec.status()
    if current["state"] in ("running", "starting"):
        return {**current, "action": "already-running"}
    if current["state"] == "running-external":
        return {**current, "action": "refused-external"}

    if dry_run:
        return {
            **current,
            "action": "dry-run",
            "argv": spec.argv,
            "log": str(log_path(spec.name)),
        }

    pid = _spawn(spec)
    write_pid(spec.name, pid)

    deadline = time.monotonic() + READY_TIMEOUT_SECONDS.get(spec.name, 10.0)
    while time.monotonic() < deadline:
        if port_open(port=spec.port):
            return {**spec.status(), "action": "started"}
        if not pid_alive(pid):
            clear_pid(spec.name)
            return {
                **spec.status(),
                "action": "failed",
                "detail": f"process exited early; see {log_path(spec.name)}",
            }
        time.sleep(0.5)

    return {
        **spec.status(),
        "action": "starting",
        "detail": f"pid {pid} launched; port {spec.port} not listening yet",
    }


def _terminate(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T"],
            capture_output=True,
        )
    else:
        os.kill(pid, signal.SIGTERM)


def _force_kill(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/F", "/T"],
            capture_output=True,
        )
    else:
        os.kill(pid, signal.SIGKILL)


def stop_service(spec: ServiceSpec, *, grace_seconds: float = 10.0, force: bool = False) -> dict:
    current = spec.status()
    pid = current["pid"]

    if current["state"] == "running-external":
        external_pid = pid_listening_on(spec.port)
        if not (force and external_pid):
            return {
                **current,
                "action": "refused-external",
                "detail": (
                    f"port {spec.port} is held by a process the "
                    "supervisor did not start; stop it manually "
                    "or use --force"
                ),
            }
        # Force: adopt-and-kill the external holder (this is what the
        # pre-supervisor run_web.sh did unconditionally via ss -tlnp).
        _terminate(external_pid)
        deadline = time.monotonic() + grace_seconds
        while time.monotonic() < deadline:
            if not pid_alive(external_pid):
                return {
                    **spec.status(),
                    "action": "stopped-external",
                    "pid": external_pid,
                }
            time.sleep(0.5)
        _force_kill(external_pid)
        time.sleep(1.0)
        if pid_alive(external_pid):
            return {
                **spec.status(),
                "action": "still-running",
                "pid": external_pid,
            }
        return {
            **spec.status(),
            "action": "killed-external",
            "pid": external_pid,
        }
    if pid is None or not pid_alive(pid):
        clear_pid(spec.name)
        return {**current, "action": "not-running"}

    _terminate(pid)
    deadline = time.monotonic() + grace_seconds
    while time.monotonic() < deadline:
        if not pid_alive(pid):
            clear_pid(spec.name)
            return {**spec.status(), "action": "stopped", "pid": pid}
        time.sleep(0.5)

    _force_kill(pid)
    time.sleep(1.0)
    if pid_alive(pid):
        return {
            **spec.status(),
            "action": "still-running",
            "pid": pid,
        }
    clear_pid(spec.name)
    return {**spec.status(), "action": "killed", "pid": pid}


def pid_listening_on(port: int) -> int | None:
    """Best-effort: which pid holds the listening port?

    Used only for the force-stop fallback (adopting services started
    outside the supervisor, e.g. by the pre-upgrade run_web.sh).
    """

    import re
    import shutil

    if os.name == "nt":
        if not shutil.which("netstat"):
            return None
        probe = subprocess.run(
            ["netstat", "-ano", "-p", "TCP"],
            capture_output=True,
            text=True,
        )
        for line in probe.stdout.splitlines():
            if f":{port} " in line and "LISTENING" in line:
                try:
                    return int(line.split()[-1])
                except ValueError:
                    continue
        return None

    if shutil.which("ss"):
        probe = subprocess.run(
            ["ss", "-tlnp"],
            capture_output=True,
            text=True,
        )
        for line in probe.stdout.splitlines():
            if f":{port} " in line:
                match = re.search(r"pid=(\d+)", line)
                if match:
                    return int(match.group(1))
    if shutil.which("lsof"):
        probe = subprocess.run(
            ["lsof", "-ti", f":{port}", "-sTCP:LISTEN"],
            capture_output=True,
            text=True,
        )
        first = probe.stdout.strip().splitlines()
        if first:
            try:
                return int(first[0])
            except ValueError:
                pass
    return None


def tail_log(name: str, lines: int = 40) -> str:
    path = log_path(name)
    try:
        content = path.read_text(errors="replace")
    except OSError:
        return f"(no log at {path})"
    return "\n".join(content.splitlines()[-lines:])
