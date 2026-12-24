"""ROCm MIOpen fast find mode defaults.

Consumer RDNA GPUs ship without tuned MIOpen kernels, so MIOpen's
default exhaustive find mode runs a full solver search for every new
convolution shape. Measured on an RX 9070 XT (gfx1201) this dominated
TTS synthesis by roughly 25x. The sidecar therefore defaults
MIOPEN_FIND_MODE=FAST on HIP runtimes before the model loads, while
preserving any explicit operator override.
"""

import sys
import types

from services.qwen_tts_service import (
    apply_roc_miopen_defaults,
    load_qwen_runtime_model,
)


def test_hip_runtime_defaults_to_fast_find_mode():
    environ = {}

    effective = apply_roc_miopen_defaults(
        environ,
        hip_available=True,
    )

    assert environ == {"MIOPEN_FIND_MODE": "FAST"}
    assert effective == "FAST"


def test_explicit_operator_value_is_preserved():
    environ = {"MIOPEN_FIND_MODE": "HEURISTICS"}

    effective = apply_roc_miopen_defaults(
        environ,
        hip_available=True,
    )

    assert environ == {"MIOPEN_FIND_MODE": "HEURISTICS"}
    assert effective == "HEURISTICS"


def test_non_roc_runtime_is_untouched():
    environ = {}

    effective = apply_roc_miopen_defaults(
        environ,
        hip_available=False,
    )

    assert environ == {}
    assert effective is None


def test_hip_available_must_be_boolean():
    import pytest

    with pytest.raises(TypeError):
        apply_roc_miopen_defaults(
            {},
            hip_available="yes",
        )


def install_fake_torch(monkeypatch, *, hip=None):
    module = types.ModuleType("torch")

    version = types.SimpleNamespace(hip=hip)
    module.version = version

    cuda = types.SimpleNamespace(
        is_available=lambda: False,
    )
    module.cuda = cuda

    module.bfloat16 = "bfloat16"
    module.float16 = "float16"
    module.float32 = "float32"

    monkeypatch.setitem(sys.modules, "torch", module)
    return module


def install_fake_qwen_tts(monkeypatch):
    module = types.ModuleType("qwen_tts")

    loaded = {}

    class Qwen3TTSModel:
        @classmethod
        def from_pretrained(cls, model_path, **kwargs):
            loaded["model_path"] = model_path
            loaded["kwargs"] = kwargs
            return cls()

    module.Qwen3TTSModel = Qwen3TTSModel

    monkeypatch.setitem(sys.modules, "qwen_tts", module)
    return loaded


def test_model_load_sets_fast_find_mode_on_hip_runtime(
    monkeypatch,
    tmp_path,
):
    install_fake_torch(monkeypatch, hip="6.4")
    loaded = install_fake_qwen_tts(monkeypatch)

    monkeypatch.delenv("MIOPEN_FIND_MODE", raising=False)

    load_qwen_runtime_model(
        tmp_path,
        device="cpu",
        dtype="float32",
    )

    import os

    assert os.environ["MIOPEN_FIND_MODE"] == "FAST"
    assert loaded["kwargs"]["dtype"] == "float32"


def test_model_load_keeps_operator_find_mode_override(
    monkeypatch,
    tmp_path,
):
    install_fake_torch(monkeypatch, hip="6.4")
    install_fake_qwen_tts(monkeypatch)

    monkeypatch.setenv("MIOPEN_FIND_MODE", "HEURISTICS")

    load_qwen_runtime_model(
        tmp_path,
        device="cpu",
        dtype="float32",
    )

    import os

    assert os.environ["MIOPEN_FIND_MODE"] == "HEURISTICS"


def test_model_load_leaves_cuda_runtime_untouched(
    monkeypatch,
    tmp_path,
):
    install_fake_torch(monkeypatch, hip=None)
    install_fake_qwen_tts(monkeypatch)

    monkeypatch.delenv("MIOPEN_FIND_MODE", raising=False)

    load_qwen_runtime_model(
        tmp_path,
        device="cpu",
        dtype="float32",
    )

    import os

    assert "MIOPEN_FIND_MODE" not in os.environ
