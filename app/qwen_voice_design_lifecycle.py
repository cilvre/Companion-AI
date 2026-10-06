import json
import subprocess
import time
from dataclasses import dataclass
from threading import RLock
from urllib.error import (
    HTTPError,
    URLError,
)
from urllib.request import urlopen

from app.qwen_voice_design_launch import (
    QwenVoiceDesignLaunchPlan,
)


class QwenVoiceDesignServiceError(
    RuntimeError
):
    """
    Base failure for local Qwen VoiceDesign service lifecycle operations.
    """


class QwenVoiceDesignServiceUnavailable(
    QwenVoiceDesignServiceError
):
    """
    No HTTP service is currently reachable at the configured health endpoint.
    """


class QwenVoiceDesignServiceMismatch(
    QwenVoiceDesignServiceError
):
    """
    An HTTP service answered, but it is not the configured VoiceDesign service.
    """


class QwenVoiceDesignServiceStartupError(
    QwenVoiceDesignServiceError
):
    """
    A Companion AI-owned VoiceDesign child did not become ready.
    """


@dataclass(frozen=True)
class QwenVoiceDesignHealthExpectation:
    model: str
    attention: str | None
    execution_target: str
    resource_id: str | None

    def __post_init__(
        self,
    ):
        if (
            not isinstance(
                self.model,
                str,
            )
            or not self.model.strip()
        ):
            raise ValueError(
                "model must be a non-empty string"
            )

        object.__setattr__(
            self,
            "model",
            self.model.strip(),
        )

        if self.attention is not None:
            if (
                not isinstance(
                    self.attention,
                    str,
                )
                or not self.attention.strip()
            ):
                raise ValueError(
                    "attention must be a non-empty "
                    "string or null"
                )

            object.__setattr__(
                self,
                "attention",
                self.attention.strip(),
            )

        if self.execution_target not in {
            "cpu",
            "accelerator",
        }:
            raise ValueError(
                "execution_target must be cpu "
                "or accelerator"
            )

        if self.execution_target == "cpu":
            if self.resource_id is not None:
                raise ValueError(
                    "CPU health expectation cannot "
                    "declare resource_id"
                )

        else:
            if (
                not isinstance(
                    self.resource_id,
                    str,
                )
                or not self.resource_id.startswith(
                    "nvidia:GPU-"
                )
                or self.resource_id
                == "nvidia:GPU-"
            ):
                raise ValueError(
                    "accelerator health expectation "
                    "requires a stable NVIDIA "
                    "resource identity"
                )

    def validate(
        self,
        payload,
    ):
        if not isinstance(
            payload,
            dict,
        ):
            raise QwenVoiceDesignServiceMismatch(
                "Qwen VoiceDesign health response "
                "must be an object"
            )

        if payload.get("ready") is not True:
            raise QwenVoiceDesignServiceMismatch(
                "Qwen VoiceDesign service is not ready"
            )

        if payload.get(
            "provider_id"
        ) != "qwen":
            raise QwenVoiceDesignServiceMismatch(
                "Health endpoint is not a Qwen service"
            )

        if payload.get(
            "service_role"
        ) != "voice_design":
            raise QwenVoiceDesignServiceMismatch(
                "Health endpoint is not the "
                "Qwen VoiceDesign service"
            )

        if payload.get(
            "model"
        ) != self.model:
            raise QwenVoiceDesignServiceMismatch(
                "Qwen VoiceDesign resident model "
                "does not match configuration"
            )

        if (
            self.attention is not None
            and payload.get(
                "attention"
            )
            != self.attention
        ):
            raise QwenVoiceDesignServiceMismatch(
                "Qwen VoiceDesign attention "
                "does not match configuration"
            )

        device = payload.get(
            "device"
        )

        resource_id = payload.get(
            "resource_id"
        )

        if self.execution_target == "cpu":
            if device != "cpu":
                raise QwenVoiceDesignServiceMismatch(
                    "Qwen VoiceDesign is not running "
                    "on configured CPU target"
                )

            if resource_id is not None:
                raise QwenVoiceDesignServiceMismatch(
                    "CPU Qwen VoiceDesign unexpectedly "
                    "reports an accelerator resource"
                )

        else:
            if (
                not isinstance(
                    device,
                    str,
                )
                or not (
                    device == "cuda"
                    or device.startswith(
                        "cuda:"
                    )
                )
            ):
                raise QwenVoiceDesignServiceMismatch(
                    "Qwen VoiceDesign is not running "
                    "on a CUDA device"
                )

            if resource_id != self.resource_id:
                raise QwenVoiceDesignServiceMismatch(
                    "Qwen VoiceDesign accelerator "
                    "resource does not match "
                    "configuration"
                )

        return payload


def qwen_voice_design_health_expectation(
    voice_design_config,
):
    if not isinstance(
        voice_design_config,
        dict,
    ):
        raise TypeError(
            "voice_design_config must be an object"
        )

    model = voice_design_config.get(
        "model"
    )

    attention = voice_design_config.get(
        "attention"
    )

    execution_target = (
        voice_design_config.get(
            "execution_target"
        )
    )

    resource_id = (
        voice_design_config.get(
            "resource_id"
        )
    )

    return QwenVoiceDesignHealthExpectation(
        model=model,
        attention=attention,
        execution_target=execution_target,
        resource_id=resource_id,
    )


def read_qwen_voice_design_health(
    health_url,
    *,
    timeout_seconds=1.0,
):
    try:
        response = urlopen(
            health_url,
            timeout=timeout_seconds,
        )

    except HTTPError as exc:
        raise QwenVoiceDesignServiceMismatch(
            "Qwen VoiceDesign health endpoint "
            f"returned HTTP {exc.code}"
        ) from exc

    except (
        URLError,
        TimeoutError,
        ConnectionError,
        OSError,
    ) as exc:
        raise QwenVoiceDesignServiceUnavailable(
            "Qwen VoiceDesign health endpoint "
            "is unavailable"
        ) from exc

    try:
        with response:
            content = response.read()

    except OSError as exc:
        raise QwenVoiceDesignServiceUnavailable(
            "Qwen VoiceDesign health response "
            "could not be read"
        ) from exc

    try:
        payload = json.loads(
            content.decode(
                "utf-8"
            )
        )

    except (
        UnicodeDecodeError,
        json.JSONDecodeError,
    ) as exc:
        raise QwenVoiceDesignServiceMismatch(
            "Qwen VoiceDesign health endpoint "
            "returned invalid JSON"
        ) from exc

    if not isinstance(
        payload,
        dict,
    ):
        raise QwenVoiceDesignServiceMismatch(
            "Qwen VoiceDesign health endpoint "
            "returned a non-object response"
        )

    return payload


class QwenVoiceDesignServiceLifecycle:
    """
    Own the lifecycle of a local Qwen VoiceDesign child only when Companion AI
    actually starts that child.

    A compatible service that already exists is reused as external and is
    never claimed or terminated.

    A responding but incompatible endpoint is never replaced automatically.
    """

    def __init__(
        self,
        launch_plan,
        health_expectation,
        *,
        process_factory=None,
        health_reader=None,
        sleep=None,
        monotonic=None,
        startup_timeout_seconds=120.0,
        poll_interval_seconds=0.25,
        shutdown_timeout_seconds=10.0,
    ):
        if not isinstance(
            launch_plan,
            QwenVoiceDesignLaunchPlan,
        ):
            raise TypeError(
                "launch_plan must be a "
                "QwenVoiceDesignLaunchPlan"
            )

        if not isinstance(
            health_expectation,
            QwenVoiceDesignHealthExpectation,
        ):
            raise TypeError(
                "health_expectation must be a "
                "QwenVoiceDesignHealthExpectation"
            )

        for (
            value,
            field_name,
        ) in (
            (
                startup_timeout_seconds,
                "startup_timeout_seconds",
            ),
            (
                poll_interval_seconds,
                "poll_interval_seconds",
            ),
            (
                shutdown_timeout_seconds,
                "shutdown_timeout_seconds",
            ),
        ):
            if (
                isinstance(
                    value,
                    bool,
                )
                or not isinstance(
                    value,
                    (
                        int,
                        float,
                    ),
                )
                or value <= 0
            ):
                raise ValueError(
                    f"{field_name} must be positive"
                )

        self.launch_plan = (
            launch_plan
        )

        self.health_expectation = (
            health_expectation
        )

        self._process_factory = (
            process_factory
            if process_factory is not None
            else subprocess.Popen
        )

        self._health_reader = (
            health_reader
            if health_reader is not None
            else read_qwen_voice_design_health
        )

        self._sleep = (
            sleep
            if sleep is not None
            else time.sleep
        )

        self._monotonic = (
            monotonic
            if monotonic is not None
            else time.monotonic
        )

        self.startup_timeout_seconds = (
            float(
                startup_timeout_seconds
            )
        )

        self.poll_interval_seconds = (
            float(
                poll_interval_seconds
            )
        )

        self.shutdown_timeout_seconds = (
            float(
                shutdown_timeout_seconds
            )
        )

        self._managed_process = None
        self._lock = RLock()

    @property
    def owns_process(
        self,
    ):
        with self._lock:
            process = self._managed_process

            if process is None:
                return False

            if process.poll() is not None:
                self._managed_process = None
                return False

            return True

    def _read_compatible_health(
        self,
    ):
        payload = self._health_reader(
            self.launch_plan.health_url
        )

        return (
            self.health_expectation
            .validate(
                payload
            )
        )

    def _start_owned_process(
        self,
    ):
        process = self._process_factory(
            self.launch_plan.command,
            cwd=(
                self.launch_plan
                .working_directory
            ),
        )

        self._managed_process = (
            process
        )

        return process

    def _stop_owned_process(
        self,
    ):
        process = self._managed_process

        if process is None:
            return

        self._managed_process = None

        if process.poll() is not None:
            return

        process.terminate()

        try:
            process.wait(
                timeout=(
                    self.shutdown_timeout_seconds
                )
            )

        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(
                timeout=(
                    self.shutdown_timeout_seconds
                )
            )

    def ensure_service(
        self,
    ):
        with self._lock:
            if self.owns_process:
                try:
                    self._read_compatible_health()

                except QwenVoiceDesignServiceUnavailable:
                    raise QwenVoiceDesignServiceStartupError(
                        "Owned Qwen VoiceDesign process "
                        "is running but its health "
                        "endpoint is unavailable"
                    )

                return "owned"

            try:
                self._read_compatible_health()

            except QwenVoiceDesignServiceUnavailable:
                pass

            else:
                return "external"

            process = (
                self._start_owned_process()
            )

            deadline = (
                self._monotonic()
                + self.startup_timeout_seconds
            )

            try:
                while True:
                    return_code = (
                        process.poll()
                    )

                    if return_code is not None:
                        self._managed_process = None

                        raise QwenVoiceDesignServiceStartupError(
                            "Qwen VoiceDesign child exited "
                            "before becoming ready "
                            f"(status {return_code})"
                        )

                    try:
                        self._read_compatible_health()

                    except QwenVoiceDesignServiceUnavailable:
                        if (
                            self._monotonic()
                            >= deadline
                        ):
                            raise QwenVoiceDesignServiceStartupError(
                                "Qwen VoiceDesign child did "
                                "not become ready before "
                                "startup timeout"
                            )

                        self._sleep(
                            self.poll_interval_seconds
                        )

                        continue

                    return "owned"

            except Exception:
                if self._managed_process is process:
                    self._stop_owned_process()

                raise

    def shutdown(
        self,
    ):
        with self._lock:
            self._stop_owned_process()
