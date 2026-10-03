from types import SimpleNamespace
import subprocess

import pytest

from app.lmstudio_model_workload_estimator import (
    LMStudioModelWorkloadEstimator,
)
from app.model_selection import (
    ModelSelection,
)
from app.model_workload_estimator import (
    ModelWorkloadEstimationUnavailable,
)


GIB = 1024**3


class FakeDownloaded:
    def __init__(
        self,
        model_key,
        path,
    ):
        self.info = SimpleNamespace(
            model_key=model_key,
            path=path,
        )


class FakeLlm:
    def __init__(
        self,
        downloaded,
    ):
        self.downloaded = tuple(
            downloaded
        )

        self.list_downloaded_calls = 0

    def list_downloaded(
        self,
    ):
        self.list_downloaded_calls += 1

        return self.downloaded

    def load_new_instance(
        self,
        *_args,
        **_kwargs,
    ):
        pytest.fail(
            "estimator must never load models"
        )

    def unload(
        self,
        *_args,
        **_kwargs,
    ):
        pytest.fail(
            "estimator must never unload models"
        )

    def model(
        self,
        *_args,
        **_kwargs,
    ):
        pytest.fail(
            "estimator must never use "
            "get-or-load"
        )


class FakeClient:
    def __init__(
        self,
        downloaded,
    ):
        self.llm = FakeLlm(
            downloaded
        )

        self.closed = False

    def close(
        self,
    ):
        self.closed = True


def client_factory_for(
    downloaded,
):
    clients = []
    hosts = []

    def factory(
        host,
    ):
        hosts.append(
            host
        )

        client = FakeClient(
            downloaded
        )

        clients.append(
            client
        )

        return client

    return (
        factory,
        clients,
        hosts,
    )


def selection(
    *,
    model_key="model-a",
    load_config=None,
):
    return ModelSelection(
        provider_id="lmstudio",
        endpoint_url=(
            "http://127.0.0.1:1234"
        ),
        model_key=model_key,
        load_config=load_config,
    )


def successful_output(
    *,
    model_key="model-a",
    gpu="3.65 GiB",
    total="5.44 GiB",
    confidence=None,
):
    lines = [
        f"Model: {model_key}",
        (
            "Estimated GPU Memory:   "
            + gpu
        ),
        (
            "Estimated Total Memory: "
            + total
        ),
    ]

    if confidence is not None:
        lines.append(
            "Confidence: "
            + confidence
        )

    lines.extend(
        (
            "",
            (
                "Estimate: This model may "
                "be loaded."
            ),
            "",
        )
    )

    return "\n".join(
        lines
    )


def test_estimator_uses_exact_provider_path_and_config():
    factory, clients, hosts = (
        client_factory_for(
            (
                FakeDownloaded(
                    "model-a",
                    (
                        "publisher/repo/"
                        "model.Q4_K_M.gguf"
                    ),
                ),
            )
        )
    )

    calls = []

    def runner(
        command,
        timeout_seconds,
    ):
        calls.append(
            (
                command,
                timeout_seconds,
            )
        )

        return subprocess.CompletedProcess(
            command,
            0,
            stdout="",
            stderr=successful_output(),
        )

    estimator = (
        LMStudioModelWorkloadEstimator(
            client_factory=factory,
            lms_path="/opt/lms",
            command_runner=runner,
            timeout_seconds=12,
        )
    )

    result = estimator.estimate(
        selection(
            load_config={
                "gpu": {
                    "ratio": 0.625,
                },
                "contextLength": 8192,
                "maxParallelPredictions": 2,
            }
        )
    )

    assert hosts == [
        "127.0.0.1:1234",
    ]

    assert len(
        clients
    ) == 1

    assert clients[0].closed is True

    assert calls == [
        (
            (
                "/opt/lms",
                "load",
                "--host",
                "127.0.0.1",
                "--port",
                "1234",
                "--local",
                "--exact",
                "--estimate-only",
                (
                    "publisher/repo/"
                    "model.Q4_K_M.gguf"
                ),
                "--context-length",
                "8192",
                "--gpu",
                "0.625",
                "--parallel",
                "2",
            ),
            12.0,
        ),
    ]

    assert (
        result.provider_resource_id
        == (
            "publisher/repo/"
            "model.Q4_K_M.gguf"
        )
    )

    assert (
        result
        .estimated_accelerator_memory_bytes
        == round(
            3.65 * GIB
        )
    )

    assert (
        result
        .estimated_total_memory_bytes
        == round(
            5.44 * GIB
        )
    )


def test_estimator_parses_low_confidence():
    factory, _clients, _hosts = (
        client_factory_for(
            (
                FakeDownloaded(
                    "model-a",
                    "model-a",
                ),
            )
        )
    )

    def runner(
        command,
        _timeout,
    ):
        return subprocess.CompletedProcess(
            command,
            0,
            stdout="",
            stderr=successful_output(
                gpu="2.33 GiB",
                total="2.33 GiB",
                confidence="LOW",
            ),
        )

    result = (
        LMStudioModelWorkloadEstimator(
            client_factory=factory,
            lms_path="/opt/lms",
            command_runner=runner,
        )
        .estimate(
            selection()
        )
    )

    assert result.confidence == "low"

    assert (
        result
        .estimated_accelerator_memory_bytes
        == result
        .estimated_total_memory_bytes
    )


def test_estimator_supports_decimal_units():
    factory, _clients, _hosts = (
        client_factory_for(
            (
                FakeDownloaded(
                    "model-a",
                    "model-a",
                ),
            )
        )
    )

    def runner(
        command,
        _timeout,
    ):
        return subprocess.CompletedProcess(
            command,
            0,
            stdout=successful_output(
                gpu="2.00 GB",
                total="3.00 GB",
            ),
            stderr="",
        )

    result = (
        LMStudioModelWorkloadEstimator(
            client_factory=factory,
            lms_path="/opt/lms",
            command_runner=runner,
        )
        .estimate(
            selection()
        )
    )

    assert (
        result
        .estimated_accelerator_memory_bytes
        == 2_000_000_000
    )

    assert (
        result
        .estimated_total_memory_bytes
        == 3_000_000_000
    )


def test_estimator_rejects_flash_attention_config_instead_of_guessing():
    factory, _clients, _hosts = (
        client_factory_for(
            (
                FakeDownloaded(
                    "model-a",
                    "model-a",
                ),
            )
        )
    )

    called = []

    def runner(
        *_args,
    ):
        called.append(
            True
        )

        pytest.fail(
            "unsupported config must fail "
            "before invoking CLI"
        )

    estimator = (
        LMStudioModelWorkloadEstimator(
            client_factory=factory,
            lms_path="/opt/lms",
            command_runner=runner,
        )
    )

    with pytest.raises(
        ModelWorkloadEstimationUnavailable,
        match="flashAttention",
    ):
        estimator.estimate(
            selection(
                load_config={
                    "gpu": {
                        "ratio": 0.625,
                    },
                    "contextLength": 8192,
                    "flashAttention": True,
                }
            )
        )

    assert called == []


def test_estimator_rejects_other_unreproducible_config_fields():
    factory, _clients, _hosts = (
        client_factory_for(
            (
                FakeDownloaded(
                    "model-a",
                    "model-a",
                ),
            )
        )
    )

    estimator = (
        LMStudioModelWorkloadEstimator(
            client_factory=factory,
            lms_path="/opt/lms",
            command_runner=(
                lambda *_args: (
                    pytest.fail(
                        "CLI must not run"
                    )
                )
            ),
        )
    )

    with pytest.raises(
        ModelWorkloadEstimationUnavailable,
        match="keepModelInMemory",
    ):
        estimator.estimate(
            selection(
                load_config={
                    "keepModelInMemory": True,
                }
            )
        )


def test_estimator_requires_exactly_one_downloaded_model():
    factory, _clients, _hosts = (
        client_factory_for(
            ()
        )
    )

    estimator = (
        LMStudioModelWorkloadEstimator(
            client_factory=factory,
            lms_path="/opt/lms",
            command_runner=(
                lambda *_args: (
                    pytest.fail(
                        "CLI must not run"
                    )
                )
            ),
        )
    )

    with pytest.raises(
        ModelWorkloadEstimationUnavailable,
        match="not downloaded",
    ):
        estimator.estimate(
            selection()
        )

    duplicate_factory, _, _ = (
        client_factory_for(
            (
                FakeDownloaded(
                    "model-a",
                    "one",
                ),
                FakeDownloaded(
                    "model-a",
                    "two",
                ),
            )
        )
    )

    duplicate_estimator = (
        LMStudioModelWorkloadEstimator(
            client_factory=(
                duplicate_factory
            ),
            lms_path="/opt/lms",
            command_runner=(
                lambda *_args: (
                    pytest.fail(
                        "CLI must not run"
                    )
                )
            ),
        )
    )

    with pytest.raises(
        ModelWorkloadEstimationUnavailable,
        match="exactly one",
    ):
        duplicate_estimator.estimate(
            selection()
        )


def test_estimator_rejects_ambiguous_cli_output():
    factory, _clients, _hosts = (
        client_factory_for(
            (
                FakeDownloaded(
                    "model-a",
                    "model-a",
                ),
            )
        )
    )

    def runner(
        command,
        _timeout,
    ):
        return subprocess.CompletedProcess(
            command,
            0,
            stdout="",
            stderr=(
                "W 2 models match the provided "
                "model key on the same device. "
                "Loading the first one.\n"
                + successful_output()
            ),
        )

    estimator = (
        LMStudioModelWorkloadEstimator(
            client_factory=factory,
            lms_path="/opt/lms",
            command_runner=runner,
        )
    )

    with pytest.raises(
        ModelWorkloadEstimationUnavailable,
        match="ambiguous",
    ):
        estimator.estimate(
            selection()
        )


def test_estimator_rejects_wrong_reported_model():
    factory, _clients, _hosts = (
        client_factory_for(
            (
                FakeDownloaded(
                    "model-a",
                    "model-a",
                ),
            )
        )
    )

    def runner(
        command,
        _timeout,
    ):
        return subprocess.CompletedProcess(
            command,
            0,
            stdout="",
            stderr=successful_output(
                model_key="model-b",
            ),
        )

    with pytest.raises(
        ModelWorkloadEstimationUnavailable,
        match="different model",
    ):
        (
            LMStudioModelWorkloadEstimator(
                client_factory=factory,
                lms_path="/opt/lms",
                command_runner=runner,
            )
            .estimate(
                selection()
            )
        )


def test_estimator_rejects_incomplete_output():
    factory, _clients, _hosts = (
        client_factory_for(
            (
                FakeDownloaded(
                    "model-a",
                    "model-a",
                ),
            )
        )
    )

    def runner(
        command,
        _timeout,
    ):
        return subprocess.CompletedProcess(
            command,
            0,
            stdout="",
            stderr=(
                "Model: model-a\n"
                "Estimated GPU Memory: "
                "2.00 GiB\n"
            ),
        )

    with pytest.raises(
        ModelWorkloadEstimationUnavailable,
        match="missing required",
    ):
        (
            LMStudioModelWorkloadEstimator(
                client_factory=factory,
                lms_path="/opt/lms",
                command_runner=runner,
            )
            .estimate(
                selection()
            )
        )


def test_estimator_reports_cli_failure():
    factory, _clients, _hosts = (
        client_factory_for(
            (
                FakeDownloaded(
                    "model-a",
                    "model-a",
                ),
            )
        )
    )

    def runner(
        command,
        _timeout,
    ):
        return subprocess.CompletedProcess(
            command,
            1,
            stdout="",
            stderr="Model not found",
        )

    with pytest.raises(
        ModelWorkloadEstimationUnavailable,
        match="Model not found",
    ):
        (
            LMStudioModelWorkloadEstimator(
                client_factory=factory,
                lms_path="/opt/lms",
                command_runner=runner,
            )
            .estimate(
                selection()
            )
        )


def test_estimator_reports_timeout():
    factory, _clients, _hosts = (
        client_factory_for(
            (
                FakeDownloaded(
                    "model-a",
                    "model-a",
                ),
            )
        )
    )

    def runner(
        command,
        timeout,
    ):
        raise subprocess.TimeoutExpired(
            command,
            timeout,
        )

    with pytest.raises(
        ModelWorkloadEstimationUnavailable,
        match="timed out",
    ):
        (
            LMStudioModelWorkloadEstimator(
                client_factory=factory,
                lms_path="/opt/lms",
                command_runner=runner,
            )
            .estimate(
                selection()
            )
        )


def test_estimator_rejects_wrong_provider():
    estimator = (
        LMStudioModelWorkloadEstimator(
            client_factory=(
                lambda _host: (
                    pytest.fail(
                        "client must not be created"
                    )
                )
            ),
            lms_path="/opt/lms",
            command_runner=(
                lambda *_args: (
                    pytest.fail(
                        "CLI must not run"
                    )
                )
            ),
        )
    )

    with pytest.raises(
        ValueError,
        match="provider_id='lmstudio'",
    ):
        estimator.estimate(
            ModelSelection(
                provider_id="other",
                endpoint_url=(
                    "http://127.0.0.1:1234"
                ),
                model_key="model-a",
            )
        )
