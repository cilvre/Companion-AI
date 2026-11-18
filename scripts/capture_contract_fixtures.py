#!/usr/bin/env python3
"""Re-baseline contract fixtures against the current stdlib servers."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

env = dict(os.environ, CAPTURE_CONTRACTS="1")

sys.exit(
    subprocess.call(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/test_contract_capture.py",
            "-q",
            "-s",
        ],
        cwd=ROOT,
        env=env,
    )
)
