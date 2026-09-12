import subprocess
from pathlib import Path

import pytest

from harness.config import HarnessConfig
from harness.runner import Harness


ROLE_ARTIFACTS = (
    ".orchestrator/plan.md",
    ".orchestrator/implementation.md",
    ".orchestrator/review.md",
)


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def make_repo(root: Path) -> HarnessConfig:
    git(root, "init", "-q")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Harness Test")

    orch = root / ".orchestrator"
    orch.mkdir()

    (orch / "task.md").write_text(
        "baseline task\n",
        encoding="utf-8",
    )
    (orch / "plan.md").write_text(
        "baseline plan\n",
        encoding="utf-8",
    )
    (orch / "implementation.md").write_text(
        "baseline implementation\n",
        encoding="utf-8",
    )
    (orch / "review.md").write_text(
        "baseline review\n",
        encoding="utf-8",
    )

    (root / "source.py").write_text(
        "VALUE = 1\n",
        encoding="utf-8",
    )

    git(root, "add", ".")
    git(root, "commit", "-qm", "baseline")

    return HarnessConfig(root=root)


@pytest.mark.parametrize("relative_path", ROLE_ARTIFACTS)
def test_h0_allows_dirty_role_artifact(
    tmp_path: Path,
    relative_path: str,
):
    config = make_repo(tmp_path)

    path = tmp_path / relative_path
    path.write_text(
        path.read_text(encoding="utf-8") + "dirty\n",
        encoding="utf-8",
    )

    Harness(config)


def test_h0_allows_all_dirty_role_artifacts(tmp_path: Path):
    config = make_repo(tmp_path)

    for relative_path in ROLE_ARTIFACTS:
        path = tmp_path / relative_path
        path.write_text(
            path.read_text(encoding="utf-8") + "dirty\n",
            encoding="utf-8",
        )

    Harness(config)


def test_h0_allows_staged_role_artifact(tmp_path: Path):
    config = make_repo(tmp_path)

    plan = tmp_path / ".orchestrator" / "plan.md"
    plan.write_text("staged plan\n", encoding="utf-8")
    git(tmp_path, "add", ".orchestrator/plan.md")

    Harness(config)


def test_h0_rejects_dirty_task(tmp_path: Path):
    config = make_repo(tmp_path)

    task = tmp_path / ".orchestrator" / "task.md"
    task.write_text("dirty task\n", encoding="utf-8")

    with pytest.raises(
        RuntimeError,
        match=r"\.orchestrator/task\.md",
    ):
        Harness(config)


def test_h0_rejects_staged_task(tmp_path: Path):
    config = make_repo(tmp_path)

    task = tmp_path / ".orchestrator" / "task.md"
    task.write_text("staged dirty task\n", encoding="utf-8")
    git(tmp_path, "add", ".orchestrator/task.md")

    with pytest.raises(
        RuntimeError,
        match=r"\.orchestrator/task\.md",
    ):
        Harness(config)


def test_h0_rejects_dirty_source(tmp_path: Path):
    config = make_repo(tmp_path)

    source = tmp_path / "source.py"
    source.write_text("VALUE = 2\n", encoding="utf-8")

    with pytest.raises(
        RuntimeError,
        match="source.py",
    ):
        Harness(config)


def test_h0_rejects_source_even_when_role_artifact_is_dirty(
    tmp_path: Path,
):
    config = make_repo(tmp_path)

    plan = tmp_path / ".orchestrator" / "plan.md"
    plan.write_text("dirty plan\n", encoding="utf-8")

    source = tmp_path / "source.py"
    source.write_text("VALUE = 2\n", encoding="utf-8")

    with pytest.raises(
        RuntimeError,
        match="source.py",
    ):
        Harness(config)
