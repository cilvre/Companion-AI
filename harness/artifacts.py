from hashlib import sha256
from pathlib import Path
import subprocess


def worktree_snapshot(root: Path) -> dict[str, str | None]:
    """Return digests for tracked and non-ignored untracked files."""
    result = subprocess.run(
        [
            "git",
            "ls-files",
            "--cached",
            "--others",
            "--exclude-standard",
            "-z",
        ],
        cwd=root,
        check=True,
        capture_output=True,
    )

    paths = [
        Path(raw.decode())
        for raw in result.stdout.split(b"\0")
        if raw
    ]

    snapshot = {}

    for path in paths:
        normalized = path.as_posix()

        # These are harness-owned runtime artifacts.
        if (
            normalized == ".orchestrator/status.json"
            or normalized == ".orchestrator/logs"
            or normalized.startswith(".orchestrator/logs/")
        ):
            continue

        absolute = root / path

        if absolute.is_file():
            snapshot[normalized] = file_digest(absolute)
        else:
            # Covers a tracked file deleted during the role.
            snapshot[normalized] = None

    return snapshot


def changed_worktree_paths(
    before: dict[str, str | None],
    after: dict[str, str | None],
) -> set[str]:
    """Return paths whose file content or existence changed."""
    paths = set(before) | set(after)

    return {
        path
        for path in paths
        if before.get(path) != after.get(path)
    }


def file_digest(path: Path) -> str | None:
    if not path.exists():
        return None
    return sha256(path.read_bytes()).hexdigest()


def require_nonempty(path: Path) -> None:
    if not path.exists():
        raise RuntimeError(f"Required artifact missing: {path}")
    if not path.read_text(encoding="utf-8").strip():
        raise RuntimeError(f"Required artifact is empty: {path}")


def snapshot(paths: list[Path]) -> dict[Path, str | None]:
    return {path: file_digest(path) for path in paths}


def assert_unchanged(before: dict[Path, str | None]) -> None:
    changed = [
        path
        for path, digest in before.items()
        if file_digest(path) != digest
    ]
    if changed:
        names = ", ".join(str(path) for path in changed)
        raise RuntimeError(f"Protected artifact changed: {names}")
