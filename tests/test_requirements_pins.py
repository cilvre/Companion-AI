"""Platform-scoped torch pins guard (milestone 13/16).

The +cpu wheels exist for Linux x86_64 and Windows amd64 but not macOS;
macOS must take the plain PyPI wheel (MPS built in). These pins keep the
multi-gigabyte CUDA runtime out of the venv on every platform.
"""

from pathlib import Path

import pytest

REQUIREMENTS = Path(__file__).resolve().parents[1] / "requirements.txt"


def _pins(package):
    pins = {}
    for line in REQUIREMENTS.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ";" in line:
            spec, marker = line.split(";", 1)
        else:
            spec, marker = line, ""
        name = spec.split("==")[0].strip()
        if name == package:
            pins[marker.strip().strip('"').split('"')[1] if '"' in marker else marker.strip()] = spec
    return pins


@pytest.mark.parametrize("package", ["torch", "torchaudio"])
def test_torch_pins_cover_all_three_platforms(package):
    pins = _pins(package)
    assert set(pins) == {"linux", "darwin", "win32"}, pins


@pytest.mark.parametrize("package", ["torch", "torchaudio"])
def test_cpu_wheels_used_where_available(package):
    pins = _pins(package)
    assert "+cpu" in pins["linux"]
    assert "+cpu" in pins["win32"]
    assert "+cpu" not in pins["darwin"]


@pytest.mark.parametrize("package", ["torch", "torchaudio"])
def test_cpu_pin_versions_match_across_platforms(package):
    def version(spec):
        return spec.split("==")[1].replace("+cpu", "")

    pins = _pins(package)
    assert version(pins["linux"]) == version(pins["win32"])
