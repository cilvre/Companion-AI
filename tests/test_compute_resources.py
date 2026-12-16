import subprocess

import pytest

from app.compute_resources import (
    ComputeResourceUnavailable,
    DarwinSystemMemoryMonitor,
    NvidiaSmiResourceMonitor,
    ProcMeminfoSystemMemoryMonitor,
    SystemMemoryUnavailable,
    WindowsSystemMemoryMonitor,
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


import sys
import pytest
@pytest.mark.skipif(sys.platform != "linux", reason="Linux-only: patches Linux telemetry monitors / sysfs fixtures")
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


VM_STAT_SAMPLE = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                                    22306.
Pages active:                                 529837.
Pages inactive:                               520129.
Pages speculative:                              7029.
Pages throttled:                                   0.
Pages wired down:                             392172.
Pages purgeable:                               12950.
"Translation faults":                     1433318663.
Pages copy-on-write:                       160657579.
Pages zero filled:                         470937365.
Pages reactivated:                           1770623.
Pages purged:                               11106584.
File-backed pages:                            255301.
Anonymous pages:                              801694.
Pages stored in compressor:                   724451.
Pages occupied by compressor:                 584201.
Decompressions:                              3188937.
Compressions:                                5066091.
Pageins:                                    30710819.
Pageouts:                                      60557.
Swapins:                                           0.
Swapouts:                                          0.
"""


def darwin_runner_for(
    memsize,
    vm_stat_output,
):
    def run(
        command,
        *,
        capture_output,
        text,
        check,
    ):
        assert capture_output is True
        assert text is True
        assert check is True

        if command[:2] == ["sysctl", "-n"]:
            assert command[2] == "hw.memsize"
            return Completed(
                f"{memsize}\n"
            )

        assert command == ["vm_stat"]
        return Completed(
            vm_stat_output
        )

    return run


def test_darwin_memory_monitor_reports_total_and_available_ram():
    monitor = (
        DarwinSystemMemoryMonitor(
            run=darwin_runner_for(
                34359738368,
                VM_STAT_SAMPLE,
            )
        )
    )

    value = monitor.snapshot()

    assert (
        value.total_ram_bytes
        == 34359738368
    )

    expected_pages = (
        22306
        + 520129
        + 7029
        + 12950
    )

    assert (
        value.available_ram_bytes
        == expected_pages * 16384
    )


def test_darwin_memory_monitor_excludes_wired_and_compressor():
    monitor = (
        DarwinSystemMemoryMonitor(
            run=darwin_runner_for(
                100 * 16384,
                VM_STAT_SAMPLE,
            )
        )
    )

    value = monitor.snapshot()

    # available (free+inactive+spec+purgeable) exceeds the tiny total;
    # the snapshot must clamp rather than raise or overstate.
    assert (
        value.available_ram_bytes
        == value.total_ram_bytes
    )


def test_darwin_memory_monitor_requires_page_size_line():
    monitor = (
        DarwinSystemMemoryMonitor(
            run=darwin_runner_for(
                1024,
                "Pages free: 1.\n",
            )
        )
    )

    with pytest.raises(
        SystemMemoryUnavailable
    ):
        monitor.snapshot()


def test_darwin_memory_monitor_requires_all_page_keys():
    monitor = (
        DarwinSystemMemoryMonitor(
            run=darwin_runner_for(
                1024,
                (
                    "Mach Virtual Memory Statistics:"
                    " (page size of 4096 bytes)\n"
                    "Pages free: 10.\n"
                ),
            )
        )
    )

    with pytest.raises(
        SystemMemoryUnavailable
    ):
        monitor.snapshot()


def test_darwin_memory_monitor_rejects_bad_memsize():
    monitor = (
        DarwinSystemMemoryMonitor(
            run=darwin_runner_for(
                "not-a-number",
                VM_STAT_SAMPLE,
            )
        )
    )

    with pytest.raises(
        SystemMemoryUnavailable
    ):
        monitor.snapshot()


def test_darwin_memory_monitor_reports_missing_commands():
    def run(
        command,
        **_kwargs,
    ):
        raise OSError(
            "command not found"
        )

    monitor = (
        DarwinSystemMemoryMonitor(
            run=run
        )
    )

    with pytest.raises(
        SystemMemoryUnavailable
    ):
        monitor.snapshot()


def test_windows_memory_monitor_reports_total_and_available_ram():
    monitor = WindowsSystemMemoryMonitor(
        query=lambda: (34359738368, 17179869184)
    )

    value = monitor.snapshot()

    assert value.total_ram_bytes == 34359738368
    assert value.available_ram_bytes == 17179869184


def test_windows_memory_monitor_clamps_available_above_total():
    monitor = WindowsSystemMemoryMonitor(
        query=lambda: (1000, 5000)
    )

    value = monitor.snapshot()

    assert value.available_ram_bytes == value.total_ram_bytes


def test_windows_memory_monitor_rejects_non_positive_total():
    monitor = WindowsSystemMemoryMonitor(query=lambda: (0, 0))

    with pytest.raises(SystemMemoryUnavailable):
        monitor.snapshot()


def test_windows_memory_monitor_rejects_negative_available():
    monitor = WindowsSystemMemoryMonitor(query=lambda: (1000, -1))

    with pytest.raises(SystemMemoryUnavailable):
        monitor.snapshot()


def test_windows_memory_monitor_reports_query_failure():
    def boom():
        raise OSError("GlobalMemoryStatusEx failed")

    monitor = WindowsSystemMemoryMonitor(query=boom)

    with pytest.raises(SystemMemoryUnavailable):
        monitor.snapshot()


def test_windows_memory_monitor_requires_callable_query():
    with pytest.raises(TypeError):
        WindowsSystemMemoryMonitor(query="not-callable")
