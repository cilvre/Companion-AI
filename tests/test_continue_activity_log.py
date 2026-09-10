from harness.agents import _read_continue_activity


def test_continue_activity_filters_noise_and_keeps_operations(
    tmp_path,
):
    log_path = tmp_path / "cn.log"
    log_path.write_text("old log content\n")
    offset = log_path.stat().st_size

    with log_path.open("a") as handle:
        handle.write(
            '2026-09-10 [abc] [debug]: Received chunk '
            '{"chunkCount":1}\n'
        )
        handle.write(
            "2026-09-10 [abc] [debug]: "
            "Starting conversation iteration\n"
        )
        handle.write(
            '2026-09-10 [abc] [debug]: Executing tool '
            '{"name":"Read","arguments":{"filepath":"app/test.py"}}\n'
        )
        handle.write(
            '2026-09-10 [abc] [debug]: '
            'Tool execution completed '
            '{"toolName":"Read","resultLength":123}\n'
        )

    new_offset, lines = _read_continue_activity(
        log_path,
        offset,
    )

    assert new_offset == log_path.stat().st_size
    assert len(lines) == 3
    assert "Starting conversation iteration" in lines[0]
    assert "Executing tool" in lines[1]
    assert "Tool execution completed" in lines[2]
    assert all("Received chunk" not in line for line in lines)


def test_continue_activity_waits_for_complete_line(tmp_path):
    log_path = tmp_path / "cn.log"
    log_path.write_bytes(
        b"2026-09-10 [abc] [debug]: "
        b"Starting conversation iteration"
    )

    offset, lines = _read_continue_activity(log_path, 0)

    assert offset == 0
    assert lines == []

    with log_path.open("ab") as handle:
        handle.write(b"\n")

    offset, lines = _read_continue_activity(
        log_path,
        offset,
    )

    assert offset == log_path.stat().st_size
    assert len(lines) == 1
    assert "Starting conversation iteration" in lines[0]


def test_continue_activity_handles_log_truncation(tmp_path):
    log_path = tmp_path / "cn.log"
    log_path.write_text("x" * 500)
    old_offset = log_path.stat().st_size

    log_path.write_text(
        "2026-09-10 [new] [debug]: "
        "Starting conversation iteration\n"
    )

    new_offset, lines = _read_continue_activity(
        log_path,
        old_offset,
    )

    assert new_offset == log_path.stat().st_size
    assert len(lines) == 1
    assert "Starting conversation iteration" in lines[0]
