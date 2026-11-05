import requests

from app.builtin_speech_provider_catalog import (
    BuiltinSpeechProviderCatalog,
)
from app.qwen_speech_workload_state import (
    QwenSpeechWorkloadStateResolver,
    _qwen_health_url,
)
from app.speech_provider_selection import (
    SpeechProviderSelection,
)
from app.speech_workload_state import (
    RESIDENT,
    UNKNOWN,
)


MODEL_ID = (
    "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"
)


def qwen_descriptor():
    return next(
        provider
        for provider
        in (
            BuiltinSpeechProviderCatalog()
            .list_providers()
        )
        if (
            provider.provider_id
            == "qwen"
        )
    )


def qwen_selection(
    *,
    endpoint_url=(
        "http://127.0.0.1:9000/"
        "api/synthesize"
    ),
    model=MODEL_ID,
    attention="sdpa",
):
    runtime = {
        "model": model,
    }

    if attention is not None:
        runtime[
            "attention"
        ] = attention

    return SpeechProviderSelection(
        provider_id="qwen",
        deployment="local",
        endpoint_url=endpoint_url,
        config={
            "runtime": runtime,
        },
    )


class FakeResponse:
    def __init__(
        self,
        payload,
        *,
        error=None,
    ):
        self.payload = payload
        self.error = error

    def raise_for_status(
        self,
    ):
        if self.error is not None:
            raise self.error

    def json(
        self,
    ):
        return self.payload


def test_health_url_uses_qwen_service_root():
    assert _qwen_health_url(
        (
            "http://speech.test:9000/"
            "api/synthesize?ignored=yes"
        )
    ) == (
        "http://speech.test:9000/health"
    )


def test_matching_ready_qwen_health_proves_resident():
    calls = []

    def get(
        url,
        *,
        timeout,
    ):
        calls.append(
            (
                url,
                timeout,
            )
        )

        return FakeResponse(
            {
                "ready": True,
                "provider_id": "qwen",
                "model": MODEL_ID,
                "attention": "sdpa",
                "cached_voices": 0,
            }
        )

    state = (
        QwenSpeechWorkloadStateResolver(
            get=get
        )
        .inspect(
            qwen_selection(),
            qwen_descriptor(),
        )
    )

    assert (
        state.residency
        == RESIDENT
    )

    assert state.resource_id is None

    assert state.workload_id == (
        "speech:qwen:"
        "Qwen3-TTS-12Hz-1.7B-CustomVoice"
    )

    assert calls == [
        (
            "http://127.0.0.1:9000/health",
            2.0,
        ),
    ]

    assert any(
        "does not report"
        in note
        for note
        in state.notes
    )


def test_qwen_health_model_mismatch_is_unknown():
    def get(
        _url,
        *,
        timeout,
    ):
        assert timeout == 2.0

        return FakeResponse(
            {
                "ready": True,
                "provider_id": "qwen",
                "model": "different-model",
                "attention": "sdpa",
            }
        )

    state = (
        QwenSpeechWorkloadStateResolver(
            get=get
        )
        .inspect(
            qwen_selection(),
            qwen_descriptor(),
        )
    )

    assert (
        state.residency
        == UNKNOWN
    )

    assert any(
        "resident model"
        in note
        for note
        in state.notes
    )


def test_qwen_health_attention_mismatch_is_unknown():
    def get(
        _url,
        *,
        timeout,
    ):
        assert timeout == 2.0

        return FakeResponse(
            {
                "ready": True,
                "provider_id": "qwen",
                "model": MODEL_ID,
                "attention": (
                    "flash_attention_2"
                ),
            }
        )

    state = (
        QwenSpeechWorkloadStateResolver(
            get=get
        )
        .inspect(
            qwen_selection(),
            qwen_descriptor(),
        )
    )

    assert (
        state.residency
        == UNKNOWN
    )

    assert any(
        "attention"
        in note
        for note
        in state.notes
    )


def test_qwen_health_not_ready_is_unknown_not_absent():
    def get(
        _url,
        *,
        timeout,
    ):
        assert timeout == 2.0

        return FakeResponse(
            {
                "ready": False,
                "provider_id": "qwen",
                "model": MODEL_ID,
                "attention": "sdpa",
            }
        )

    state = (
        QwenSpeechWorkloadStateResolver(
            get=get
        )
        .inspect(
            qwen_selection(),
            qwen_descriptor(),
        )
    )

    assert (
        state.residency
        == UNKNOWN
    )


def test_unreachable_qwen_health_is_unknown():
    def get(
        _url,
        *,
        timeout,
    ):
        assert timeout == 2.0

        raise requests.ConnectionError(
            "offline"
        )

    state = (
        QwenSpeechWorkloadStateResolver(
            get=get
        )
        .inspect(
            qwen_selection(),
            qwen_descriptor(),
        )
    )

    assert (
        state.residency
        == UNKNOWN
    )

    assert any(
        "could not be read"
        in note
        for note
        in state.notes
    )


def test_qwen_without_runtime_identity_is_unknown_without_http():
    calls = []

    def get(
        _url,
        *,
        timeout,
    ):
        calls.append(
            timeout
        )

        raise AssertionError(
            "HTTP must not be called"
        )

    selection = (
        SpeechProviderSelection(
            provider_id="qwen",
            deployment="local",
            endpoint_url=(
                "http://127.0.0.1:9000/"
                "api/synthesize"
            ),
            config=None,
        )
    )

    state = (
        QwenSpeechWorkloadStateResolver(
            get=get
        )
        .inspect(
            selection,
            qwen_descriptor(),
        )
    )

    assert (
        state.residency
        == UNKNOWN
    )

    assert calls == []


def test_qwen_attention_can_be_unspecified_for_residency_match():
    def get(
        _url,
        *,
        timeout,
    ):
        assert timeout == 2.0

        return FakeResponse(
            {
                "ready": True,
                "provider_id": "qwen",
                "model": MODEL_ID,
                "attention": "sdpa",
            }
        )

    state = (
        QwenSpeechWorkloadStateResolver(
            get=get
        )
        .inspect(
            qwen_selection(
                attention=None
            ),
            qwen_descriptor(),
        )
    )

    assert (
        state.residency
        == RESIDENT
    )


def test_matching_qwen_health_preserves_exact_resource_identity():
    def get(
        _url,
        *,
        timeout,
    ):
        assert timeout == 2.0

        return FakeResponse(
            {
                "ready": True,
                "provider_id": "qwen",
                "model": MODEL_ID,
                "attention": "sdpa",
                "device": "cuda:0",
                "dtype": "bfloat16",
                "resource_id": (
                    "nvidia:GPU-example"
                ),
                "cached_voices": 0,
            }
        )

    state = (
        QwenSpeechWorkloadStateResolver(
            get=get
        )
        .inspect(
            qwen_selection(),
            qwen_descriptor(),
        )
    )

    assert (
        state.residency
        == RESIDENT
    )

    assert state.resource_id == (
        "nvidia:GPU-example"
    )

    assert any(
        "exact compute resource"
        in note
        for note
        in state.notes
    )


def test_matching_qwen_health_with_invalid_resource_identity_stays_resident():
    def get(
        _url,
        *,
        timeout,
    ):
        assert timeout == 2.0

        return FakeResponse(
            {
                "ready": True,
                "provider_id": "qwen",
                "model": MODEL_ID,
                "attention": "sdpa",
                "resource_id": "",
            }
        )

    state = (
        QwenSpeechWorkloadStateResolver(
            get=get
        )
        .inspect(
            qwen_selection(),
            qwen_descriptor(),
        )
    )

    assert (
        state.residency
        == RESIDENT
    )

    assert state.resource_id is None

    assert any(
        "does not report"
        in note
        for note
        in state.notes
    )


def test_qwen_operational_status_reports_unavailable():
    def get(
        _url,
        *,
        timeout,
    ):
        assert timeout == 2.0

        raise requests.ConnectionError(
            "offline"
        )

    status = (
        QwenSpeechWorkloadStateResolver(
            get=get
        )
        .inspect_status(
            qwen_selection(
                endpoint_url=(
                    "http://remote.test:9000/"
                    "api/synthesize"
                )
            )
        )
    )

    assert status.status == "unavailable"

    assert status.endpoint_url == (
        "http://remote.test:9000/"
        "api/synthesize"
    )


def test_qwen_operational_status_reports_not_ready():
    def get(
        _url,
        *,
        timeout,
    ):
        assert timeout == 2.0

        return FakeResponse(
            {
                "ready": False,
                "provider_id": "qwen",
                "model": MODEL_ID,
                "attention": "sdpa",
            }
        )

    status = (
        QwenSpeechWorkloadStateResolver(
            get=get
        )
        .inspect_status(
            qwen_selection()
        )
    )

    assert status.status == "not_ready"


def test_qwen_operational_status_reports_identity_mismatch():
    def get(
        _url,
        *,
        timeout,
    ):
        assert timeout == 2.0

        return FakeResponse(
            {
                "ready": True,
                "provider_id": "qwen",
                "model": "wrong-model",
                "attention": "sdpa",
            }
        )

    status = (
        QwenSpeechWorkloadStateResolver(
            get=get
        )
        .inspect_status(
            qwen_selection()
        )
    )

    assert (
        status.status
        == "identity_mismatch"
    )

    assert (
        status.reported_model
        == "wrong-model"
    )


def test_qwen_operational_status_reports_ready_resource():
    def get(
        _url,
        *,
        timeout,
    ):
        assert timeout == 2.0

        return FakeResponse(
            {
                "ready": True,
                "provider_id": "qwen",
                "model": MODEL_ID,
                "attention": "sdpa",
                "resource_id": (
                    "nvidia:GPU-example"
                ),
            }
        )

    status = (
        QwenSpeechWorkloadStateResolver(
            get=get
        )
        .inspect_status(
            qwen_selection()
        )
    )

    assert status.status == "ready"

    assert status.resource_id == (
        "nvidia:GPU-example"
    )

    assert (
        status.configured_model
        == MODEL_ID
    )

    assert (
        status.reported_model
        == MODEL_ID
    )
