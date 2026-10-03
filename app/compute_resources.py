from dataclasses import dataclass
import csv
import io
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

    def snapshot(
        self,
    ) -> ComputeResourceSnapshot:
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

        if self.gpu_identifier is None:
            if len(rows) != 1:
                raise ComputeResourceUnavailable(
                    "Multiple NVIDIA GPUs are present; "
                    "a GPU index or UUID must be selected"
                )

            selected = rows[0]

        else:
            matches = [
                row
                for row in rows
                if self.gpu_identifier
                in {
                    row[0],
                    row[1],
                }
            ]

            if len(matches) != 1:
                raise ComputeResourceUnavailable(
                    "Configured NVIDIA GPU was not "
                    "reported exactly once"
                )

            selected = matches[0]

        (
            _index,
            uuid,
            name,
            total_mib,
            used_mib,
            free_mib,
        ) = selected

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
