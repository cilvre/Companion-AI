import shutil
from unittest.mock import patch

import pytest

from harness.config import HarnessConfig
from harness.runner import Harness


TIMESTAMP = "2026-09-14T00:30:00.123456+00:00"
SANITIZED = TIMESTAMP.replace(":", "-")


def make_harness(tmp_path):
    root = tmp_path / "repo"
    config = HarnessConfig(root=root)
    config.orchestrator_dir.mkdir(parents=True)

    harness = Harness.__new__(Harness)
    harness.config = config

    return harness, config


def test_rotation_backs_up_then_removes_role_artifacts(tmp_path):
    harness, config = make_harness(tmp_path)

    config.task_path.write_text(
        "current task",
        encoding="utf-8",
    )
    config.plan_path.write_text(
        "old plan",
        encoding="utf-8",
    )
    config.implementation_path.write_text(
        "old implementation",
        encoding="utf-8",
    )
    config.review_path.write_text(
        "old review",
        encoding="utf-8",
    )

    harness._rotate_previous_role_artifacts(TIMESTAMP)

    # task.md is authoritative input and must survive rotation.
    assert config.task_path.read_text(
        encoding="utf-8"
    ) == "current task"

    # Previous-run role artifacts must no longer be visible to agents.
    assert not config.plan_path.exists()
    assert not config.implementation_path.exists()
    assert not config.review_path.exists()

    expected = {
        "plan.md": "old plan",
        "implementation.md": "old implementation",
        "review.md": "old review",
    }

    for name, content in expected.items():
        backup = (
            config.history_dir
            / f"{SANITIZED}_{name}"
        )
        assert backup.is_file()
        assert backup.read_text(
            encoding="utf-8"
        ) == content


def test_rotation_with_no_prior_artifacts_is_noop(tmp_path):
    harness, config = make_harness(tmp_path)

    config.task_path.write_text(
        "current task",
        encoding="utf-8",
    )

    harness._rotate_previous_role_artifacts(TIMESTAMP)

    assert config.task_path.exists()
    assert not config.plan_path.exists()
    assert not config.implementation_path.exists()
    assert not config.review_path.exists()


def test_backup_failure_removes_no_live_artifacts(tmp_path):
    harness, config = make_harness(tmp_path)

    config.plan_path.write_text(
        "old plan",
        encoding="utf-8",
    )
    config.implementation_path.write_text(
        "old implementation",
        encoding="utf-8",
    )
    config.review_path.write_text(
        "old review",
        encoding="utf-8",
    )

    real_copy2 = shutil.copy2

    def fail_on_implementation(src, dst, *args, **kwargs):
        if src.name == "implementation.md":
            raise OSError("simulated backup failure")

        return real_copy2(
            src,
            dst,
            *args,
            **kwargs,
        )

    with patch(
        "harness.runner.shutil.copy2",
        side_effect=fail_on_implementation,
    ):
        with pytest.raises(
            RuntimeError,
            match="Failed to backup",
        ):
            harness._rotate_previous_role_artifacts(
                TIMESTAMP
            )

    # Rotation is all-or-nothing with respect to deleting live artifacts.
    assert config.plan_path.read_text(
        encoding="utf-8"
    ) == "old plan"
    assert config.implementation_path.read_text(
        encoding="utf-8"
    ) == "old implementation"
    assert config.review_path.read_text(
        encoding="utf-8"
    ) == "old review"


def test_corrupt_backup_prevents_live_artifact_removal(tmp_path):
    harness, config = make_harness(tmp_path)

    config.plan_path.write_text(
        "old plan",
        encoding="utf-8",
    )

    real_copy2 = shutil.copy2

    def corrupt_copy(src, dst, *args, **kwargs):
        result = real_copy2(
            src,
            dst,
            *args,
            **kwargs,
        )
        dst.write_text(
            "corrupt backup",
            encoding="utf-8",
        )
        return result

    with patch(
        "harness.runner.shutil.copy2",
        side_effect=corrupt_copy,
    ):
        with pytest.raises(
            RuntimeError,
            match="backup verification failed",
        ):
            harness._rotate_previous_role_artifacts(
                TIMESTAMP
            )

    assert config.plan_path.read_text(
        encoding="utf-8"
    ) == "old plan"


def test_history_directory_is_outside_agent_repository(tmp_path):
    harness, config = make_harness(tmp_path)

    assert not config.history_dir.is_relative_to(
        config.root.resolve()
    )

    assert config.history_dir == (
        tmp_path
        / ".companion-harness-history"
        / "companion-ai"
    )


def test_legacy_history_is_migrated_outside_repository(tmp_path):
    harness, config = make_harness(tmp_path)

    legacy = config.legacy_history_dir
    legacy.mkdir(parents=True)

    (legacy / "old_plan.md").write_text(
        "historical plan",
        encoding="utf-8",
    )
    (legacy / "old_review.md").write_text(
        "historical review",
        encoding="utf-8",
    )

    harness._migrate_legacy_history()

    assert not legacy.exists()

    assert (
        config.history_dir / "old_plan.md"
    ).read_text(
        encoding="utf-8"
    ) == "historical plan"

    assert (
        config.history_dir / "old_review.md"
    ).read_text(
        encoding="utf-8"
    ) == "historical review"

    assert not config.history_dir.is_relative_to(
        config.root.resolve()
    )


def test_history_directory_is_stable_across_repository_rename(tmp_path):
    old_config = HarnessConfig(
        root=tmp_path / "ava-companion",
    )
    new_config = HarnessConfig(
        root=tmp_path / "companion-ai",
    )

    expected = (
        tmp_path
        / ".companion-harness-history"
        / "companion-ai"
    )

    assert old_config.history_dir == expected
    assert new_config.history_dir == expected


def test_ava_external_history_is_migrated(tmp_path):
    root = tmp_path / "ava-companion"
    config = HarnessConfig(root=root)
    config.orchestrator_dir.mkdir(parents=True)

    harness = Harness.__new__(Harness)
    harness.config = config

    legacy = (
        tmp_path
        / ".ava-harness-history"
        / "ava-companion"
    )
    legacy.mkdir(parents=True)

    (legacy / "old_plan.md").write_text(
        "historical plan",
        encoding="utf-8",
    )
    (legacy / "old_review.md").write_text(
        "historical review",
        encoding="utf-8",
    )

    harness._migrate_legacy_history()

    assert not legacy.exists()

    assert (
        config.history_dir / "old_plan.md"
    ).read_text(
        encoding="utf-8"
    ) == "historical plan"

    assert (
        config.history_dir / "old_review.md"
    ).read_text(
        encoding="utf-8"
    ) == "historical review"


def test_old_companion_history_key_is_migrated(tmp_path):
    root = tmp_path / "companion-ai"
    config = HarnessConfig(root=root)
    config.orchestrator_dir.mkdir(parents=True)

    harness = Harness.__new__(Harness)
    harness.config = config

    legacy = (
        tmp_path
        / ".companion-harness-history"
        / "ava-companion"
    )
    legacy.mkdir(parents=True)

    (legacy / "old_implementation.md").write_text(
        "historical implementation",
        encoding="utf-8",
    )

    harness._migrate_legacy_history()

    assert not legacy.exists()

    assert (
        config.history_dir / "old_implementation.md"
    ).read_text(
        encoding="utf-8"
    ) == "historical implementation"


def test_history_migration_reuses_identical_existing_artifact(tmp_path):
    root = tmp_path / "ava-companion"
    config = HarnessConfig(root=root)
    config.orchestrator_dir.mkdir(parents=True)

    harness = Harness.__new__(Harness)
    harness.config = config

    legacy = (
        tmp_path
        / ".ava-harness-history"
        / "ava-companion"
    )
    legacy.mkdir(parents=True)

    source = legacy / "same_plan.md"
    source.write_text(
        "same historical plan",
        encoding="utf-8",
    )

    config.history_dir.mkdir(parents=True)
    destination = config.history_dir / source.name
    destination.write_text(
        "same historical plan",
        encoding="utf-8",
    )

    harness._migrate_legacy_history()

    assert not legacy.exists()
    assert destination.read_text(
        encoding="utf-8"
    ) == "same historical plan"


def test_history_migration_rejects_conflicting_artifact(tmp_path):
    root = tmp_path / "ava-companion"
    config = HarnessConfig(root=root)
    config.orchestrator_dir.mkdir(parents=True)

    harness = Harness.__new__(Harness)
    harness.config = config

    legacy = (
        tmp_path
        / ".ava-harness-history"
        / "ava-companion"
    )
    legacy.mkdir(parents=True)

    source = legacy / "conflicting_plan.md"
    source.write_text(
        "old historical plan",
        encoding="utf-8",
    )

    config.history_dir.mkdir(parents=True)
    destination = config.history_dir / source.name
    destination.write_text(
        "different historical plan",
        encoding="utf-8",
    )

    with pytest.raises(
        RuntimeError,
        match="Artifact history migration collision",
    ):
        harness._migrate_legacy_history()

    assert source.exists()
    assert source.read_text(
        encoding="utf-8"
    ) == "old historical plan"

    assert destination.read_text(
        encoding="utf-8"
    ) == "different historical plan"
