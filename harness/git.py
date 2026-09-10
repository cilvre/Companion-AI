import subprocess
from pathlib import Path


def run_git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=root, text=True, capture_output=True
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(args)} failed")
    return result.stdout.rstrip()


def baseline(root: Path) -> str:
    return run_git(root, "rev-parse", "HEAD")


def status(root: Path) -> str:
    return run_git(root, "status", "--short")
