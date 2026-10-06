from pathlib import Path
import subprocess
from threading import (
    Event,
    Thread,
)

import pytest

from app.qwen_voice_design_launch import (
    QwenVoiceDesignLaunchPlan,
)
from app.qwen_voice_design_lifecycle import (
    QwenVoiceDesignHealthExpectation,
    QwenVoiceDesignServiceLifecycle,
    QwenVoiceDesignServiceMismatch,
    QwenVoiceDesignServiceStartupError,
    QwenVoiceDesignServiceUnavailable,
    qwen_voice_design_health_expectation,
)


def launch_plan(
    tmp_path,
):
    return QwenVoiceDesignLaunchPlan(
        command=(
            "/opt/qwen/bin/python",
            "-m",
            (
                "services."
                "qwen_voice_design_service"
            ),
            "--device",
            "cpu",
        ),
        working_directory=Path(
            tmp_path
        ),
        health_url=(
            "http://127.0.0.1:9001/health"
        ),
    )


def cpu_expectation():
    return QwenVoiceDesignHealthExpectation(
        model=(
            "Qwen/"
            "Qwen3-TTS-12Hz-"
            "1.7B-VoiceDesign"
        ),
        attention="sdpa",
        execution_target="cpu",
        resource_id=None,
    )


def accelerator_expectation():
    return QwenVoiceDesignHealthExpectation(
        model=(
            "Qwen/"
            "Qwen3-TTS-12Hz-"
            "1.7B-VoiceDesign"
        ),
        attention="sdpa",
        execution_target=(
            "accelerator"
        ),
        resource_id=(
            "nvidia:GPU-selected"
        ),
    )


def health(
    *,
    device="cpu",
    resource_id=None,
):
    return {
        "ready": True,
        "provider_id": "qwen",
        "service_role": "voice_design",
        "model": (
            "Qwen/"
            "Qwen3-TTS-12Hz-"
            "1.7B-VoiceDesign"
        ),
        "attention": "sdpa",
        "device": device,
        "dtype": "float32",
        "resource_id": resource_id,
    }


class FakeProcess:
    def __init__(
        self,
        *,
        return_code=None,
        wait_timeout=False,
    ):
        self.return_code = return_code
        self.wait_timeout = (
            wait_timeout
        )
        self.terminate_calls = 0
        self.kill_calls = 0
        self.wait_calls = []

    def poll(
        self,
    ):
        return self.return_code

    def terminate(
        self,
    ):
        self.terminate_calls += 1

    def kill(
        self,
    ):
        self.kill_calls += 1
        self.return_code = -9

    def wait(
        self,
        *,
        timeout,
    ):
        self.wait_calls.append(
            timeout
        )

        if (
            self.wait_timeout
            and self.kill_calls == 0
        ):
            raise subprocess.TimeoutExpired(
                cmd="qwen",
                timeout=timeout,
            )

        if self.return_code is None:
            self.return_code = 0

        return self.return_code


def test_cpu_health_expectation_accepts_exact_service():
    expectation = (
        cpu_expectation()
    )

    assert (
        expectation.validate(
            health()
        )["device"]
        == "cpu"
    )


def test_accelerator_health_uses_stable_resource_not_cuda_index():
    expectation = (
        accelerator_expectation()
    )

    expectation.validate(
        health(
            device="cuda:7",
            resource_id=(
                "nvidia:GPU-selected"
            ),
        )
    )


@pytest.mark.parametrize(
    (
        "field",
        "value",
    ),
    (
        ("ready", False),
        ("provider_id", "other"),
        ("service_role", "runtime"),
        ("model", "other-model"),
        ("attention", "other-attention"),
    ),
)
def test_health_expectation_rejects_wrong_identity(
    field,
    value,
):
    payload = health()
    payload[field] = value

    with pytest.raises(
        QwenVoiceDesignServiceMismatch
    ):
        cpu_expectation().validate(
            payload
        )


def test_cpu_health_rejects_accelerator_placement():
    with pytest.raises(
        QwenVoiceDesignServiceMismatch,
        match="CPU",
    ):
        cpu_expectation().validate(
            health(
                device="cuda:0",
                resource_id=(
                    "nvidia:GPU-selected"
                ),
            )
        )


def test_accelerator_health_rejects_wrong_stable_resource():
    with pytest.raises(
        QwenVoiceDesignServiceMismatch,
        match="resource",
    ):
        (
            accelerator_expectation()
            .validate(
                health(
                    device="cuda:0",
                    resource_id=(
                        "nvidia:GPU-other"
                    ),
                )
            )
        )


def test_health_expectation_is_derived_from_voice_design_config():
    expectation = (
        qwen_voice_design_health_expectation(
            {
                "model": (
                    "Qwen/"
                    "Qwen3-TTS-12Hz-"
                    "1.7B-VoiceDesign"
                ),
                "attention": "sdpa",
                "execution_target": (
                    "accelerator"
                ),
                "resource_id": (
                    "nvidia:GPU-selected"
                ),
            }
        )
    )

    assert (
        expectation.resource_id
        == "nvidia:GPU-selected"
    )


def test_existing_compatible_service_is_external_and_not_spawned(
    tmp_path,
):
    process_calls = []

    lifecycle = (
        QwenVoiceDesignServiceLifecycle(
            launch_plan(
                tmp_path
            ),
            cpu_expectation(),
            process_factory=(
                lambda *args, **kwargs: (
                    process_calls.append(
                        (
                            args,
                            kwargs,
                        )
                    )
                )
            ),
            health_reader=(
                lambda _url: health()
            ),
        )
    )

    assert (
        lifecycle.ensure_service()
        == "external"
    )

    assert process_calls == []
    assert lifecycle.owns_process is False

    lifecycle.shutdown()

    assert process_calls == []


def test_incompatible_existing_service_fails_without_spawning(
    tmp_path,
):
    process_calls = []

    def reader(
        _url,
    ):
        payload = health()
        payload[
            "service_role"
        ] = "runtime"
        return payload

    lifecycle = (
        QwenVoiceDesignServiceLifecycle(
            launch_plan(
                tmp_path
            ),
            cpu_expectation(),
            process_factory=(
                lambda *args, **kwargs: (
                    process_calls.append(
                        (
                            args,
                            kwargs,
                        )
                    )
                )
            ),
            health_reader=reader,
        )
    )

    with pytest.raises(
        QwenVoiceDesignServiceMismatch
    ):
        lifecycle.ensure_service()

    assert process_calls == []


def test_unavailable_endpoint_starts_owned_process_and_waits_for_health(
    tmp_path,
):
    process = FakeProcess()
    process_calls = []
    health_calls = []

    def reader(
        _url,
    ):
        health_calls.append(
            True
        )

        if len(health_calls) < 3:
            raise (
                QwenVoiceDesignServiceUnavailable(
                    "not yet"
                )
            )

        return health()

    lifecycle = (
        QwenVoiceDesignServiceLifecycle(
            launch_plan(
                tmp_path
            ),
            cpu_expectation(),
            process_factory=(
                lambda *args, **kwargs: (
                    process_calls.append(
                        (
                            args,
                            kwargs,
                        )
                    )
                    or process
                )
            ),
            health_reader=reader,
            sleep=lambda _seconds: None,
            monotonic=iter(
                (
                    0.0,
                    0.1,
                )
            ).__next__,
        )
    )

    assert (
        lifecycle.ensure_service()
        == "owned"
    )

    assert len(
        process_calls
    ) == 1

    args, kwargs = (
        process_calls[0]
    )

    assert args == (
        (
            "/opt/qwen/bin/python",
            "-m",
            (
                "services."
                "qwen_voice_design_service"
            ),
            "--device",
            "cpu",
        ),
    )

    assert kwargs == {
        "cwd": Path(
            tmp_path
        ),
    }

    assert lifecycle.owns_process is True


def test_repeated_ensure_does_not_spawn_duplicate_owned_process(
    tmp_path,
):
    process = FakeProcess()
    spawn_count = 0
    endpoint_available = False

    def process_factory(
        *args,
        **kwargs,
    ):
        nonlocal spawn_count
        nonlocal endpoint_available

        spawn_count += 1
        endpoint_available = True

        return process

    def reader(
        _url,
    ):
        if not endpoint_available:
            raise (
                QwenVoiceDesignServiceUnavailable(
                    "not running"
                )
            )

        return health()

    lifecycle = (
        QwenVoiceDesignServiceLifecycle(
            launch_plan(
                tmp_path
            ),
            cpu_expectation(),
            process_factory=(
                process_factory
            ),
            health_reader=reader,
        )
    )

    assert (
        lifecycle.ensure_service()
        == "owned"
    )

    assert (
        lifecycle.ensure_service()
        == "owned"
    )

    assert spawn_count == 1


def test_child_exit_before_ready_fails_and_clears_ownership(
    tmp_path,
):
    process = FakeProcess(
        return_code=17
    )

    lifecycle = (
        QwenVoiceDesignServiceLifecycle(
            launch_plan(
                tmp_path
            ),
            cpu_expectation(),
            process_factory=(
                lambda *args, **kwargs: (
                    process
                )
            ),
            health_reader=(
                lambda _url: (
                    (_ for _ in ())
                    .throw(
                        QwenVoiceDesignServiceUnavailable(
                            "not running"
                        )
                    )
                )
            ),
        )
    )

    with pytest.raises(
        QwenVoiceDesignServiceStartupError,
        match="status 17",
    ):
        lifecycle.ensure_service()

    assert lifecycle.owns_process is False


def test_startup_mismatch_stops_only_owned_child(
    tmp_path,
):
    process = FakeProcess()
    calls = 0

    def reader(
        _url,
    ):
        nonlocal calls
        calls += 1

        if calls == 1:
            raise (
                QwenVoiceDesignServiceUnavailable(
                    "not running"
                )
            )

        payload = health()
        payload[
            "service_role"
        ] = "runtime"

        return payload

    lifecycle = (
        QwenVoiceDesignServiceLifecycle(
            launch_plan(
                tmp_path
            ),
            cpu_expectation(),
            process_factory=(
                lambda *args, **kwargs: (
                    process
                )
            ),
            health_reader=reader,
        )
    )

    with pytest.raises(
        QwenVoiceDesignServiceMismatch
    ):
        lifecycle.ensure_service()

    assert process.terminate_calls == 1
    assert process.kill_calls == 0
    assert lifecycle.owns_process is False


def test_shutdown_does_not_touch_external_service(
    tmp_path,
):
    lifecycle = (
        QwenVoiceDesignServiceLifecycle(
            launch_plan(
                tmp_path
            ),
            cpu_expectation(),
            process_factory=(
                lambda *args, **kwargs: (
                    pytest.fail(
                        "must not spawn"
                    )
                )
            ),
            health_reader=(
                lambda _url: health()
            ),
        )
    )

    assert (
        lifecycle.ensure_service()
        == "external"
    )

    lifecycle.shutdown()

    assert lifecycle.owns_process is False


def test_shutdown_terminates_owned_child(
    tmp_path,
):
    process = FakeProcess()
    available = False

    def factory(
        *args,
        **kwargs,
    ):
        nonlocal available
        available = True
        return process

    def reader(
        _url,
    ):
        if not available:
            raise (
                QwenVoiceDesignServiceUnavailable(
                    "not running"
                )
            )

        return health()

    lifecycle = (
        QwenVoiceDesignServiceLifecycle(
            launch_plan(
                tmp_path
            ),
            cpu_expectation(),
            process_factory=factory,
            health_reader=reader,
        )
    )

    assert (
        lifecycle.ensure_service()
        == "owned"
    )

    lifecycle.shutdown()

    assert process.terminate_calls == 1
    assert process.kill_calls == 0
    assert lifecycle.owns_process is False


def test_shutdown_kills_owned_child_that_ignores_terminate(
    tmp_path,
):
    process = FakeProcess(
        wait_timeout=True
    )
    available = False

    def factory(
        *args,
        **kwargs,
    ):
        nonlocal available
        available = True
        return process

    def reader(
        _url,
    ):
        if not available:
            raise (
                QwenVoiceDesignServiceUnavailable(
                    "not running"
                )
            )

        return health()

    lifecycle = (
        QwenVoiceDesignServiceLifecycle(
            launch_plan(
                tmp_path
            ),
            cpu_expectation(),
            process_factory=factory,
            health_reader=reader,
        )
    )

    lifecycle.ensure_service()
    lifecycle.shutdown()

    assert process.terminate_calls == 1
    assert process.kill_calls == 1
    assert lifecycle.owns_process is False



def test_startup_timeout_stops_owned_child_and_clears_ownership(
    tmp_path,
):
    process = FakeProcess()

    monotonic_values = iter(
        (
            0.0,
            5.0,
        )
    )

    lifecycle = (
        QwenVoiceDesignServiceLifecycle(
            launch_plan(
                tmp_path
            ),
            cpu_expectation(),
            process_factory=(
                lambda *args, **kwargs: (
                    process
                )
            ),
            health_reader=(
                lambda _url: (
                    (_ for _ in ())
                    .throw(
                        QwenVoiceDesignServiceUnavailable(
                            "not ready"
                        )
                    )
                )
            ),
            sleep=lambda _seconds: None,
            monotonic=(
                monotonic_values.__next__
            ),
            startup_timeout_seconds=1.0,
        )
    )

    with pytest.raises(
        QwenVoiceDesignServiceStartupError,
        match="startup timeout",
    ):
        lifecycle.ensure_service()

    assert process.terminate_calls == 1
    assert process.kill_calls == 0
    assert lifecycle.owns_process is False


def test_concurrent_ensure_calls_spawn_only_one_owned_process(
    tmp_path,
):
    process = FakeProcess()
    process_calls = []
    process_started = Event()
    allow_health = Event()
    endpoint_available = False

    def process_factory(
        *args,
        **kwargs,
    ):
        nonlocal endpoint_available

        process_calls.append(
            (
                args,
                kwargs,
            )
        )

        endpoint_available = True
        process_started.set()

        return process

    def health_reader(
        _url,
    ):
        if not endpoint_available:
            raise (
                QwenVoiceDesignServiceUnavailable(
                    "not running"
                )
            )

        if not allow_health.is_set():
            raise (
                QwenVoiceDesignServiceUnavailable(
                    "starting"
                )
            )

        return health()

    lifecycle = (
        QwenVoiceDesignServiceLifecycle(
            launch_plan(
                tmp_path
            ),
            cpu_expectation(),
            process_factory=(
                process_factory
            ),
            health_reader=(
                health_reader
            ),
            sleep=lambda _seconds: None,
            startup_timeout_seconds=30.0,
        )
    )

    results = []
    failures = []

    def ensure():
        try:
            results.append(
                lifecycle.ensure_service()
            )
        except Exception as exc:
            failures.append(
                exc
            )

    first = Thread(
        target=ensure
    )

    second = Thread(
        target=ensure
    )

    first.start()

    assert process_started.wait(
        timeout=2.0
    )

    second.start()

    allow_health.set()

    first.join(
        timeout=2.0
    )

    second.join(
        timeout=2.0
    )

    assert not first.is_alive()
    assert not second.is_alive()
    assert failures == []

    assert sorted(
        results
    ) == [
        "owned",
        "owned",
    ]

    assert len(
        process_calls
    ) == 1

    assert lifecycle.owns_process is True
