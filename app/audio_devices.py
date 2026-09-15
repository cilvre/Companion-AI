from dataclasses import dataclass
import json
import subprocess


@dataclass(frozen=True)
class AudioOutputDevice:
    id: str
    display_name: str
    description: str | None = None
    is_virtual: bool = False


def _display_name(props) -> str:
    for key in (
        "node.description",
        "node.nick",
        "device.description",
        "node.name",
    ):
        value = props.get(key)

        if (
            isinstance(value, str)
            and value.strip()
        ):
            return value.strip()

    return "Audio output"


def _is_virtual_sink(
    node_name: str,
    props,
) -> bool:
    if node_name == "auto_null":
        return True

    factory_name = props.get(
        "factory.name"
    )

    if factory_name == "support.null-audio-sink":
        return True

    return False


def parse_pipewire_output_devices(
    objects,
) -> tuple[AudioOutputDevice, ...]:
    if not isinstance(objects, list):
        raise ValueError(
            "PipeWire object dump must be a list"
        )

    devices = []

    for obj in objects:
        if not isinstance(obj, dict):
            continue

        info = obj.get("info")

        if not isinstance(info, dict):
            continue

        props = info.get("props")

        if not isinstance(props, dict):
            continue

        if props.get("media.class") != "Audio/Sink":
            continue

        node_name = props.get("node.name")

        if (
            not isinstance(node_name, str)
            or not node_name.strip()
        ):
            continue

        node_name = node_name.strip()

        description = props.get(
            "node.description"
        )

        if not isinstance(description, str):
            description = None

        devices.append(
            AudioOutputDevice(
                id=node_name,
                display_name=_display_name(
                    props
                ),
                description=description,
                is_virtual=_is_virtual_sink(
                    node_name,
                    props,
                ),
            )
        )

    devices.sort(
        key=lambda device: (
            device.is_virtual,
            device.display_name.casefold(),
            device.id,
        )
    )

    return tuple(devices)


def discover_audio_output_devices(
    *,
    run=subprocess.run,
) -> tuple[AudioOutputDevice, ...]:
    try:
        result = run(
            [
                "pw-dump",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    except (
        OSError,
        subprocess.CalledProcessError,
    ) as exc:
        raise RuntimeError(
            "PipeWire output-device discovery failed"
        ) from exc

    try:
        objects = json.loads(
            result.stdout
        )
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            "PipeWire returned invalid device data"
        ) from exc

    return parse_pipewire_output_devices(
        objects
    )
