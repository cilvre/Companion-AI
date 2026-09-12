import subprocess
import sys
from pathlib import Path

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
    assert "Ava Memory Management Tool" in result.stdout
    assert "show this help message and exit" in result.stdout

def test_short_help_flag():
    # Test -h
    result = run_manage_memory(["-h"])
    assert result.returncode == 0
    assert "Ava Memory Management Tool" in result.stdout
    assert "show this help message and exit" in result.stdout

def test_invalid_argument():
    # Test an unsupported argument
    result = run_manage_memory(["--invalid"])
    assert result.returncode != 0
    assert "unrecognized arguments" in result.stderr

def test_no_args_enters_interactive_loop_and_quits(tmp_path):
    # To test no-args, we need a way to exit the interactive loop.
    # We can't easily provide input via subprocess.run for an interactive loop
    # unless we use something like pexpect or provide input via stdin.

    # Let's use subprocess.Popen to provide 'q' as input to quit immediately.
    import subprocess

    process = subprocess.Popen(
        [sys.executable, "manage_memory.py"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )

    stdout, stderr = process.communicate(input="q\n")

    assert process.returncode == 0
    assert "Ava Memory Management Tool" in stdout
    # Depending on whether there are pending memories, it will print either
    # "No pending memory proposals found." or the list of proposals.
    # Both are acceptable as they indicate it entered the loop.
    assert "No pending memory proposals found." in stdout or "Pending Proposals:" in stdout
