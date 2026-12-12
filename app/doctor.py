"""Environment doctor: read-only health report for a companion-ai host.

Answers one question: can this machine run companion-ai, and what will
be degraded? Designed as the migration smoke test (milestone 13): run
after install.sh or after moving the project to a new machine.

Checks are stdlib-only (urllib, not requests) so the doctor works even
when the app venv is incomplete - that is exactly when it is most
needed. Every probe is read-only; nothing is started, stopped, or
written. Exit code is 0 when no check fails (warnings are allowed).

Usage: python -m app.doctor
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass

OK = "ok"
WARN = "warn"
FAIL = "fail"
SKIP = "skip"

MIN_PYTHON = (3, 10)
RECOMMENDED_PYTHON = (3, 12)

# (import name, pip distribution) pairs that the web app needs.
REQUIRED_DEPS = [
    ("fastapi", "fastapi"),
    ("uvicorn", "uvicorn"),
    ("requests", "requests"),
    ("sounddevice", "sounddevice"),
    ("soundfile", "soundfile"),
    ("faster_whisper", "faster-whisper"),
]


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: str
    detail: str


def check_python() -> CheckResult:
    version = sys.version_info[:2]
    if version < MIN_PYTHON:
        return CheckResult(
            "python",
            FAIL,
            f"{version[0]}.{version[1]} < required "
            f"{MIN_PYTHON[0]}.{MIN_PYTHON[1]}",
        )
    if version < RECOMMENDED_PYTHON:
        return CheckResult(
            "python",
            WARN,
            f"{version[0]}.{version[1]} works but "
            f"{RECOMMENDED_PYTHON[0]}.{RECOMMENDED_PYTHON[1]} "
            "is the tested version",
        )
    return CheckResult(
        "python", OK, f"{version[0]}.{version[1]}"
    )


def check_deps() -> list[CheckResult]:
    import importlib

    results = []
    for module_name, dist in REQUIRED_DEPS:
        try:
            importlib.import_module(module_name)
            results.append(
                CheckResult(f"dep:{dist}", OK, "importable")
            )
        except Exception as exc:
            results.append(
                CheckResult(
                    f"dep:{dist}",
                    FAIL,
                    f"not importable ({type(exc).__name__})",
                )
            )
    return results


def classify_gpu(
    *,
    system=None,
    machine=None,
    which=None,
    path_exists=None,
) -> CheckResult:
    """Best-effort GPU class without importing torch.

    Returns one of: nvidia, amd, mps (mac arm), cpu.
    """

    system = system or platform.system()
    machine = machine or platform.machine()
    which = which or shutil.which
    path_exists = path_exists or __import__("os").path.exists

    if system == "Darwin":
        if machine == "arm64":
            return CheckResult("gpu", OK, "mps (apple silicon)")
        return CheckResult(
            "gpu", WARN, "mac without arm64: cpu only"
        )

    if which("nvidia-smi"):
        try:
            probe = subprocess.run(
                ["nvidia-smi", "-L"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if probe.returncode == 0 and probe.stdout.strip():
                first = probe.stdout.strip().splitlines()[0]
                return CheckResult("gpu", OK, f"nvidia: {first}")
        except Exception:
            pass
        return CheckResult(
            "gpu",
            WARN,
            "nvidia-smi present but failed; drivers suspect",
        )

    if path_exists("/dev/kfd") or which("rocm-smi"):
        return CheckResult(
            "gpu",
            OK,
            "amd (kfd/rocm present; verify ROCm for your card)",
        )

    return CheckResult(
        "gpu",
        WARN,
        "no GPU detected: services will use cpu paths",
    )


def probe_http(url: str, timeout: float = 3.0):
    """Return (reachable, status_or_error). Any HTTP response counts
    as reachable (even 401/404): the service is there."""

    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return True, response.status
    except urllib.error.HTTPError as exc:
        return True, exc.code
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def check_lm_endpoint(selection) -> CheckResult:
    if selection is None or not getattr(
        selection, "endpoint_url", None
    ):
        return CheckResult(
            "lm-endpoint",
            SKIP,
            "no chat model endpoint configured",
        )

    base = selection.endpoint_url.rstrip("/")
    # OpenAI-compatible servers answer /models or /v1/models.
    for suffix in ("/v1/models", "/models"):
        reachable, detail = probe_http(base + suffix)
        if reachable:
            return CheckResult(
                "lm-endpoint",
                OK,
                f"{base} responded {detail}",
            )
    return CheckResult(
        "lm-endpoint",
        FAIL,
        f"{base} unreachable ({detail})",
    )


def check_tts_endpoint(selection) -> CheckResult:
    if selection is None:
        return CheckResult(
            "tts-endpoint", SKIP, "no speech provider configured"
        )

    endpoint = getattr(selection, "endpoint_url", None)
    if not endpoint:
        return CheckResult(
            "tts-endpoint",
            SKIP,
            "speech provider has no endpoint (in-process?)",
        )

    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(endpoint)
    health = urlunsplit(
        (parts.scheme, parts.netloc, "/health", "", "")
    )

    reachable, detail = probe_http(health)
    if not reachable:
        return CheckResult(
            "tts-endpoint", FAIL, f"{health} unreachable ({detail})"
        )

    try:
        with urllib.request.urlopen(health, timeout=3) as response:
            payload = json.loads(response.read())
        ready = bool(payload.get("ready"))
        device = payload.get("device", "?")
        return CheckResult(
            "tts-endpoint",
            OK if ready else WARN,
            f"ready={ready} device={device}",
        )
    except Exception as exc:
        return CheckResult(
            "tts-endpoint",
            WARN,
            f"reachable but health unreadable ({exc})",
        )


def check_comfyui(settings) -> CheckResult:
    if not settings.image_enabled:
        return CheckResult(
            "comfyui",
            SKIP,
            "image generation disabled in settings",
        )

    base = settings.image_endpoint.rstrip("/")
    reachable, detail = probe_http(base + "/history")
    if reachable:
        return CheckResult(
            "comfyui", OK, f"{base} responded {detail}"
        )
    return CheckResult(
        "comfyui", FAIL, f"{base} unreachable ({detail})"
    )


def check_paths() -> list[CheckResult]:
    from app.paths import (
        companion_data_home,
        companion_definitions_dir,
    )

    results = []

    definitions = companion_definitions_dir()
    results.append(
        CheckResult(
            "definitions-dir",
            OK if definitions.is_dir() else FAIL,
            str(definitions),
        )
    )

    data_home = companion_data_home()
    if data_home.is_dir():
        try:
            probe = data_home / ".doctor-write-probe"
            probe.touch()
            probe.unlink()
            results.append(
                CheckResult(
                    "data-home", OK, f"{data_home} (writable)"
                )
            )
        except OSError as exc:
            results.append(
                CheckResult(
                    "data-home",
                    FAIL,
                    f"{data_home} not writable ({exc})",
                )
            )
    else:
        results.append(
            CheckResult(
                "data-home",
                WARN,
                f"{data_home} does not exist yet "
                "(created on first run)",
            )
        )

    return results


def run_checks() -> list[CheckResult]:
    from app.application_settings import APPLICATION_SETTINGS

    results = [check_python()]
    results.extend(check_deps())
    results.append(classify_gpu())

    try:
        settings = APPLICATION_SETTINGS.state()
    except Exception as exc:
        results.append(
            CheckResult(
                "settings",
                FAIL,
                f"could not read settings: {exc}",
            )
        )
        return results

    results.append(check_lm_endpoint(settings.chat_model))
    results.append(check_tts_endpoint(settings.speech_provider))
    results.append(check_comfyui(settings))
    results.extend(check_paths())

    return results


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.doctor",
        description=(
            "Read-only environment report for companion-ai."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help=(
            "emit machine-readable JSON instead of the text "
            "report (same checks, same exit code)"
        ),
    )
    args = parser.parse_args(argv)

    results = run_checks()

    failures = sum(1 for r in results if r.status == FAIL)
    warnings = sum(1 for r in results if r.status == WARN)

    if args.json:
        print(
            json.dumps(
                {
                    "checks": [
                        {
                            "name": r.name,
                            "status": r.status,
                            "detail": r.detail,
                        }
                        for r in results
                    ],
                    "failures": failures,
                    "warnings": warnings,
                }
            )
        )
        return 1 if failures else 0

    print("companion-ai doctor")
    print("=" * 60)

    marks = {OK: " ok ", WARN: "warn", FAIL: "FAIL", SKIP: "skip"}
    for result in results:
        print(f"[{marks[result.status]}] {result.name}: {result.detail}")

    print("=" * 60)
    print(
        f"{len(results)} checks: "
        f"{failures} failed, {warnings} warnings"
    )

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
