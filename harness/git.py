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


def tracked_dirty_paths(root: Path) -> set[str]:
    """Return tracked paths changed either unstaged or staged."""

    paths: set[str] = set()

    for args in (
        ("diff", "--name-only", "--"),
        ("diff", "--cached", "--name-only", "--"),
    ):
        output = run_git(root, *args)

        if output:
            paths.update(
                line
                for line in output.splitlines()
                if line
            )

    return paths

