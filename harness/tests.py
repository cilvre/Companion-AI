from dataclasses import dataclass
import subprocess
from pathlib import Path


@dataclass(frozen=True)
class TestResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def passed(self) -> bool:
        return self.returncode == 0


def run_tests(root: Path, command: str) -> TestResult:
    result = subprocess.run(
        command,
        cwd=root,
        shell=True,
        text=True,
        capture_output=True,
    )
    return TestResult(result.returncode, result.stdout, result.stderr)
