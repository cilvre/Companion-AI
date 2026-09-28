from harness.config import HarnessConfig
from harness.runner import Harness


def test_review_and_repair_use_role_specific_protected_paths(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(
        "harness.runner.status",
        lambda root: "",
    )

    monkeypatch.setattr(
        "harness.runner.baseline",
        lambda root: "baseline",
    )

    config = HarnessConfig(
        root=tmp_path,
        test_command="true",
    )

    harness = Harness(config)

    config.task_path.write_text(
        "task\n",
        encoding="utf-8",
    )

    calls = []
    review_count = 0

    def fake_run_role(
        role,
        prompt,
        protected,
    ):
        nonlocal review_count

        protected_relative = {
            path.relative_to(
                config.root
            ).as_posix()
            for path in protected
        }

        calls.append(
            (
                role,
                protected_relative,
            )
        )

        if role == "ORCHESTRATOR":
            config.plan_path.write_text(
                "plan\n",
                encoding="utf-8",
            )

        elif role == "CODER":
            config.implementation_path.write_text(
                "implementation\n",
                encoding="utf-8",
            )

        elif role == "REVIEWER":
            review_count += 1

            verdict = (
                "FAIL"
                if review_count == 1
                else "PASS"
            )

            config.review_path.write_text(
                f"VERDICT: {verdict}\n",
                encoding="utf-8",
            )

        elif role == "REPAIR_CODER":
            config.implementation_path.write_text(
                "repaired implementation\n",
                encoding="utf-8",
            )

    monkeypatch.setattr(
        harness,
        "run_role",
        fake_run_role,
    )

    monkeypatch.setattr(
        harness,
        "_build_coder_prompt",
        lambda: "coder prompt",
    )

    if hasattr(
        harness,
        "_build_repair_prompt",
    ):
        monkeypatch.setattr(
            harness,
            "_build_repair_prompt",
            lambda: "repair prompt",
        )

    monkeypatch.setattr(
        harness,
        "test_gate",
        lambda: True,
    )

    result = harness.run()

    assert result == 0
    assert (
        harness.state["repair_iterations"]
        == 1
    )

    reviewer_calls = [
        protected
        for role, protected in calls
        if role == "REVIEWER"
    ]

    repair_calls = [
        protected
        for role, protected in calls
        if role == "REPAIR_CODER"
    ]

    expected_reviewer = {
        ".orchestrator/task.md",
        ".orchestrator/plan.md",
        ".orchestrator/implementation.md",
    }

    expected_repair = {
        ".orchestrator/task.md",
        ".orchestrator/plan.md",
        ".orchestrator/review.md",
    }

    assert reviewer_calls == [
        expected_reviewer,
        expected_reviewer,
    ]

    assert repair_calls == [
        expected_repair,
    ]

    assert (
        ".orchestrator/implementation.md"
        not in repair_calls[0]
    )

    assert (
        ".orchestrator/review.md"
        in repair_calls[0]
    )
