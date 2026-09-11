from unittest.mock import patch

from harness.config import HarnessConfig
from harness.runner import Harness


def test_coder_prompt_embeds_task_and_plan_once(tmp_path):
    orch = tmp_path / ".orchestrator"
    orch.mkdir()

    (orch / "task.md").write_text(
        "TASK_SENTINEL_123",
        encoding="utf-8",
    )
    (orch / "plan.md").write_text(
        "PLAN_SENTINEL_456",
        encoding="utf-8",
    )

    config = HarnessConfig(root=tmp_path)

    with patch(
        "harness.runner.baseline",
        return_value="abc123",
    ), patch(
        "harness.runner.status",
        return_value="",
    ):
        harness = Harness(config)

    prompt = harness._build_coder_prompt()

    assert prompt.count("TASK_SENTINEL_123") == 1
    assert prompt.count("PLAN_SENTINEL_456") == 1

    assert (
        "Do not read .orchestrator/task.md or "
        ".orchestrator/plan.md with tools."
        in prompt
    )
