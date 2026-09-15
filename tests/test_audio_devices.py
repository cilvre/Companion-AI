from types import SimpleNamespace

import pytest

from app.audio_devices import (
    discover_audio_output_devices,
    parse_pipewire_output_devices,
)


def sink(
    *,
    node_name,
    description=None,
    nick=None,
    factory_name=None,
):
    props = {
        "media.class": "Audio/Sink",
        "node.name": node_name,
    }

    if description is not None:
        props["node.description"] = (
            description
        )

    if nick is not None:
        props["node.nick"] = nick

    if factory_name is not None:
        props["factory.name"] = (
            factory_name
        )

    return {
        "id": 42,
        "info": {
            "props": props,
        },
    }


def test_parses_pipewire_audio_sinks():
    devices = (
        parse_pipewire_output_devices(
            [
                sink(
                    node_name=(
                        "alsa_output.usb-headset"
                    ),
                    description="USB Headset",
                ),
                {
                    "id": 99,
                    "info": {
                        "props": {
                            "media.class": (
                                "Audio/Source"
                            ),
                            "node.name": (
                                "ignored-input"
                            ),
                        },
                    },
                },
            ]
        )
    )

    assert len(devices) == 1

    assert devices[0].id == (
        "alsa_output.usb-headset"
    )

    assert (
        devices[0].display_name
        == "USB Headset"
    )

    assert devices[0].is_virtual is False


def test_uses_node_name_as_stable_id():
    devices = (
        parse_pipewire_output_devices(
            [
                {
                    "id": 783,
                    "info": {
                        "props": {
                            "media.class": (
                                "Audio/Sink"
                            ),
                            "object.serial": 9123,
                            "node.name": (
                                "alsa_output.internal"
                            ),
                            "node.description": (
                                "Built-in Audio"
                            ),
                        },
                    },
                },
            ]
        )
    )

    assert devices[0].id == (
        "alsa_output.internal"
    )


def test_marks_auto_null_as_virtual():
    devices = (
        parse_pipewire_output_devices(
            [
                sink(
                    node_name="auto_null",
                    description="Dummy Output",
                ),
            ]
        )
    )

    assert len(devices) == 1

    assert devices[0].display_name == (
        "Dummy Output"
    )

    assert devices[0].is_virtual is True


def test_description_preferred_for_display_name():
    devices = (
        parse_pipewire_output_devices(
            [
                sink(
                    node_name="sink.internal",
                    description="Speakers",
                    nick="Internal",
                ),
            ]
        )
    )

    assert (
        devices[0].display_name
        == "Speakers"
    )


def test_nick_used_when_description_missing():
    devices = (
        parse_pipewire_output_devices(
            [
                sink(
                    node_name="sink.headphones",
                    nick="Headphones",
                ),
            ]
        )
    )

    assert (
        devices[0].display_name
        == "Headphones"
    )


def test_virtual_devices_sort_after_real_devices():
    devices = (
        parse_pipewire_output_devices(
            [
                sink(
                    node_name="auto_null",
                    description="Dummy Output",
                ),
                sink(
                    node_name="sink.usb",
                    description="USB Headset",
                ),
            ]
        )
    )

    assert [
        device.display_name
        for device in devices
    ] == [
        "USB Headset",
        "Dummy Output",
    ]


def test_invalid_dump_shape_is_rejected():
    with pytest.raises(
        ValueError,
        match="must be a list",
    ):
        parse_pipewire_output_devices(
            {}
        )


def test_discovery_runs_pw_dump():
    seen = []

    def fake_run(
        command,
        *,
        check,
        capture_output,
        text,
    ):
        seen.append(
            (
                command,
                check,
                capture_output,
                text,
            )
        )

        return SimpleNamespace(
            stdout=(
                '[{"id":35,"info":{"props":'
                '{"media.class":"Audio/Sink",'
                '"node.name":"auto_null",'
                '"node.description":'
                '"Dummy Output"}}}]'
            )
        )

    devices = discover_audio_output_devices(
        run=fake_run
    )

    assert seen == [
        (
            ["pw-dump"],
            True,
            True,
            True,
        )
    ]

    assert len(devices) == 1

    assert devices[0].id == "auto_null"
    assert devices[0].is_virtual is True


def test_discovery_fails_closed_on_invalid_json():
    def fake_run(
        command,
        *,
        check,
        capture_output,
        text,
    ):
        return SimpleNamespace(
            stdout="not-json"
        )

    with pytest.raises(
        RuntimeError,
        match="invalid device data",
    ):
        discover_audio_output_devices(
            run=fake_run
        )
