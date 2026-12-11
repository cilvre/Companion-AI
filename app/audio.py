from dataclasses import dataclass
import queue
import subprocess


from app.audio_devices import (
    discover_audio_output_devices,
)


audio_queue = queue.Queue()

FALLBACK_OUTPUT_VOLUME_CAP = 0.35


@dataclass(frozen=True)
class AudioPlaybackResult:
    requested_output_device_id: str | None
    effective_output_device_id: str | None
    requested_volume: float
    effective_volume: float
    fallback: bool
    fallback_reason: str | None


def microphone_callback(
    indata,
    frames,
    time_info,
    status,
):
    if status:
        print(status)

    audio_queue.put(
        indata.copy()
    )


def _validate_volume(volume) -> float:
    if (
        isinstance(volume, bool)
        or not isinstance(
            volume,
            (int, float),
        )
    ):
        raise TypeError(
            "volume must be a number"
        )

    value = float(volume)

    if not 0.0 <= value <= 1.0:
        raise ValueError(
            "volume must be between 0.0 and 1.0"
        )

    return value


def _run_pw_play(
    audio_file,
    *,
    volume,
    output_device_id=None,
    run=None,
):
    if run is None:
        run = subprocess.run

    command = [
        "pw-play",
        f"--volume={volume:.3f}",
    ]

    if output_device_id:
        command.append(
            f"--target={output_device_id}"
        )

    command.append(
        str(audio_file)
    )

    run(
        command,
        check=True,
    )


def _warn_output_fallback(
    output_device_id,
    *,
    reason,
    fallback_volume,
):
    print()
    print(
        "WARNING: Selected audio output "
        "could not be used:"
    )
    print(
        f"  {output_device_id}"
    )
    print(
        f"Reason: {reason}"
    )
    print(
        "Falling back to the system default "
        f"at {fallback_volume:.0%} volume."
    )
    print()


def play_audio(
    audio_file,
    *,
    volume=1.0,
    output_device_id=None,
    discover=None,
    run=None,
):
    if not audio_file:
        return None

    volume = _validate_volume(
        volume
    )

    if discover is None:
        discover = discover_audio_output_devices

    if run is None:
        run = subprocess.run

    if (
        output_device_id is not None
        and (
            not isinstance(
                output_device_id,
                str,
            )
            or not output_device_id.strip()
        )
    ):
        raise ValueError(
            "output_device_id must be "
            "a non-blank string or null"
        )

    print(
        f"Playing: {audio_file}"
    )

    if output_device_id is None:
        try:
            _run_pw_play(
                audio_file,
                volume=volume,
                run=run,
            )
        except (
            subprocess.CalledProcessError,
            FileNotFoundError,
            OSError,
        ) as exc:
            # Web-only deployments have no host audio server; the
            # browser receives speech through its own playback path,
            # so a missing or unreachable audio server degrades to
            # silent host playback instead of failing the turn.
            return AudioPlaybackResult(
                requested_output_device_id=None,
                effective_output_device_id=None,
                requested_volume=volume,
                effective_volume=volume,
                fallback=True,
                fallback_reason=str(exc),
            )

        return AudioPlaybackResult(
            requested_output_device_id=None,
            effective_output_device_id=None,
            requested_volume=volume,
            effective_volume=volume,
            fallback=False,
            fallback_reason=None,
        )

    output_device_id = (
        output_device_id.strip()
    )

    fallback_volume = min(
        volume,
        FALLBACK_OUTPUT_VOLUME_CAP,
    )

    try:
        devices = discover()

    except RuntimeError as exc:
        reason = str(exc)

        _warn_output_fallback(
            output_device_id,
            reason=reason,
            fallback_volume=fallback_volume,
        )

        _run_pw_play(
            audio_file,
            volume=fallback_volume,
            run=run,
        )

        return AudioPlaybackResult(
            requested_output_device_id=(
                output_device_id
            ),
            effective_output_device_id=None,
            requested_volume=volume,
            effective_volume=fallback_volume,
            fallback=True,
            fallback_reason=reason,
        )

    available_ids = {
        device.id
        for device in devices
    }

    if output_device_id not in available_ids:
        reason = "device is unavailable"

        _warn_output_fallback(
            output_device_id,
            reason=reason,
            fallback_volume=fallback_volume,
        )

        _run_pw_play(
            audio_file,
            volume=fallback_volume,
            run=run,
        )

        return AudioPlaybackResult(
            requested_output_device_id=(
                output_device_id
            ),
            effective_output_device_id=None,
            requested_volume=volume,
            effective_volume=fallback_volume,
            fallback=True,
            fallback_reason=reason,
        )

    try:
        _run_pw_play(
            audio_file,
            volume=volume,
            output_device_id=(
                output_device_id
            ),
            run=run,
        )

        return AudioPlaybackResult(
            requested_output_device_id=(
                output_device_id
            ),
            effective_output_device_id=(
                output_device_id
            ),
            requested_volume=volume,
            effective_volume=volume,
            fallback=False,
            fallback_reason=None,
        )

    except subprocess.CalledProcessError:
        reason = "playback failed"

        _warn_output_fallback(
            output_device_id,
            reason=reason,
            fallback_volume=fallback_volume,
        )

        _run_pw_play(
            audio_file,
            volume=fallback_volume,
            run=run,
        )

        return AudioPlaybackResult(
            requested_output_device_id=(
                output_device_id
            ),
            effective_output_device_id=None,
            requested_volume=volume,
            effective_volume=fallback_volume,
            fallback=True,
            fallback_reason=reason,
        )
