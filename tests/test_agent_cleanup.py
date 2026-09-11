import sys
import threading
import time

from harness.agents import (
    run_agent,
    terminate_active_agents,
)


def test_external_cleanup_kills_agent_process_group(
    tmp_path,
):
    ready = tmp_path / "ready"
    survived = tmp_path / "child_survived"

    child_code = (
        "import time; "
        "time.sleep(1.5); "
        f"open({str(survived)!r}, 'w').close()"
    )

    parent_code = (
        "import subprocess, sys, time; "
        "subprocess.Popen("
        "[sys.executable, '-c', "
        f"{child_code!r}]); "
        f"open({str(ready)!r}, 'w').close(); "
        "time.sleep(30)"
    )

    result_holder = []

    def worker():
        result_holder.append(
            run_agent(
                root=tmp_path,
                command=[
                    sys.executable,
                    "-c",
                    parent_code,
                ],
                stage_timeout_seconds=30,
                poll_seconds=0.05,
            )
        )

    thread = threading.Thread(
        target=worker,
    )
    thread.start()

    deadline = time.monotonic() + 5

    while (
        not ready.exists()
        and time.monotonic() < deadline
    ):
        time.sleep(0.05)

    assert ready.exists()

    terminate_active_agents()

    thread.join(timeout=5)

    assert not thread.is_alive()

    time.sleep(2)

    assert not survived.exists()
    assert result_holder
