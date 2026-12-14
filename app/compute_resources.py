from dataclasses import dataclass
import csv
import io
import re
from pathlib import Path
import subprocess
from typing import (
    Protocol,
    runtime_checkable,
)


_MIB = 1024 * 1024


def _required_text(
    value,
    *,
    field_name,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{field_name} must be a string"
        )

    value = value.strip()

    if not value:
        raise ValueError(
            f"{field_name} must not be blank"
        )

    return value


def _optional_text(
    value,
    *,
    field_name,
):
    if value is None:
        return None

    return _required_text(
        value,
        field_name=field_name,
    )


_PCI_ACCELERATOR_BACKENDS = {
    "0x10de": "nvidia",
    "0x1002": "amd",
    "0x8086": "intel",
}

_AMD_DEVICE_NAMES = {
    "0x66af": "AMD Radeon VII",
    "0x66a1": "AMD Radeon Pro VII",
    "0x67ff": "AMD Radeon Vega 64",
    "0x6879": "AMD Radeon Vega 56",
}

_BACKEND_DISPLAY_NAMES = {
    "nvidia": "NVIDIA",
    "amd": "AMD",
    "intel": "Intel",
}


class AcceleratorDiscoveryUnavailable(
    RuntimeError,
):
    pass


@dataclass(frozen=True)
class ComputeResourceSnapshot:
    """
    Current capacity of one concrete compute resource.

    resource_id is provider-neutral. For the NVIDIA implementation it is
    derived from the stable GPU UUID rather than from a web-service address.
    """

    resource_id: str
    display_name: str
    total_vram_bytes: int
    used_vram_bytes: int
    free_vram_bytes: int

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "resource_id",
            _required_text(
                self.resource_id,
                field_name="resource_id",
            ),
        )

        object.__setattr__(
            self,
            "display_name",
            _required_text(
                self.display_name,
                field_name="display_name",
            ),
        )

        for field_name in (
            "total_vram_bytes",
            "used_vram_bytes",
            "free_vram_bytes",
        ):
            value = getattr(
                self,
                field_name,
            )

            if (
                isinstance(
                    value,
                    bool,
                )
                or not isinstance(
                    value,
                    int,
                )
            ):
                raise TypeError(
                    f"{field_name} must be an integer"
                )

            if value < 0:
                raise ValueError(
                    f"{field_name} must not be negative"
                )

        if (
            self.used_vram_bytes
            > self.total_vram_bytes
        ):
            raise ValueError(
                "used_vram_bytes cannot exceed "
                "total_vram_bytes"
            )

        if (
            self.free_vram_bytes
            > self.total_vram_bytes
        ):
            raise ValueError(
                "free_vram_bytes cannot exceed "
                "total_vram_bytes"
            )


@dataclass(frozen=True)
class DetectedAccelerator:
    """
    One accelerator discovered from host hardware topology.

    Detection does not imply that usable accelerator-memory telemetry is
    available. Memory-fitment decisions continue to use only
    ComputeResourceSnapshot values.
    """

    backend: str
    pci_address: str
    display_name: str
    vendor_id: str
    device_id: str
    driver: str | None = None

    def __post_init__(
        self,
    ):
        backend = _required_text(
            self.backend,
            field_name="backend",
        ).lower()

        object.__setattr__(
            self,
            "backend",
            backend,
        )

        object.__setattr__(
            self,
            "pci_address",
            _required_text(
                self.pci_address,
                field_name="pci_address",
            ),
        )

        object.__setattr__(
            self,
            "display_name",
            _required_text(
                self.display_name,
                field_name="display_name",
            ),
        )

        object.__setattr__(
            self,
            "vendor_id",
            _required_text(
                self.vendor_id,
                field_name="vendor_id",
            ).lower(),
        )

        object.__setattr__(
            self,
            "device_id",
            _required_text(
                self.device_id,
                field_name="device_id",
            ).lower(),
        )

        object.__setattr__(
            self,
            "driver",
            _optional_text(
                self.driver,
                field_name="driver",
            ),
        )


class LinuxPciAcceleratorDiscovery:
    """
    Discover NVIDIA, AMD, and Intel display/3D controllers from Linux sysfs.

    This reports topology only. It does not infer dedicated memory, shared
    memory, provider ownership, workload residency, or process usage.
    """

    def __init__(
        self,
        root="/sys/bus/pci/devices",
    ):
        self.root = Path(
            root
        )

    def discover(
        self,
    ) -> tuple[
        DetectedAccelerator,
        ...,
    ]:
        try:
            devices = tuple(
                sorted(
                    self.root.iterdir(),
                    key=lambda value: (
                        value.name
                    ),
                )
            )
        except OSError as exc:
            raise AcceleratorDiscoveryUnavailable(
                "PCI accelerator discovery "
                "is unavailable"
            ) from exc

        discovered = []

        for device in devices:
            try:
                vendor_id = (
                    device.joinpath(
                        "vendor"
                    )
                    .read_text(
                        encoding="utf-8"
                    )
                    .strip()
                    .lower()
                )

                device_id = (
                    device.joinpath(
                        "device"
                    )
                    .read_text(
                        encoding="utf-8"
                    )
                    .strip()
                    .lower()
                )

                class_code = (
                    device.joinpath(
                        "class"
                    )
                    .read_text(
                        encoding="utf-8"
                    )
                    .strip()
                    .lower()
                )

            except (
                OSError,
                UnicodeError,
            ):
                continue

            backend = (
                _PCI_ACCELERATOR_BACKENDS
                .get(
                    vendor_id
                )
            )

            if backend is None:
                continue

            if not class_code.startswith(
                "0x03"
            ):
                continue

            driver = None

            try:
                driver_path = (
                    device.joinpath(
                        "driver"
                    )
                    .resolve(
                        strict=True
                    )
                )

                driver = (
                    driver_path.name
                )

            except (
                OSError,
                RuntimeError,
            ):
                pass

            display_vendor = (
                _BACKEND_DISPLAY_NAMES
                .get(
                    backend,
                    backend.upper(),
                )
            )

            discovered.append(
                DetectedAccelerator(
                    backend=backend,
                    pci_address=(
                        device.name
                    ),
                    display_name=(
                        display_vendor
                        + " GPU "
                        + device_id
                    ),
                    vendor_id=vendor_id,
                    device_id=device_id,
                    driver=driver,
                )
            )

        return tuple(
            discovered
        )


@dataclass(frozen=True)
class SystemMemorySnapshot:
    """
    Current local system-memory capacity.

    total_ram_bytes describes installed/usable system RAM. available_ram_bytes
    describes memory the operating system currently considers available for
    additional workloads.

    The difference is informational only. Companion AI does not infer which
    process owns memory that is currently unavailable.
    """

    total_ram_bytes: int
    available_ram_bytes: int

    def __post_init__(
        self,
    ):
        for field_name in (
            "total_ram_bytes",
            "available_ram_bytes",
        ):
            value = getattr(
                self,
                field_name,
            )

            if (
                isinstance(
                    value,
                    bool,
                )
                or not isinstance(
                    value,
                    int,
                )
            ):
                raise TypeError(
                    f"{field_name} must be an integer"
                )

            if value < 0:
                raise ValueError(
                    f"{field_name} must not be negative"
                )

        if self.total_ram_bytes <= 0:
            raise ValueError(
                "total_ram_bytes must be positive"
            )

        if (
            self.available_ram_bytes
            > self.total_ram_bytes
        ):
            raise ValueError(
                "available_ram_bytes cannot "
                "exceed total_ram_bytes"
            )


class SystemMemoryUnavailable(
    RuntimeError,
):
    pass


@runtime_checkable
class SystemMemoryMonitor(
    Protocol,
):
    def snapshot(
        self,
    ) -> SystemMemorySnapshot:
        ...


class ProcMeminfoSystemMemoryMonitor:
    """
    Read local Linux RAM telemetry from /proc/meminfo.

    This monitor reports machine facts only. It does not inspect processes,
    model servers, containers, or application ownership.
    """

    def __init__(
        self,
        path="/proc/meminfo",
        *,
        read_text=None,
    ):
        self.path = Path(
            path
        )

        if read_text is None:
            def read_text(
                value,
            ):
                return Path(
                    value
                ).read_text(
                    encoding="utf-8"
                )

        if not callable(
            read_text
        ):
            raise TypeError(
                "read_text must be callable"
            )

        self._read_text = (
            read_text
        )

    def snapshot(
        self,
    ) -> SystemMemorySnapshot:
        try:
            content = self._read_text(
                self.path
            )
        except (
            OSError,
            UnicodeError,
        ) as exc:
            raise SystemMemoryUnavailable(
                "System memory telemetry "
                "is unavailable"
            ) from exc

        if not isinstance(
            content,
            str,
        ):
            raise SystemMemoryUnavailable(
                "System memory telemetry "
                "could not be parsed"
            )

        wanted = {
            "MemTotal",
            "MemAvailable",
        }

        values = {}

        try:
            for line in (
                content.splitlines()
            ):
                key, separator, raw = (
                    line.partition(":")
                )

                if (
                    not separator
                    or key not in wanted
                ):
                    continue

                parts = raw.strip().split()

                if (
                    len(parts) != 2
                    or parts[1] != "kB"
                ):
                    raise ValueError(
                        "unexpected memory unit"
                    )

                value = int(
                    parts[0]
                )

                if value < 0:
                    raise ValueError(
                        "negative memory value"
                    )

                values[key] = value

        except (
            TypeError,
            ValueError,
        ) as exc:
            raise SystemMemoryUnavailable(
                "System memory telemetry "
                "could not be parsed"
            ) from exc

        missing = (
            wanted
            - set(values)
        )

        if missing:
            raise SystemMemoryUnavailable(
                "System memory telemetry is "
                "missing: "
                + ", ".join(
                    sorted(
                        missing
                    )
                )
            )

        try:
            return SystemMemorySnapshot(
                total_ram_bytes=(
                    values["MemTotal"]
                    * 1024
                ),
                available_ram_bytes=(
                    values["MemAvailable"]
                    * 1024
                ),
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise SystemMemoryUnavailable(
                "System memory telemetry "
                "could not be parsed"
            ) from exc


class DarwinSystemMemoryMonitor:
    """
    Read local macOS RAM telemetry through sysctl and vm_stat.

    This monitor reports machine facts only. It does not inspect processes,
    model servers, containers, or application ownership.

    total_ram_bytes comes from `sysctl hw.memsize`. macOS exposes no
    MemAvailable equivalent, so available_ram_bytes is estimated from the
    free, inactive, speculative, and purgeable page counts reported by
    `vm_stat`. Pages in those classes are immediately reusable by new
    workloads. Wired and compressor-occupied pages are deliberately
    excluded, so the estimate never overstates headroom.
    """

    _AVAILABLE_PAGE_KEYS = (
        "Pages free",
        "Pages inactive",
        "Pages speculative",
        "Pages purgeable",
    )

    def __init__(
        self,
        *,
        run=None,
    ):
        if run is None:
            run = subprocess.run

        if not callable(
            run
        ):
            raise TypeError(
                "run must be callable"
            )

        self._run = run

    def _run_command(
        self,
        command,
    ):
        try:
            completed = self._run(
                command,
                capture_output=True,
                text=True,
                check=True,
            )
        except (
            OSError,
            subprocess.SubprocessError,
        ) as exc:
            raise SystemMemoryUnavailable(
                "System memory telemetry "
                "is unavailable"
            ) from exc

        content = getattr(
            completed,
            "stdout",
            None,
        )

        if not isinstance(
            content,
            str,
        ):
            raise SystemMemoryUnavailable(
                "System memory telemetry "
                "could not be parsed"
            )

        return content

    def _total_ram_bytes(
        self,
    ):
        content = self._run_command(
            [
                "sysctl",
                "-n",
                "hw.memsize",
            ]
        )

        try:
            total = int(
                content.strip()
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise SystemMemoryUnavailable(
                "System memory telemetry "
                "could not be parsed"
            ) from exc

        if total <= 0:
            raise SystemMemoryUnavailable(
                "System memory telemetry "
                "could not be parsed"
            )

        return total

    def _available_ram_bytes(
        self,
    ):
        content = self._run_command(
            ["vm_stat"]
        )

        try:
            match = re.search(
                r"page size of (\d+) bytes",
                content,
            )

            if match is None:
                raise ValueError(
                    "missing vm_stat page size"
                )

            page_size = int(
                match.group(1)
            )

            if page_size <= 0:
                raise ValueError(
                    "non-positive vm_stat page size"
                )

            values = {}

            for line in (
                content.splitlines()
            ):
                key, separator, raw = (
                    line.partition(":")
                )

                if (
                    not separator
                    or key.strip()
                    not in
                    self._AVAILABLE_PAGE_KEYS
                ):
                    continue

                value = int(
                    raw.strip().rstrip(".")
                )

                if value < 0:
                    raise ValueError(
                        "negative page count"
                    )

                values[key.strip()] = value

        except (
            TypeError,
            ValueError,
        ) as exc:
            raise SystemMemoryUnavailable(
                "System memory telemetry "
                "could not be parsed"
            ) from exc

        missing = set(
            self._AVAILABLE_PAGE_KEYS
        ) - set(values)

        if missing:
            raise SystemMemoryUnavailable(
                "System memory telemetry is "
                "missing: "
                + ", ".join(
                    sorted(
                        missing
                    )
                )
            )

        return (
            sum(
                values.values()
            )
            * page_size
        )

    def snapshot(
        self,
    ) -> SystemMemorySnapshot:
        total_ram_bytes = (
            self._total_ram_bytes()
        )

        available_ram_bytes = (
            self._available_ram_bytes()
        )

        if (
            available_ram_bytes
            > total_ram_bytes
        ):
            available_ram_bytes = (
                total_ram_bytes
            )

        try:
            return SystemMemorySnapshot(
                total_ram_bytes=(
                    total_ram_bytes
                ),
                available_ram_bytes=(
                    available_ram_bytes
                ),
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise SystemMemoryUnavailable(
                "System memory telemetry "
                "could not be parsed"
            ) from exc


class WindowsSystemMemoryMonitor:
    """
    Read local Windows RAM telemetry through GlobalMemoryStatusEx.

    This monitor reports machine facts only. It does not inspect processes,
    model servers, containers, or application ownership.

    Both values come from the Win32 MEMORYSTATUSEX structure:
    ullTotalPhys is installed physical RAM and ullAvailPhys is the memory
    the operating system currently considers available. The query is
    injectable for testing; the default call uses only the standard-library
    ctypes module, so no third-party dependency is required.
    """

    def __init__(
        self,
        *,
        query=None,
    ):
        if query is None:
            query = self._global_memory_status

        if not callable(
            query
        ):
            raise TypeError(
                "query must be callable"
            )

        self._query = query

    @staticmethod
    def _global_memory_status():
        import ctypes

        class MemoryStatusEx(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatusEx()
        status.dwLength = ctypes.sizeof(
            MemoryStatusEx
        )

        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(
            ctypes.byref(status)
        ):
            raise OSError(
                "GlobalMemoryStatusEx failed"
            )

        return (
            int(status.ullTotalPhys),
            int(status.ullAvailPhys),
        )

    def snapshot(
        self,
    ) -> SystemMemorySnapshot:
        try:
            total, available = self._query()
        except Exception as exc:
            raise SystemMemoryUnavailable(
                "System memory telemetry "
                "is unavailable"
            ) from exc

        if (
            isinstance(total, bool)
            or not isinstance(total, int)
            or isinstance(available, bool)
            or not isinstance(available, int)
        ):
            raise SystemMemoryUnavailable(
                "System memory telemetry "
                "could not be parsed"
            )

        if total <= 0:
            raise SystemMemoryUnavailable(
                "System memory telemetry "
                "could not be parsed"
            )

        if available < 0:
            raise SystemMemoryUnavailable(
                "System memory telemetry "
                "could not be parsed"
            )

        if available > total:
            available = total

        return SystemMemorySnapshot(
            total_ram_bytes=total,
            available_ram_bytes=available,
        )


class LinuxAmdSysfsResourceMonitor:
    """
    Read AMD GPU VRAM state through amdgpu sysfs, without ROCm.

    The amdgpu driver exposes per-card memory files
    (mem_info_vram_total / mem_info_vram_used) under
    /sys/class/drm/card*/device. Cards missing those files, or owned
    by another driver, are skipped rather than guessed about.

    resource_id is stable per PCI address: ``amd:pci:<address>``.
    """

    def __init__(
        self,
        drm_root="/sys/class/drm",
    ):
        self.drm_root = Path(drm_root)

    def _read_int(self, path):
        try:
            return int(
                path.read_text(encoding="utf-8").strip()
            )
        except (OSError, UnicodeError, ValueError):
            return None

    def snapshots(
        self,
    ) -> tuple[
        ComputeResourceSnapshot,
        ...,
    ]:
        try:
            cards = sorted(
                self.drm_root.iterdir(),
                key=lambda value: value.name,
            )
        except OSError:
            return ()

        snapshots = []
        seen_devices = set()

        for card in cards:
            device = card / "device"

            # card1 and renderD129 both point at the same PCI
            # device; report each physical card once.
            try:
                resolved = device.resolve()
            except OSError:
                continue

            if resolved in seen_devices:
                continue
            seen_devices.add(resolved)

            try:
                vendor = (
                    (device / "vendor")
                    .read_text(encoding="utf-8")
                    .strip()
                    .lower()
                )
            except (OSError, UnicodeError):
                continue

            if vendor != "0x1002":
                continue

            total = self._read_int(
                device / "mem_info_vram_total"
            )
            used = self._read_int(
                device / "mem_info_vram_used"
            )

            if (
                total is None
                or used is None
                or total <= 0
                or used > total
            ):
                continue

            try:
                device_id = (
                    (device / "device")
                    .read_text(encoding="utf-8")
                    .strip()
                    .lower()
                )
            except (OSError, UnicodeError):
                device_id = ""

            try:
                pci_address = (
                    device.resolve().name
                )
            except OSError:
                pci_address = card.name

            name = (
                _AMD_DEVICE_NAMES.get(device_id)
                or f"AMD GPU {device_id}"
            )

            snapshots.append(
                ComputeResourceSnapshot(
                    resource_id=f"amd:pci:{pci_address}",
                    display_name=name,
                    total_vram_bytes=total,
                    used_vram_bytes=used,
                    free_vram_bytes=total - used,
                )
            )

        return tuple(snapshots)

    def snapshot(
        self,
    ) -> ComputeResourceSnapshot:
        snapshots = self.snapshots()

        if len(snapshots) != 1:
            raise ComputeResourceUnavailable(
                "Expected exactly one AMD sysfs GPU"
            )

        return snapshots[0]


class ComputeResourceUnavailable(
    RuntimeError,
):
    pass


@runtime_checkable
class ComputeResourceMonitor(
    Protocol,
):
    def snapshot(
        self,
    ) -> ComputeResourceSnapshot:
        ...


class NvidiaSmiResourceMonitor:
    """
    Read one NVIDIA GPU's current VRAM state through nvidia-smi.

    On a single-GPU host no selector is required. Multi-GPU hosts must
    explicitly identify the target by index or UUID so Companion AI never
    guesses which device owns a workload.
    """

    def __init__(
        self,
        gpu_identifier=None,
        *,
        run=None,
    ):
        if gpu_identifier is not None:
            gpu_identifier = _required_text(
                gpu_identifier,
                field_name="gpu_identifier",
            )

        if run is None:
            run = subprocess.run

        if not callable(
            run
        ):
            raise TypeError(
                "run must be callable"
            )

        self.gpu_identifier = (
            gpu_identifier
        )

        self._run = run

    def _rows(
        self,
    ):
        command = [
            "nvidia-smi",
            (
                "--query-gpu="
                "index,uuid,name,"
                "memory.total,memory.used,memory.free"
            ),
            "--format=csv,noheader,nounits",
        ]

        try:
            completed = self._run(
                command,
                capture_output=True,
                text=True,
                check=True,
            )
        except (
            OSError,
            subprocess.SubprocessError,
        ) as exc:
            raise ComputeResourceUnavailable(
                "NVIDIA GPU telemetry is unavailable"
            ) from exc

        rows = []

        try:
            reader = csv.reader(
                io.StringIO(
                    completed.stdout
                )
            )

            for raw in reader:
                if not raw:
                    continue

                if len(raw) != 6:
                    raise ValueError(
                        "unexpected nvidia-smi column count"
                    )

                values = tuple(
                    value.strip()
                    for value in raw
                )

                (
                    index,
                    uuid,
                    name,
                    total_mib,
                    used_mib,
                    free_mib,
                ) = values

                rows.append(
                    (
                        index,
                        uuid,
                        name,
                        int(total_mib),
                        int(used_mib),
                        int(free_mib),
                    )
                )

        except (
            TypeError,
            ValueError,
        ) as exc:
            raise ComputeResourceUnavailable(
                "NVIDIA GPU telemetry could not be parsed"
            ) from exc

        if not rows:
            raise ComputeResourceUnavailable(
                "No NVIDIA GPUs were reported"
            )

        return tuple(
            rows
        )

    @staticmethod
    def _snapshot_from_row(
        row,
    ):
        (
            _index,
            uuid,
            name,
            total_mib,
            used_mib,
            free_mib,
        ) = row

        return ComputeResourceSnapshot(
            resource_id=(
                "nvidia:"
                + uuid
            ),
            display_name=name,
            total_vram_bytes=(
                total_mib
                * _MIB
            ),
            used_vram_bytes=(
                used_mib
                * _MIB
            ),
            free_vram_bytes=(
                free_mib
                * _MIB
            ),
        )

    def snapshots(
        self,
    ) -> tuple[
        ComputeResourceSnapshot,
        ...,
    ]:
        """
        Return every NVIDIA resource covered by this monitor.

        Without a selector this is the complete local NVIDIA inventory.
        With an explicit index or UUID it contains exactly that resource.
        """

        rows = self._rows()

        if self.gpu_identifier is None:
            selected = rows

        else:
            selected = tuple(
                row
                for row in rows
                if self.gpu_identifier
                in {
                    row[0],
                    row[1],
                }
            )

            if len(selected) != 1:
                raise ComputeResourceUnavailable(
                    "Configured NVIDIA GPU was not "
                    "reported exactly once"
                )

        return tuple(
            self._snapshot_from_row(
                row
            )
            for row in selected
        )

    def snapshot(
        self,
    ) -> ComputeResourceSnapshot:
        """
        Return exactly one NVIDIA resource.

        This preserves the original singular-monitor contract. Multi-GPU
        hosts must still supply a selector when the caller asks for one
        singular snapshot.
        """

        snapshots = self.snapshots()

        if (
            self.gpu_identifier is None
            and len(snapshots) != 1
        ):
            raise ComputeResourceUnavailable(
                "Multiple NVIDIA GPUs are present; "
                "a GPU index or UUID must be selected"
            )

        return snapshots[0]
