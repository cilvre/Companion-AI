import subprocess

import pytest

from app.compute_resources import (
    ComputeResourceUnavailable,
    NvidiaSmiResourceMonitor,
    ProcMeminfoSystemMemoryMonitor,
    SystemMemoryUnavailable,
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


def test_proc_meminfo_reports_total_and_available_ram():
    monitor = (
        ProcMeminfoSystemMemoryMonitor(
            read_text=(
                lambda _path: (
                    "MemTotal:       32768000 kB\n"
                    "MemFree:         1000000 kB\n"
                    "MemAvailable:   24576000 kB\n"
                )
            )
        )
    )

    value = monitor.snapshot()

    assert (
        value.total_ram_bytes
        == 32768000 * 1024
    )

    assert (
        value.available_ram_bytes
        == 24576000 * 1024
    )


def test_proc_meminfo_does_not_use_memfree_as_available():
    monitor = (
        ProcMeminfoSystemMemoryMonitor(
            read_text=(
                lambda _path: (
                    "MemTotal:       10000 kB\n"
                    "MemFree:         9000 kB\n"
                    "MemAvailable:    4000 kB\n"
                )
            )
        )
    )

    assert (
        monitor
        .snapshot()
        .available_ram_bytes
        == 4000 * 1024
    )


def test_proc_meminfo_requires_memavailable():
    monitor = (
        ProcMeminfoSystemMemoryMonitor(
            read_text=(
                lambda _path: (
                    "MemTotal:       10000 kB\n"
                )
            )
        )
    )

    with pytest.raises(
        SystemMemoryUnavailable,
        match="MemAvailable",
    ):
        monitor.snapshot()


def test_proc_meminfo_rejects_unknown_memory_unit():
    monitor = (
        ProcMeminfoSystemMemoryMonitor(
            read_text=(
                lambda _path: (
                    "MemTotal:       10000 MB\n"
                    "MemAvailable:    4000 MB\n"
                )
            )
        )
    )

    with pytest.raises(
        SystemMemoryUnavailable,
        match="could not be parsed",
    ):
        monitor.snapshot()


def test_proc_meminfo_read_failure_is_reported():
    def failed(
        _path,
    ):
        raise OSError(
            "not available"
        )

    monitor = (
        ProcMeminfoSystemMemoryMonitor(
            read_text=failed
        )
    )

    with pytest.raises(
        SystemMemoryUnavailable,
        match="telemetry is unavailable",
    ):
        monitor.snapshot()


def test_multi_gpu_snapshots_report_all_resources():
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

    values = monitor.snapshots()

    assert [
        value.resource_id
        for value in values
    ] == [
        "nvidia:GPU-a",
        "nvidia:GPU-b",
    ]

    assert [
        value.display_name
        for value in values
    ] == [
        "First",
        "Second",
    ]

    assert [
        value.free_vram_bytes
        for value in values
    ] == [
        4096 * MIB,
        14336 * MIB,
    ]


def test_selected_gpu_snapshots_report_only_selected_resource():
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

    values = monitor.snapshots()

    assert len(values) == 1

    assert (
        values[0].resource_id
        == "nvidia:GPU-b"
    )

    assert (
        values[0].free_vram_bytes
        == 14336 * MIB
    )


def test_linux_pci_accelerator_discovery_finds_mixed_vendor_gpus(
    tmp_path,
):
    from app.compute_resources import (
        LinuxPciAcceleratorDiscovery,
    )

    root = (
        tmp_path
        / "devices"
    )

    root.mkdir()

    def device(
        address,
        *,
        vendor,
        device_id,
        class_code,
        driver=None,
    ):
        value = (
            root
            / address
        )

        value.mkdir()

        (
            value
            / "vendor"
        ).write_text(
            vendor,
            encoding="utf-8",
        )

        (
            value
            / "device"
        ).write_text(
            device_id,
            encoding="utf-8",
        )

        (
            value
            / "class"
        ).write_text(
            class_code,
            encoding="utf-8",
        )

        if driver is not None:
            driver_root = (
                tmp_path
                / "drivers"
                / driver
            )

            driver_root.mkdir(
                parents=True,
                exist_ok=True,
            )

            (
                value
                / "driver"
            ).symlink_to(
                driver_root,
                target_is_directory=True,
            )

    device(
        "0000:00:02.0",
        vendor="0x8086\n",
        device_id="0xa788\n",
        class_code="0x030000\n",
        driver="i915",
    )

    device(
        "0000:01:00.0",
        vendor="0x10de\n",
        device_id="0x28b8\n",
        class_code="0x030000\n",
        driver="nvidia",
    )

    device(
        "0000:02:00.0",
        vendor="0x1002\n",
        device_id="0x744c\n",
        class_code="0x030200\n",
        driver="amdgpu",
    )

    device(
        "0000:03:00.0",
        vendor="0x8086\n",
        device_id="0x1234\n",
        class_code="0x020000\n",
        driver="e1000e",
    )

    values = (
        LinuxPciAcceleratorDiscovery(
            root
        )
        .discover()
    )

    assert [
        value.backend
        for value in values
    ] == [
        "intel",
        "nvidia",
        "amd",
    ]

    assert [
        value.pci_address
        for value in values
    ] == [
        "0000:00:02.0",
        "0000:01:00.0",
        "0000:02:00.0",
    ]

    assert [
        value.driver
        for value in values
    ] == [
        "i915",
        "nvidia",
        "amdgpu",
    ]

    assert [
        value.vendor_id
        for value in values
    ] == [
        "0x8086",
        "0x10de",
        "0x1002",
    ]


def test_linux_pci_accelerator_discovery_missing_root_is_unavailable(
    tmp_path,
):
    import pytest

    from app.compute_resources import (
        AcceleratorDiscoveryUnavailable,
        LinuxPciAcceleratorDiscovery,
    )

    with pytest.raises(
        AcceleratorDiscoveryUnavailable,
        match="discovery is unavailable",
    ):
        (
            LinuxPciAcceleratorDiscovery(
                tmp_path
                / "missing"
            )
            .discover()
        )
