import os
import subprocess
import sys
import io
from pathlib import Path

import pytest

from app.memory_storage import init_memory as init_memory_storage
from unittest.mock import patch
from contextlib import redirect_stdout
from manage_memory import main

def run_manage_memory(args):
    # We use sys.executable to ensure we use the same python interpreter
    cmd = [sys.executable, "manage_memory.py"] + args
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=5
    )

def test_help_flag():
    # Test --help
    result = run_manage_memory(["--help"])
    assert result.returncode == 0
    assert "Companion Memory Management Tool" in result.stdout
    assert "show this help message and exit" in result.stdout

def test_short_help_flag():
    # Test -h
    result = run_manage_memory(["-h"])
    assert result.returncode == 0
    assert "Companion Memory Management Tool" in result.stdout
    assert "show this help message and exit" in result.stdout

def test_invalid_argument():
    # Test an unsupported argument
    result = run_manage_memory(["--invalid"])
    assert result.returncode != 0
    assert "unrecognized arguments" in result.stderr

def test_no_args_enters_interactive_loop_and_quits(tmp_path):
    # Subprocesses do not inherit pytest monkeypatches, so give the
    # CLI its own isolated companion data home and initialized DB.
    data_home = tmp_path / "data"
    definitions_dir = (
        tmp_path
        / "definitions"
    )

    # Self-contained minimal definition: ava exited git
    # (2026-12-09), so the repo no longer ships a copy to borrow.
    definition = definitions_dir / "ava"
    definition.mkdir(parents=True)
    (definition / "companion.toml").write_text(
        'id = "ava"\ndisplay_name = "Ava"\n\n'
        '[prompt]\nfile = "prompt.md"\n',
        encoding="utf-8",
    )
    (definition / "prompt.md").write_text(
        "You are Ava.", encoding="utf-8"
    )

    test_db = (
        data_home
        / "companions"
        / "ava"
        / "memory.db"
    )

    init_memory_storage(test_db)

    env = os.environ.copy()
    env["COMPANION_DATA_HOME"] = str(data_home)
    env[
        "COMPANION_DEFINITIONS_DIR"
    ] = str(definitions_dir)

    # To test no-args, we need a way to exit the interactive loop.
    # We can't easily provide input via subprocess.run for an interactive loop
    # unless we use something like pexpect or provide input via stdin.

    # Let's use subprocess.Popen to provide 'q' as input to quit immediately.
    process = subprocess.Popen(
        [sys.executable, "manage_memory.py"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )

    stdout, stderr = process.communicate(input="q\n")

    assert process.returncode == 0
    assert "Companion Memory Management Tool" in stdout
    # Depending on whether there are pending memories, it will print either
    # "No pending memory proposals found." or the list of proposals.
    # Both are acceptable as they indicate it entered the loop.
    assert "No pending memory proposals found." in stdout or "Pending Proposals:" in stdout

def test_list_empty():
    with patch("sys.argv", ["manage_memory.py", "--list"]):
        with patch("manage_memory.get_pending_memory_records") as mock_get:
            mock_get.return_value = []
            f = io.StringIO()
            with redirect_stdout(f):
                main()
            assert "No pending memory proposals found." in f.getvalue()

def test_list_with_records():
    records = [
        ("companion", "1", "background", "home", "near the coast"),
        ("shared", "2", "preference", "color", "blue"),
    ]
    with patch("sys.argv", ["manage_memory.py", "--list"]):
        with patch("manage_memory.get_pending_memory_records") as mock_get:
            mock_get.return_value = records
            f = io.StringIO()
            with redirect_stdout(f):
                main()
            output = f.getvalue()
            assert "Pending Proposals:" in output
            for rec in records:
                source, mid, cat, key, val = rec
                assert f"ID: {mid} | Source: {source} | Category: {cat} | Key: {key} | Value: {val}" in output


def test_explicit_companion_selects_requested_profile(
    monkeypatch,
):
    from app.companion import CompanionProfile

    rowan = CompanionProfile(
        id="rowan",
        display_name="Rowan",
        definition_dir=Path(
            "/definitions/rowan"
        ),
        data_dir=Path(
            "/data/rowan"
        ),
    )

    ember = CompanionProfile(
        id="ember",
        display_name="Ember",
        definition_dir=Path(
            "/definitions/ember"
        ),
        data_dir=Path(
            "/data/ember"
        ),
    )

    monkeypatch.setattr(
        "manage_memory.discover_companions",
        lambda: [
            rowan,
            ember,
        ],
    )

    from manage_memory import (
        _management_companion,
    )

    assert (
        _management_companion(
            "ember"
        )
        is ember
    )


def test_multiple_companions_without_selection_fail_closed(
    monkeypatch,
):
    from app.companion import CompanionProfile

    rowan = CompanionProfile(
        id="rowan",
        display_name="Rowan",
        definition_dir=Path(
            "/definitions/rowan"
        ),
        data_dir=Path(
            "/data/rowan"
        ),
    )

    ember = CompanionProfile(
        id="ember",
        display_name="Ember",
        definition_dir=Path(
            "/definitions/ember"
        ),
        data_dir=Path(
            "/data/ember"
        ),
    )

    monkeypatch.setattr(
        "manage_memory.discover_companions",
        lambda: [
            rowan,
            ember,
        ],
    )

    monkeypatch.delenv(
        "COMPANION_ACTIVE_ID",
        raising=False,
    )

    from app.application_settings import (
        ApplicationSettings,
    )
    import manage_memory

    monkeypatch.setattr(
        manage_memory.APPLICATION_SETTINGS,
        "state",
        lambda: ApplicationSettings(),
    )

    from manage_memory import (
        _management_companion,
    )

    with pytest.raises(
        ValueError,
        match="--companion",
    ):
        _management_companion()
