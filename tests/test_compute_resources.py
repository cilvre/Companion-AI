import subprocess

import pytest

from app.compute_resources import (
    ComputeResourceUnavailable,
    NvidiaSmiResourceMonitor,
)


MIB = 1024 * 1024


class Completed:
    def __init__(
        self,
        stdout,
    ):
        self.stdout = stdout


def runner_for(
    stdout,
):
    def run(
        command,
        *,
        capture_output,
        text,
        check,
    ):
        assert command[0] == "nvidia-smi"
        assert capture_output is True
        assert text is True
        assert check is True

        return Completed(
            stdout
        )

    return run


def test_single_gpu_snapshot_uses_uuid_resource_identity():
    monitor = (
        NvidiaSmiResourceMonitor(
            run=runner_for(
                (
                    "0, GPU-abc, Example GPU, "
                    "8192, 4096, 4096\n"
                )
            )
        )
    )

    value = monitor.snapshot()

    assert (
        value.resource_id
        == "nvidia:GPU-abc"
    )

    assert (
        value.display_name
        == "Example GPU"
    )

    assert (
        value.total_vram_bytes
        == 8192 * MIB
    )

    assert (
        value.used_vram_bytes
        == 4096 * MIB
    )

    assert (
        value.free_vram_bytes
        == 4096 * MIB
    )


def test_multi_gpu_requires_explicit_selection():
    monitor = (
        NvidiaSmiResourceMonitor(
            run=runner_for(
                (
                    "0, GPU-a, First, "
                    "8192, 4096, 4096\n"
                    "1, GPU-b, Second, "
                    "16384, 2048, 14336\n"
                )
            )
        )
    )

    with pytest.raises(
        ComputeResourceUnavailable,
        match="Multiple NVIDIA GPUs",
    ):
        monitor.snapshot()


def test_multi_gpu_can_select_by_uuid():
    monitor = (
        NvidiaSmiResourceMonitor(
            gpu_identifier="GPU-b",
            run=runner_for(
                (
                    "0, GPU-a, First, "
                    "8192, 4096, 4096\n"
                    "1, GPU-b, Second, "
                    "16384, 2048, 14336\n"
                )
            ),
        )
    )

    value = monitor.snapshot()

    assert (
        value.resource_id
        == "nvidia:GPU-b"
    )

    assert (
        value.free_vram_bytes
        == 14336 * MIB
    )


def test_multi_gpu_can_select_by_index():
    monitor = (
        NvidiaSmiResourceMonitor(
            gpu_identifier="0",
            run=runner_for(
                (
                    "0, GPU-a, First, "
                    "8192, 4096, 4096\n"
                    "1, GPU-b, Second, "
                    "16384, 2048, 14336\n"
                )
            ),
        )
    )

    assert (
        monitor
        .snapshot()
        .resource_id
        == "nvidia:GPU-a"
    )


def test_missing_nvidia_smi_is_reported():
    def missing(
        _command,
        **_kwargs,
    ):
        raise FileNotFoundError(
            "nvidia-smi"
        )

    monitor = (
        NvidiaSmiResourceMonitor(
            run=missing
        )
    )

    with pytest.raises(
        ComputeResourceUnavailable,
        match="telemetry is unavailable",
    ):
        monitor.snapshot()


def test_failed_nvidia_smi_is_reported():
    def failed(
        _command,
        **_kwargs,
    ):
        raise subprocess.CalledProcessError(
            1,
            "nvidia-smi",
        )

    monitor = (
        NvidiaSmiResourceMonitor(
            run=failed
        )
    )

    with pytest.raises(
        ComputeResourceUnavailable,
        match="telemetry is unavailable",
    ):
        monitor.snapshot()


def test_malformed_nvidia_output_is_reported():
    monitor = (
        NvidiaSmiResourceMonitor(
            run=runner_for(
                "not,a,valid,row\n"
            )
        )
    )

    with pytest.raises(
        ComputeResourceUnavailable,
        match="could not be parsed",
    ):
        monitor.snapshot()
