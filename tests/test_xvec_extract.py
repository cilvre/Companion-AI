import os
import pytest
"""Unit tests for Creator-time x-vector extraction.

No torch, qwen_tts, or CUDA required: the model is stubbed and heavy paths
are monkeypatched, matching the service test conventions.
"""

import array
import os
import wave

import numpy as np
import pytest

from services import xvec_extract
from services.qwen_tts_service import QwenVoiceAssetStore


def _write_wav(path, seconds=1.0, sample_rate=24000, channels=1):
    frames = int(seconds * sample_rate)
    payload = array.array("h", [0] * (frames * channels))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(payload.tobytes())
    return path


class TestResolveReferenceAudio:
    def test_finds_reference_in_voice_directory(self, tmp_path):
        store = QwenVoiceAssetStore(root=tmp_path)
        voice_dir = store.voice_directory("op-" + "a" * 40)
        voice_dir.mkdir(parents=True)
        reference = voice_dir / "reference.wav"
        _write_wav(reference)

        found = xvec_extract.resolve_reference_audio(
            tmp_path, "op-" + "a" * 40
        )
        assert found == reference

    def test_missing_reference_raises(self, tmp_path):
        with pytest.raises(xvec_extract.XvecExtractionError):
            xvec_extract.resolve_reference_audio(tmp_path, "op-" + "b" * 40)


class TestWriteEmbeddingAtomic:
    def test_writes_loadable_float32_embedding(self, tmp_path):
        embedding = np.arange(8, dtype="float32")
        destination = tmp_path / "xvec.npy"

        written = xvec_extract.write_embedding_atomic(
            embedding, destination
        )

        assert written == destination
        loaded = np.load(str(destination))
        assert loaded.dtype == np.float32
        assert loaded.tolist() == embedding.tolist()

    def test_replaces_existing_file_without_temp_leftovers(self, tmp_path):
        destination = tmp_path / "xvec.npy"
        xvec_extract.write_embedding_atomic(
            np.zeros(4, dtype="float32"), destination
        )
        xvec_extract.write_embedding_atomic(
            np.ones(4, dtype="float32"), destination
        )

        assert np.load(str(destination)).sum() == 4.0
        # Only our own temp files are in scope: repo conftest fixtures may
        # place unrelated files in tmp_path.
        leftovers = [
            f.name for f in tmp_path.iterdir() if f.name.startswith(".xvec-")
        ]
        assert leftovers == []

    @pytest.mark.skipif(os.name == "nt", reason="POSIX chmod semantics are not enforced on NTFS")
    def test_restrictive_permissions(self, tmp_path):
        destination = tmp_path / "xvec.npy"
        xvec_extract.write_embedding_atomic(
            np.zeros(4, dtype="float32"), destination
        )
        assert os.stat(destination).st_mode & 0o777 == 0o600


class TestLoadMonoAudio:
    def test_mono_file_roundtrips(self, tmp_path):
        path = _write_wav(tmp_path / "one.wav", seconds=0.5)
        wav, sample_rate = xvec_extract.load_mono_audio(path)
        assert sample_rate == 24000
        assert wav.dtype == np.float32
        assert len(wav) == 12000

    def test_stereo_folds_to_mono(self, tmp_path):
        path = _write_wav(tmp_path / "two.wav", seconds=0.5, channels=2)
        wav, sample_rate = xvec_extract.load_mono_audio(path)
        assert wav.ndim == 1
        assert len(wav) == 12000


class _StubEncoder:
    def __init__(self):
        self.speaker_encoder_sample_rate = 16000
        self.calls = []

    def extract_speaker_embedding(self, audio, sr):
        self.calls.append((len(audio), sr))
        import torch

        return torch.ones(6, dtype=torch.float32)


class _StubModel:
    def __init__(self):
        self.model = _StubEncoder()


class TestExtractEmbedding:
    def test_resamples_to_encoder_rate_and_returns_float32(self):
        pytest.importorskip("librosa")
        model = _StubModel()
        wav = np.zeros(24000, dtype="float32")  # 1 s at 24 kHz

        embedding = xvec_extract.extract_embedding(model, wav, 24000)

        assert embedding.dtype == np.float32
        assert embedding.shape == (6,)
        count, rate = model.model.calls[0]
        assert rate == 16000
        assert abs(count - 16000) <= 1  # resampled 1 s window

    def test_matching_rate_skips_resample(self):
        pytest.importorskip("librosa")
        model = _StubModel()
        wav = np.zeros(16000, dtype="float32")

        xvec_extract.extract_embedding(model, wav, 16000)

        assert model.model.calls[0] == (16000, 16000)


class TestRunExtractionGuards:
    def test_existing_destination_requires_force(self, tmp_path):
        source = _write_wav(tmp_path / "ref.wav")
        destination = tmp_path / "xvec.npy"
        destination.write_bytes(b"existing")

        with pytest.raises(xvec_extract.XvecExtractionError):
            xvec_extract.run_extraction(
                model_path="unused", source=source, destination=destination
            )
        assert destination.read_bytes() == b"existing"

    def test_force_overwrites_with_stubbed_model(self, tmp_path, monkeypatch):
        source = _write_wav(tmp_path / "ref.wav")
        destination = tmp_path / "xvec.npy"
        destination.write_bytes(b"existing")

        monkeypatch.setattr(
            xvec_extract, "load_base_model", lambda *a, **k: _StubModel()
        )
        monkeypatch.setattr(
            xvec_extract,
            "extract_embedding",
            lambda model, wav, sr: np.full(4, 2.0, dtype="float32"),
        )

        written, shape, duration = xvec_extract.run_extraction(
            model_path="unused",
            source=source,
            destination=destination,
            force=True,
        )

        assert written == destination
        assert shape == (4,)
        assert np.load(str(destination)).sum() == 8.0


class TestParserContract:
    def test_voice_id_and_audio_are_exclusive(self):
        with pytest.raises(SystemExit):
            xvec_extract._parser().parse_args(
                ["--voice-id", "op-x", "--audio", "a.wav"]
            )

    def test_target_is_required(self):
        with pytest.raises(SystemExit):
            xvec_extract._parser().parse_args(["--model-path", "m"])

    def test_voice_id_mode_parses(self):
        args = xvec_extract._parser().parse_args(
            ["--voice-id", "op-x", "--model-path", "m"]
        )
        assert args.voice_id == "op-x"
        assert args.out is None
