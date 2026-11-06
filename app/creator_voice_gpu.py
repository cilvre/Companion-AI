"""
Creator-time GPU swap coordinator for the VoiceDesign subflow.

On an 8 GB card the VoiceDesign model cannot co-reside with the
CustomVoice runtime service. Entering the Creator Design subflow
therefore swaps the runtime out and VoiceDesign in; every way out of
the subflow swaps back. The choreography itself lives in an
operator-configured command script (scripts/run-voice-design-swap.sh)
run through the generic creator GPU-task runner -- the application
never manages provider processes itself.

Durability model: a small marker file records "design resident" before
the swap-to-design runs and is cleared after a successful swap-back.
If the app crashes (or a browser tab closes without any exit trigger
firing), startup reconciliation sees the marker and runs the
idempotent swap-back, so the runtime speech service always comes back.
"""

import json
import time
from pathlib import Path

from app.creator_gpu_task import (
    CreatorGpuTaskError,
    run_gpu_task_command,
)

DIRECTION_TO_DESIGN = "to-design"
DIRECTION_TO_RUNTIME = "to-runtime"

_SWAP_CONFIG_FIELDS = frozenset(
    {
        "swap_command",
        "swap_timeout_seconds",
        "swap_marker_path",
    }
)

_DEFAULT_SWAP_TIMEOUT_SECONDS = 300.0


class CreatorVoiceGpuSwapError(RuntimeError):
    """The VoiceDesign GPU swap could not be performed."""


def swap_config(voice_design_config):
    """
    Validate the swap section of config.voice_design.

    Returns None when no swap command is configured (feature off: the
    VoiceDesign service is assumed operator-managed out of band, the
    pre-existing behavior).
    """

    if not isinstance(voice_design_config, dict):
        return None

    command = voice_design_config.get("swap_command")

    if command is None:
        return None

    if (
        not isinstance(command, list)
        or not command
        or not all(
            isinstance(part, str) and part
            for part in command
        )
    ):
        raise ValueError(
            "config.voice_design.swap_command must be a "
            "non-empty list of strings"
        )

    timeout = voice_design_config.get(
        "swap_timeout_seconds",
        _DEFAULT_SWAP_TIMEOUT_SECONDS,
    )

    if (
        not isinstance(timeout, (int, float))
        or isinstance(timeout, bool)
        or timeout <= 0
    ):
        raise ValueError(
            "config.voice_design.swap_timeout_seconds "
            "must be a positive number"
        )

    marker = voice_design_config.get("swap_marker_path")

    if marker is None:
        marker = str(
            Path.home()
            / ".local/share/companion-ai/speech/qwen"
            / "voice_design_gpu.json"
        )

    if not isinstance(marker, str) or not marker:
        raise ValueError(
            "config.voice_design.swap_marker_path "
            "must be a non-empty string"
        )

    return {
        "swap_command": list(command),
        "swap_timeout_seconds": float(timeout),
        "swap_marker_path": str(Path(marker)),
    }


class CreatorVoiceGpuSwapCoordinator:
    """
    Runs and tracks the exclusive-GPU voice model swap.

    ``subprocess_run`` is injectable for tests, mirroring the delivery
    provisioner. The coordinator is safe to share across requests;
    swap calls are expected to run on a worker thread owned by the
    caller (the chooser), not on the request thread.
    """

    def __init__(
        self,
        *,
        config,
        subprocess_run=None,
    ):
        parsed = swap_config(config)

        if parsed is None:
            raise ValueError(
                "swap config requires a swap_command"
            )

        self._config = parsed
        self._subprocess_run = subprocess_run
        self._marker_path = (
            Path(parsed["swap_marker_path"])
            if parsed["swap_marker_path"] is not None
            else None
        )

    @property
    def marker_path(self):
        return self._marker_path

    def is_design_resident(self):
        """True when the durable marker says design is (or may be) resident."""

        if self._marker_path is None:
            return False

        try:
            payload = json.loads(
                self._marker_path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            return False

        return (
            isinstance(payload, dict)
            and payload.get("resident") == "design"
        )

    def _write_marker(self):
        if self._marker_path is None:
            return

        try:
            self._marker_path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )
            temporary = self._marker_path.with_suffix(".tmp")
            temporary.write_text(
                json.dumps(
                    {
                        "resident": "design",
                        "at": int(time.time()),
                    }
                ),
                encoding="utf-8",
            )
            temporary.replace(self._marker_path)
        except OSError as exc:
            raise CreatorVoiceGpuSwapError(
                "VoiceDesign GPU swap marker could not be written"
            ) from exc

    def _clear_marker(self):
        if self._marker_path is None:
            return

        try:
            self._marker_path.unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise CreatorVoiceGpuSwapError(
                "VoiceDesign GPU swap marker could not be cleared"
            ) from exc

    def swap(self, direction, progress_callback=None):
        """
        Run one swap to completion. Raises CreatorVoiceGpuSwapError.

        The marker is written before swapping to design (so a crash
        mid-swap is reconciled) and cleared only after a successful
        swap back to runtime.
        """

        if direction not in (
            DIRECTION_TO_DESIGN,
            DIRECTION_TO_RUNTIME,
        ):
            raise ValueError(
                "direction must be to-design or to-runtime"
            )

        if direction == DIRECTION_TO_DESIGN:
            self._write_marker()

        try:
            run_gpu_task_command(
                command=self._config["swap_command"],
                label="VoiceDesign GPU swap",
                timeout_seconds=self._config[
                    "swap_timeout_seconds"
                ],
                argv_extra=["--direction", direction],
                subprocess_run=self._subprocess_run,
                progress_callback=progress_callback,
                status_prefix="voice-design-swap-",
            )
        except CreatorGpuTaskError as exc:
            raise CreatorVoiceGpuSwapError(str(exc)) from exc

        if direction == DIRECTION_TO_RUNTIME:
            self._clear_marker()

    def reconcile(self, progress_callback=None):
        """
        Startup reconciliation: swap back if the marker says design resident.

        Returns True when a swap-back was performed, False when nothing
        was needed. A failed reconciliation leaves the marker in place
        so the next startup (or a later trigger) retries.
        """

        if not self.is_design_resident():
            return False

        self.swap(
            DIRECTION_TO_RUNTIME,
            progress_callback=progress_callback,
        )
        return True
