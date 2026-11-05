"""
Creator-time speaker-embedding extraction for Qwen runtime voice assets.

The CustomVoice runtime path synthesizes from a stored x-vector
(``xvec.npy`` inside the provisioned voice directory). Provisioning itself
never extracts one: the extractor needs the 1.7B Base speaker encoder, which
CustomVoice does not ship and which cannot co-reside with the CustomVoice
runtime service on an 8 GB card. Extraction therefore runs as a separate,
short-lived Creator-time process, exactly like the launcher scripts around
this repo.

Usage (Creator flow, against a provisioned voice asset):

    python -m services.xvec_extract \
        --voice-root ~/.local/share/companion-ai/speech/qwen/voices \
        --voice-id op-... \
        --model-path ~/companion-workspace/qwen-tts/models/Qwen3-TTS-12Hz-1.7B-Base

Or against a standalone clip:

    python -m services.xvec_extract --audio clip.wav --out xvec.npy \
        --model-path .../Qwen3-TTS-12Hz-1.7B-Base

Heavy imports (torch, librosa, qwen_tts) stay inside the extraction function
so importing this module for unit tests needs neither qwen_tts nor a
GPU-enabled PyTorch installation, matching services/qwen_tts_service.py.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from services.qwen_tts_service import (
    QwenVoiceAssetStore,
    default_voice_root,
    resolve_model_device,
    resolve_model_dtype,
)

SPEAKER_EMBEDDING_FILENAME = "xvec.npy"

# The audition finding: instruct needs a short expressive reference window
# to have headroom. Outside this band the extraction still works, but the
# operator should know the reference is off-spec.
RECOMMENDED_MIN_SECONDS = 6.0
RECOMMENDED_MAX_SECONDS = 12.0


class XvecExtractionError(RuntimeError):
    """Speaker embedding extraction could not be completed."""


def resolve_reference_audio(voice_root, voice_id):
    """Return the reference.wav path for one provisioned voice asset."""

    store = QwenVoiceAssetStore(root=voice_root)
    reference = store.voice_directory(voice_id) / "reference.wav"
    if not reference.is_file():
        raise XvecExtractionError(
            f"reference audio not found for voice {voice_id!r}: {reference}"
        )
    return reference


def write_embedding_atomic(embedding, destination):
    """
    Persist one float32 embedding atomically.

    Writes to a temp file in the destination directory and renames it into
    place, so a crashed extraction never leaves a half-written xvec.npy that
    the runtime service would load.
    """

    destination = Path(destination).expanduser()
    destination.parent.mkdir(parents=True, exist_ok=True)

    handle = tempfile.NamedTemporaryFile(
        dir=str(destination.parent),
        prefix=".xvec-",
        suffix=".npy",
        delete=False,
    )
    try:
        import numpy as np

        np.save(handle, embedding, allow_pickle=False)
        handle.flush()
        os.fsync(handle.fileno())
        handle.close()
        os.chmod(handle.name, 0o600)
        os.replace(handle.name, destination)
    except BaseException:
        handle.close()
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        raise
    return destination


def load_mono_audio(path):
    """Load one audio file as float32 mono samples with its sample rate."""

    import numpy as np
    import soundfile as sf

    wav, sample_rate = sf.read(str(path), always_2d=False)
    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    return np.asarray(wav, dtype="float32"), int(sample_rate)


def extract_embedding(model, wav, sample_rate):
    """
    Extract one speaker embedding with the Base model's encoder.

    Mirrors the proven extract_xvec.py recipe: mono-fold, resample to the
    encoder's native rate, extract, and return a float32 numpy array.
    """

    import librosa

    encoder_rate = int(model.model.speaker_encoder_sample_rate)
    if sample_rate != encoder_rate:
        wav = librosa.resample(
            wav, orig_sr=sample_rate, target_sr=encoder_rate
        )
    embedding = model.model.extract_speaker_embedding(
        audio=wav, sr=encoder_rate
    )
    return embedding.float().detach().cpu().numpy().astype("float32")


def load_base_model(model_path, device="auto", dtype="auto", attention=None):
    """Load the 1.7B Base model that carries the speaker encoder."""

    import torch
    from qwen_tts import Qwen3TTSModel

    resolved_device = resolve_model_device(
        device, cuda_available=torch.cuda.is_available()
    )
    resolved_dtype = resolve_model_dtype(dtype, device=resolved_device)
    torch_dtypes = {
        "bfloat16": torch.bfloat16,
        "float16": torch.float16,
        "float32": torch.float32,
    }
    kwargs = {
        "device_map": resolved_device,
        "dtype": torch_dtypes[resolved_dtype],
    }
    if attention is not None:
        kwargs["attn_implementation"] = attention
    return Qwen3TTSModel.from_pretrained(
        str(Path(model_path).expanduser()), **kwargs
    )


def run_extraction(
    *,
    model_path,
    source,
    destination,
    device="auto",
    dtype="auto",
    attention=None,
    force=False,
):
    """Extract one embedding end to end and write it atomically."""

    source = Path(source).expanduser()
    destination = Path(destination).expanduser()

    if destination.exists() and not force:
        raise XvecExtractionError(
            f"{destination} already exists; pass --force to overwrite"
        )

    wav, sample_rate = load_mono_audio(source)
    duration = len(wav) / float(sample_rate) if sample_rate else 0.0
    if not (RECOMMENDED_MIN_SECONDS <= duration <= RECOMMENDED_MAX_SECONDS):
        print(
            f"warning: reference is {duration:.1f}s; the recommended window "
            f"is {RECOMMENDED_MIN_SECONDS:.0f}-"
            f"{RECOMMENDED_MAX_SECONDS:.0f}s (instruct headroom)",
            file=sys.stderr,
        )

    model = load_base_model(
        model_path, device=device, dtype=dtype, attention=attention
    )
    embedding = extract_embedding(model, wav, sample_rate)
    if embedding.ndim != 1 or embedding.size == 0:
        raise XvecExtractionError(
            f"encoder returned unexpected embedding shape {embedding.shape}"
        )

    written = write_embedding_atomic(embedding, destination)
    return written, tuple(embedding.shape), duration


def _parser():
    parser = argparse.ArgumentParser(
        description=(
            "Extract a Qwen speaker embedding (xvec.npy) for a provisioned "
            "runtime voice asset or a standalone reference clip."
        )
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument(
        "--voice-id",
        help=(
            "Provisioned voice id; reads reference.wav from --voice-root "
            "and writes xvec.npy beside it."
        ),
    )
    target.add_argument(
        "--audio",
        help="Standalone reference clip; requires --out.",
    )
    parser.add_argument(
        "--voice-root",
        default=str(default_voice_root()),
        help="Root of provisioned Qwen voice asset directories.",
    )
    parser.add_argument(
        "--out",
        help="Destination .npy path (only with --audio).",
    )
    parser.add_argument(
        "--model-path",
        required=True,
        help="Local Qwen3-TTS 1.7B Base model directory.",
    )
    parser.add_argument("--device", default="auto")
    parser.add_argument("--dtype", default="auto")
    parser.add_argument("--attention", default=None)
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing xvec.npy.",
    )
    return parser


def main(argv=None):
    args = _parser().parse_args(argv)

    if args.audio is not None:
        if not args.out:
            _parser().error("--out is required with --audio")
        source = Path(args.audio)
        destination = Path(args.out)
    else:
        if args.out:
            _parser().error("--out cannot be combined with --voice-id")
        source = resolve_reference_audio(args.voice_root, args.voice_id)
        destination = (
            QwenVoiceAssetStore(root=args.voice_root)
            .voice_directory(args.voice_id)
            / SPEAKER_EMBEDDING_FILENAME
        )

    written, shape, duration = run_extraction(
        model_path=args.model_path,
        source=source,
        destination=destination,
        device=args.device,
        dtype=args.dtype,
        attention=args.attention,
        force=args.force,
    )
    print(f"wrote {written} embedding{shape} from {duration:.1f}s reference")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
