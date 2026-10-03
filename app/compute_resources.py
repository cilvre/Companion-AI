from dataclasses import dataclass
import csv
import io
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
