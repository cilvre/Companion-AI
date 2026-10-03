from decimal import (
    Decimal,
    InvalidOperation,
    ROUND_HALF_UP,
)
import os
import re
import shutil
import subprocess
from urllib.parse import urlsplit

import lmstudio as lms

from app.lmstudio_context import (
    lmstudio_api_host_from_url,
)
from app.model_selection import (
    ModelSelection,
)
from app.model_workload_estimator import (
    ModelWorkloadEstimate,
    ModelWorkloadEstimationUnavailable,
)


LMSTUDIO_PROVIDER_ID = "lmstudio"

DEFAULT_TIMEOUT_SECONDS = 20

_SUPPORTED_LOAD_CONFIG_FIELDS = frozenset(
    {
        "contextLength",
        "gpu",
        "maxParallelPredictions",
    }
)

_MEMORY_LINE_PATTERN = re.compile(
    r"^(?P<label>"
    r"Estimated GPU Memory"
    r"|"
    r"Estimated Total Memory"
    r"):\s*"
    r"(?P<amount>[0-9]+(?:\.[0-9]+)?)\s*"
    r"(?P<unit>"
    r"B|KiB|MiB|GiB|TiB|"
    r"KB|MB|GB|TB"
    r")\s*$",
    re.MULTILINE,
)

_MODEL_LINE_PATTERN = re.compile(
    r"^Model:\s*(?P<model>.+?)\s*$",
    re.MULTILINE,
)

_CONFIDENCE_PATTERN = re.compile(
    r"^Confidence:\s*(?P<value>[A-Za-z]+)\s*$",
    re.MULTILINE,
)

_BINARY_UNITS = {
    "B": 1,
    "KiB": 1024,
    "MiB": 1024**2,
    "GiB": 1024**3,
    "TiB": 1024**4,
}

_DECIMAL_UNITS = {
    "KB": 1000,
    "MB": 1000**2,
    "GB": 1000**3,
    "TB": 1000**4,
}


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


def _cli_host_port(
    endpoint_url,
):
    """
    Convert the application endpoint into the addressing form expected by
    the `lms` CLI.

    The Python SDK accepts `host:port`; the CLI requires the hostname and port
    as separate --host / --port arguments.
    """

    endpoint_url = _required_text(
        endpoint_url,
        field_name="endpoint_url",
    )

    parsed = urlsplit(
        endpoint_url
    )

    hostname = parsed.hostname

    if (
        not isinstance(
            hostname,
            str,
        )
        or not hostname.strip()
    ):
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio endpoint URL "
            "does not contain a hostname"
        )

    try:
        port = parsed.port
    except ValueError as exc:
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio endpoint URL "
            "contains an invalid port"
        ) from exc

    if port is None:
        port = 80

    return (
        hostname.strip(),
        port,
    )


def _memory_bytes(
    amount,
    unit,
):
    try:
        number = Decimal(
            amount
        )
    except InvalidOperation as exc:
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio returned an invalid "
            "memory estimate"
        ) from exc

    if number < 0:
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio returned a negative "
            "memory estimate"
        )

    multiplier = (
        _BINARY_UNITS.get(
            unit
        )
    )

    if multiplier is None:
        multiplier = (
            _DECIMAL_UNITS.get(
                unit
            )
        )

    if multiplier is None:
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio returned an unsupported "
            "memory unit"
        )

    value = (
        number
        * multiplier
    ).to_integral_value(
        rounding=ROUND_HALF_UP
    )

    return int(
        value
    )


def _parse_estimate_output(
    output,
    *,
    expected_model_key,
):
    if (
        not isinstance(
            output,
            str,
        )
        or not output.strip()
    ):
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio estimator returned "
            "no output"
        )

    if (
        "models match the provided model key"
        in output
    ):
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio estimator used "
            "ambiguous model matching"
        )

    model_match = (
        _MODEL_LINE_PATTERN.search(
            output
        )
    )

    if model_match is None:
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio estimator did not "
            "identify the estimated model"
        )

    reported_model = (
        model_match.group(
            "model"
        )
        .strip()
    )

    if (
        reported_model
        != expected_model_key
    ):
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio estimator returned "
            "a different model"
        )

    values = {}

    for match in (
        _MEMORY_LINE_PATTERN
        .finditer(
            output
        )
    ):
        label = match.group(
            "label"
        )

        if label in values:
            raise ModelWorkloadEstimationUnavailable(
                "LM Studio estimator returned "
                "duplicate memory estimates"
            )

        values[
            label
        ] = _memory_bytes(
            match.group(
                "amount"
            ),
            match.group(
                "unit"
            ),
        )

    required = {
        "Estimated GPU Memory",
        "Estimated Total Memory",
    }

    if set(
        values
    ) != required:
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio estimator output is "
            "missing required memory estimates"
        )

    confidence_match = (
        _CONFIDENCE_PATTERN.search(
            output
        )
    )

    confidence = (
        confidence_match.group(
            "value"
        )
        if confidence_match
        is not None
        else None
    )

    return (
        values[
            "Estimated GPU Memory"
        ],
        values[
            "Estimated Total Memory"
        ],
        confidence,
    )


def _positive_int(
    value,
    *,
    field_name,
):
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
        raise ModelWorkloadEstimationUnavailable(
            f"{field_name} must be "
            "a positive integer"
        )

    if value <= 0:
        raise ModelWorkloadEstimationUnavailable(
            f"{field_name} must be positive"
        )

    return value


def _gpu_ratio(
    value,
):
    if not isinstance(
        value,
        dict,
    ):
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio gpu load configuration "
            "must be an object"
        )

    if set(
        value
    ) != {
        "ratio",
    }:
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio gpu load configuration "
            "contains settings that the exact "
            "CLI estimator cannot reproduce"
        )

    ratio = value[
        "ratio"
    ]

    if (
        isinstance(
            ratio,
            bool,
        )
        or not isinstance(
            ratio,
            (
                int,
                float,
            ),
        )
    ):
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio gpu ratio must "
            "be numeric"
        )

    ratio = float(
        ratio
    )

    if not (
        0.0
        <= ratio
        <= 1.0
    ):
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio gpu ratio must "
            "be between 0 and 1"
        )

    return ratio


def _load_config_arguments(
    load_config,
):
    if load_config is None:
        return ()

    if not isinstance(
        load_config,
        dict,
    ):
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio load configuration "
            "must be an object"
        )

    unsupported = (
        set(
            load_config
        )
        - _SUPPORTED_LOAD_CONFIG_FIELDS
    )

    if unsupported:
        raise ModelWorkloadEstimationUnavailable(
            "LM Studio exact CLI estimator "
            "cannot faithfully reproduce "
            "saved load configuration fields: "
            + ", ".join(
                sorted(
                    unsupported
                )
            )
        )

    arguments = []

    if (
        "contextLength"
        in load_config
        and load_config[
            "contextLength"
        ]
        is not None
    ):
        context_length = _positive_int(
            load_config[
                "contextLength"
            ],
            field_name="contextLength",
        )

        arguments.extend(
            (
                "--context-length",
                str(
                    context_length
                ),
            )
        )

    if (
        "gpu"
        in load_config
        and load_config[
            "gpu"
        ]
        is not None
    ):
        ratio = _gpu_ratio(
            load_config[
                "gpu"
            ]
        )

        arguments.extend(
            (
                "--gpu",
                format(
                    ratio,
                    ".12g",
                ),
            )
        )

    if (
        "maxParallelPredictions"
        in load_config
        and load_config[
            "maxParallelPredictions"
        ]
        is not None
    ):
        parallel = _positive_int(
            load_config[
                "maxParallelPredictions"
            ],
            field_name=(
                "maxParallelPredictions"
            ),
        )

        arguments.extend(
            (
                "--parallel",
                str(
                    parallel
                ),
            )
        )

    return tuple(
        arguments
    )


def _default_command_runner(
    command,
    timeout_seconds,
):
    env = dict(
        os.environ
    )

    env[
        "NO_COLOR"
    ] = "1"

    env[
        "CI"
    ] = "1"

    return subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        text=True,
        capture_output=True,
        timeout=timeout_seconds,
        env=env,
        check=False,
    )


class LMStudioModelWorkloadEstimator:
    """
    Read-only LM Studio workload estimator.

    Exact downloaded-model identity is resolved through the LM Studio SDK.
    Resource estimates are requested through the provider's own CLI dry-run
    surface using:

        lms load --host HOST --port PORT --local --exact
            --estimate-only PATH

    This adapter never calls a load, unload, or model get-or-load surface.

    Only saved load configuration fields that the CLI can reproduce exactly
    are accepted. Unsupported fields fail closed rather than being omitted.
    """

    def __init__(
        self,
        *,
        client_factory=None,
        lms_path=None,
        command_runner=None,
        timeout_seconds=(
            DEFAULT_TIMEOUT_SECONDS
        ),
    ):
        if client_factory is None:
            client_factory = lms.Client

        if not callable(
            client_factory
        ):
            raise TypeError(
                "client_factory must be callable"
            )

        if command_runner is None:
            command_runner = (
                _default_command_runner
            )

        if not callable(
            command_runner
        ):
            raise TypeError(
                "command_runner must be callable"
            )

        if (
            isinstance(
                timeout_seconds,
                bool,
            )
            or not isinstance(
                timeout_seconds,
                (
                    int,
                    float,
                ),
            )
        ):
            raise TypeError(
                "timeout_seconds must be numeric"
            )

        if timeout_seconds <= 0:
            raise ValueError(
                "timeout_seconds must be positive"
            )

        if lms_path is not None:
            lms_path = _required_text(
                lms_path,
                field_name="lms_path",
            )

        self._client_factory = (
            client_factory
        )

        self._command_runner = (
            command_runner
        )

        self._lms_path = (
            lms_path
        )

        self._timeout_seconds = float(
            timeout_seconds
        )

    def _resolved_lms_path(
        self,
    ):
        if self._lms_path is not None:
            return self._lms_path

        value = shutil.which(
            "lms"
        )

        if value is None:
            raise ModelWorkloadEstimationUnavailable(
                "LM Studio CLI is unavailable"
            )

        return value

    def _exact_model_path(
        self,
        selection,
        api_host,
    ):
        client = None

        try:
            client = self._client_factory(
                api_host
            )

            downloaded = tuple(
                client.llm.list_downloaded()
            )

            matches = []

            for item in downloaded:
                info = getattr(
                    item,
                    "info",
                    None,
                )

                if (
                    getattr(
                        info,
                        "model_key",
                        None,
                    )
                    == selection.model_key
                ):
                    matches.append(
                        item
                    )

            if not matches:
                raise ModelWorkloadEstimationUnavailable(
                    "Selected LM Studio model "
                    "is not downloaded"
                )

            if len(matches) != 1:
                raise ModelWorkloadEstimationUnavailable(
                    "Selected LM Studio model "
                    "does not resolve to exactly "
                    "one downloaded model"
                )

            path = getattr(
                matches[0].info,
                "path",
                None,
            )

            return _required_text(
                path,
                field_name=(
                    "LM Studio model path"
                ),
            )

        except ModelWorkloadEstimationUnavailable:
            raise

        except Exception as exc:
            raise ModelWorkloadEstimationUnavailable(
                "LM Studio model identity "
                "could not be resolved"
            ) from exc

        finally:
            if client is not None:
                client.close()

    def estimate(
        self,
        selection,
    ):
        selection = (
            ModelSelection.from_value(
                selection
            )
        )

        if selection is None:
            raise ValueError(
                "selection is required"
            )

        if (
            selection.provider_id
            != LMSTUDIO_PROVIDER_ID
        ):
            raise ValueError(
                "LM Studio estimator requires "
                "provider_id='lmstudio'"
            )

        if selection.endpoint_url is None:
            raise ModelWorkloadEstimationUnavailable(
                "LM Studio estimator requires "
                "an endpoint_url"
            )

        api_host = (
            lmstudio_api_host_from_url(
                selection.endpoint_url
            )
        )

        (
            cli_host,
            cli_port,
        ) = _cli_host_port(
            selection.endpoint_url
        )

        exact_path = (
            self._exact_model_path(
                selection,
                api_host,
            )
        )

        config_arguments = (
            _load_config_arguments(
                selection.load_config
            )
        )

        command = (
            self._resolved_lms_path(),
            "load",
            "--host",
            cli_host,
            "--port",
            str(
                cli_port
            ),
            "--local",
            "--exact",
            "--estimate-only",
            exact_path,
            *config_arguments,
        )

        try:
            completed = (
                self._command_runner(
                    command,
                    self._timeout_seconds,
                )
            )
        except subprocess.TimeoutExpired as exc:
            raise ModelWorkloadEstimationUnavailable(
                "LM Studio resource estimate "
                "timed out"
            ) from exc
        except OSError as exc:
            raise ModelWorkloadEstimationUnavailable(
                "LM Studio resource estimator "
                "could not be started"
            ) from exc

        try:
            returncode = (
                completed.returncode
            )

            stdout = (
                completed.stdout
                or ""
            )

            stderr = (
                completed.stderr
                or ""
            )
        except AttributeError as exc:
            raise TypeError(
                "command_runner must return "
                "a subprocess-like result"
            ) from exc

        output = (
            stdout
            + "\n"
            + stderr
        )

        if returncode != 0:
            detail = (
                stderr.strip()
                or stdout.strip()
                or (
                    "LM Studio estimator "
                    "failed"
                )
            )

            raise ModelWorkloadEstimationUnavailable(
                detail
            )

        (
            accelerator_bytes,
            total_bytes,
            confidence,
        ) = _parse_estimate_output(
            output,
            expected_model_key=(
                selection.model_key
            ),
        )

        return ModelWorkloadEstimate(
            provider_id=(
                selection.provider_id
            ),
            endpoint_url=(
                selection.endpoint_url
            ),
            model_key=(
                selection.model_key
            ),
            provider_resource_id=(
                exact_path
            ),
            estimated_accelerator_memory_bytes=(
                accelerator_bytes
            ),
            estimated_total_memory_bytes=(
                total_bytes
            ),
            source=(
                "lmstudio_cli_estimate_only"
            ),
            confidence=confidence,
            notes=(
                (
                    "LM Studio reports total "
                    "memory separately from GPU "
                    "memory; no independent host "
                    "RAM estimate is inferred."
                ),
            ),
        )
