"""faster-qwen3-tts sidecar engine: contract and streaming events.

The engine mirrors QwenRuntimeService (synthesize, provision_voice,
health_payload) and adds synthesize_stream, an NDJSON event generator
carrying base64 PCM-16 fragments. These tests use fake wrapper models;
no GPU or faster_qwen3_tts install is required.
"""

import base64
import json
import sys
import threading
from pathlib import Path

import pytest

from services.qwen_tts_service import (
    FasterQwenRuntimeService,
    QwenRuntimeModelMismatch,
    QwenVoiceAssetError,
    QwenVoiceAssetNotFound,
    QwenVoiceAssetStore,
    create_app,
)


MODEL_ID = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"


def write_voice(
    root,
    *,
    voice_id="rowan-canonical",
    transcript="This is the exact reference transcript.",
    language="English",
):
    import numpy as np

    voice_dir = Path(root) / voice_id
    voice_dir.mkdir(parents=True, exist_ok=True)

    (voice_dir / "reference.txt").write_text(
        transcript,
        encoding="utf-8",
    )

    (voice_dir / "metadata.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "provider_id": "qwen",
                "voice_id": voice_id,
                "language": language,
            }
        ),
        encoding="utf-8",
    )

    (voice_dir / "reference.wav").write_bytes(
        b"RIFF\x00\x00\x00\x00WAVEfake"
    )

    np.save(
        str(voice_dir / "xvec.npy"),
        np.zeros(8, dtype="float32"),
    )

    return voice_dir


def request_payload(
    *,
    voice_id="rowan-canonical",
    model=MODEL_ID,
    attention="sdpa",
    emotion=None,
):
    payload = {
        "text": "Hello from Rowan.",
        "companion_id": "rowan",
        "voice_id": voice_id,
        "runtime": {
            "model": model,
            "attention": attention,
            "generation": {},
        },
    }

    if emotion is not None:
        payload["emotion"] = emotion

    return payload


class FakeFasterModel:
    def __init__(self):
        self.device = "cpu"
        self.sample_rate = 24000
        self.clone_calls = []
        self.stream_calls = []

    def generate_voice_clone(
        self,
        *,
        text,
        language,
        instruct,
        voice_clone_prompt=None,
        **generation,
    ):
        import numpy as np

        self.clone_calls.append(
            {
                "text": text,
                "language": language,
                "voice_clone_prompt": (
                    voice_clone_prompt
                ),
                "instruct": instruct,
                "generation": generation,
            }
        )

        return (
            [np.zeros(4, dtype="float32")],
            24000,
        )

    def generate_voice_clone_streaming(
        self,
        *,
        text,
        language,
        voice_clone_prompt,
        instruct,
        chunk_size,
        **generation,
    ):
        import numpy as np

        self.stream_calls.append(
            {
                "text": text,
                "language": language,
                "chunk_size": chunk_size,
                "instruct": instruct,
            }
        )

        yield (
            np.ones(4, dtype="float32"),
            24000,
            {"steps": 8},
        )
        yield (
            np.full(4, -1.0, dtype="float32"),
            24000,
            {"steps": 16},
        )


def faster_service(
    tmp_path,
    *,
    with_embedding=True,
):
    write_voice(tmp_path)

    if not with_embedding:
        (
            Path(tmp_path)
            / "rowan-canonical"
            / "xvec.npy"
        ).unlink()

    model = FakeFasterModel()

    service = FasterQwenRuntimeService(
        model=model,
        model_id=MODEL_ID,
        attention="sdpa",
        voice_store=QwenVoiceAssetStore(tmp_path),
        wav_encoder=(
            lambda wav, sample_rate: (
                b"RIFF\x00\x00\x00\x00WAVEfk"
            )
        ),
    )

    return service, model


def test_health_payload_advertises_engine(tmp_path):
    service, _model = faster_service(tmp_path)

    health = service.health_payload()

    assert health["ready"] is True
    assert health["engine"] == "faster-qwen3-tts"
    assert health["streaming"] is True
    assert health["model"] == MODEL_ID
    assert health["stream_chunk_size"] == 8


def test_health_payload_advertises_backend(tmp_path):
    service, _model = faster_service(tmp_path)
    assert service.health_payload()["backend"] == "torch"

    ggml_service, _ = faster_service(tmp_path)
    ggml_service.backend = "ggml"
    assert ggml_service.health_payload()["backend"] == "ggml"


def test_ggml_backend_omits_instruct_on_clone(tmp_path):
    # qwentts.cpp rejects base-model instruct; the clone path runs
    # the base model, so the GGML backend must not forward instruct.
    service, model = faster_service(tmp_path)
    service.backend = "ggml"

    service.synthesize(request_payload(emotion="excited"))

    call = model.clone_calls[0]
    assert call["instruct"] is None

    # GGML cannot consume torch prompt objects: the raw embedding
    # goes over as a flat float32 ref_spk_emb with xvec_only.
    assert call["voice_clone_prompt"] is None
    emb = call["generation"]["ref_spk_emb"]
    assert emb.dtype == "float32"
    assert emb.ndim == 1
    assert call["generation"]["xvec_only"] is True


def test_load_faster_runtime_model_ggml_kwargs(monkeypatch):
    # GGML load must pass backend/quant only: device/dtype/attn/
    # max_seq_len are torch-backend arguments and would be rejected.
    import types

    captured = {}

    class FakeGGMLModel:
        def warmup(self):
            captured["warmup"] = True

    class FakeFasterQwen3TTS:
        @classmethod
        def from_pretrained(cls, model_path, **kwargs):
            captured["path"] = model_path
            captured["kwargs"] = kwargs
            return FakeGGMLModel()

    fake_module = types.ModuleType("faster_qwen3_tts")
    fake_module.FasterQwen3TTS = FakeFasterQwen3TTS
    monkeypatch.setitem(
        sys.modules, "faster_qwen3_tts", fake_module
    )

    from services.tts_faster_runtime import (
        load_faster_runtime_model,
    )

    model = load_faster_runtime_model(
        "/models/Qwen",
        device="cuda",
        dtype="float16",
        attention="sdpa",
        backend="ggml",
        quant="BF16",
    )

    assert isinstance(model, FakeGGMLModel)
    assert captured["path"] == "/models/Qwen"
    assert captured["kwargs"] == {
        "backend": "ggml",
        "quant": "BF16",
    }
    # GGML skips warmup(): the CUDA-graph capture warmup is a
    # torch-backend concern; GGML has no equivalent.
    assert "warmup" not in captured


def test_blocking_synthesize_returns_wav(tmp_path):
    service, model = faster_service(tmp_path)

    content = service.synthesize(request_payload())

    assert content == b"RIFF\x00\x00\x00\x00WAVEfk"

    assert len(model.clone_calls) == 1

    call = model.clone_calls[0]
    assert call["text"] == "Hello from Rowan."
    assert call["language"] == "English"
    assert call["instruct"]

    prompt = call["voice_clone_prompt"]
    assert "ref_spk_embedding" in prompt


def test_blocking_synthesize_rejects_model_mismatch(tmp_path):
    service, _model = faster_service(tmp_path)

    with pytest.raises(QwenRuntimeModelMismatch):
        service.synthesize(
            request_payload(
                model="Qwen/Qwen3-TTS-12Hz-0.6B-Base"
            )
        )


def test_synthesize_requires_stored_embedding(tmp_path):
    service, _model = faster_service(
        tmp_path,
        with_embedding=False,
    )

    with pytest.raises(QwenVoiceAssetError):
        service.synthesize(request_payload())


def test_unknown_voice_raises_not_found(tmp_path):
    service, _model = faster_service(tmp_path)

    with pytest.raises(QwenVoiceAssetNotFound):
        service.synthesize(
            request_payload(voice_id="ghost-voice")
        )


def test_stream_events_meta_audio_done(tmp_path):
    service, model = faster_service(tmp_path)

    events = list(
        service.synthesize_stream(request_payload())
    )

    assert events[0] == {
        "type": "meta",
        "sample_rate": 24000,
        "format": "pcm_s16le",
    }

    audio = [e for e in events if e["type"] == "audio"]
    assert len(audio) == 2

    first = base64.b64decode(audio[0]["data_b64"])
    # 4 samples of float32 1.0 -> 4 x int16 = 8 bytes, full scale.
    assert len(first) == 8
    assert first[:2] == (32767).to_bytes(2, "little")

    last = base64.b64decode(audio[-1]["data_b64"])
    assert last[:2] == (-32767).to_bytes(2, "little", signed=True)

    assert events[-1] == {"type": "done"}

    assert model.stream_calls[0]["chunk_size"] == 8


def test_stream_validation_is_eager(tmp_path):
    service, _model = faster_service(tmp_path)

    with pytest.raises(QwenRuntimeModelMismatch):
        service.synthesize_stream(
            request_payload(
                model="Qwen/Qwen3-TTS-12Hz-0.6B-Base"
            )
        )


def test_stream_error_event_on_generation_failure(tmp_path):
    service, model = faster_service(tmp_path)

    def broken_stream(**kwargs):
        raise RuntimeError("boom")
        yield  # pragma: no cover

    model.generate_voice_clone_streaming = broken_stream

    events = list(
        service.synthesize_stream(request_payload())
    )

    assert len(events) == 1
    assert events[0]["type"] == "error"
    # The detail must carry the exception class and message: the
    # generic-only form made the 3090box seed TypeError and the
    # Bazzite stream failure invisible from the client side.
    assert events[0]["detail"].startswith(
        "faster-qwen3-tts streaming failed: "
    )
    assert "RuntimeError" in events[0]["detail"]
    assert "boom" in events[0]["detail"]


def test_stream_generator_close_on_foreign_thread(tmp_path):
    # Regression (Bazzite 2026-12-24): interpreter shutdown closes a
    # suspended stream generator on a thread other than the one that
    # acquired the lock. RLock.release() raised 'cannot release
    # un-acquired lock' there (visible as 'Exception ignored in:
    # <generator object ...>'). The service now uses a plain Lock,
    # whose release is thread-agnostic; whole-stream exclusivity is
    # unchanged.
    service, _model = faster_service(tmp_path)

    gen = service.synthesize_stream(request_payload())
    first = next(gen)  # acquires the lock, yields meta
    assert first["type"] == "meta"

    errors = []

    def close_from_other_thread():
        try:
            gen.close()
        except RuntimeError as exc:
            errors.append(exc)

    thread = threading.Thread(target=close_from_other_thread)
    thread.start()
    thread.join(timeout=10)
    assert not thread.is_alive()

    assert errors == []

    # The lock came back: a fresh synthesis can take it.
    assert service._lock.acquire(blocking=False)
    service._lock.release()


def test_provision_voice_contract(tmp_path):
    service, _model = faster_service(tmp_path)

    # Provisioning through the engine reuses the canonical store;
    # a minimal replay of an already provisioned voice is enough to
    # prove the delegation exists and returns the shared receipt shape.
    receipt = service.provision_voice(
        {
            "operation_id": "op-1",
            "audio_base64": base64.b64encode(
                b"RIFF\x00\x00\x00\x00WAVEfake"
            ).decode(),
            "reference_text": "This is the exact reference transcript.",
            "language": "English",
            "media_type": "audio/wav",
        }
    )

    assert receipt["provider_id"] == "qwen"
    # Fresh provisioning stores audio + transcript only; the Creator
    # flow's extraction step adds the xvec the engine synthesizes from.
    assert receipt["speaker_embedding"] is False


def test_seed_is_applied_to_torch_not_forwarded(tmp_path):
    import torch

    service, model = faster_service(tmp_path)

    payload = request_payload()
    payload["runtime"]["generation"] = {"seed": 4404}

    service.synthesize(payload)

    # The wrapper has no seed kwarg: it must be consumed here and
    # applied to torch instead of forwarded (which raised TypeError
    # and surfaced as a 503 on every seeded request).
    assert "seed" not in model.clone_calls[0]
    assert torch.initial_seed() == 4404


def test_stream_seed_is_applied_not_forwarded(tmp_path):
    service, model = faster_service(tmp_path)

    payload = request_payload()
    payload["runtime"]["generation"] = {"seed": 1234}

    list(service.synthesize_stream(payload))

    assert "seed" not in model.stream_calls[0]
    assert model.stream_calls[0]["chunk_size"] == 8


def test_http_stream_endpoint_ndjson(tmp_path):
    from fastapi.testclient import TestClient

    service, _model = faster_service(tmp_path)
    client = TestClient(create_app(service))

    response = client.post(
        "/api/synthesize/stream",
        json=request_payload(),
    )

    assert response.status_code == 200
    assert (
        response.headers["content-type"]
        .startswith("application/x-ndjson")
    )

    events = [
        json.loads(line)
        for line in response.text.splitlines()
        if line.strip()
    ]

    assert events[0]["type"] == "meta"
    assert sum(1 for e in events if e["type"] == "audio") == 2
    assert events[-1]["type"] == "done"


def test_http_stream_endpoint_maps_validation_errors(tmp_path):
    from fastapi.testclient import TestClient

    service, _model = faster_service(tmp_path)
    client = TestClient(create_app(service))

    mismatch = client.post(
        "/api/synthesize/stream",
        json=request_payload(
            model="Qwen/Qwen3-TTS-12Hz-0.6B-Base"
        ),
    )
    assert mismatch.status_code == 409

    missing = client.post(
        "/api/synthesize/stream",
        json=request_payload(voice_id="ghost-voice"),
    )
    assert missing.status_code == 404


def test_http_stream_endpoint_501_without_stream_support(tmp_path):
    from fastapi.testclient import TestClient

    from services.qwen_tts_service import (
        QwenRuntimeService,
    )

    class LegacyModel:
        pass

    service = QwenRuntimeService(
        model=LegacyModel(),
        model_id=MODEL_ID,
        attention="sdpa",
        voice_store=QwenVoiceAssetStore(tmp_path),
    )
    client = TestClient(create_app(service))

    response = client.post(
        "/api/synthesize/stream",
        json=request_payload(),
    )

    assert response.status_code == 501
