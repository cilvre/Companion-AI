# Companion AI - New User Onboarding

Reference machine for the measured numbers below: Ubuntu 24.04, NVIDIA
RTX 2000 Ada (8 GB VRAM), 32 GB RAM. The flow itself is validated on
Linux, macOS, and Windows. On Windows `scripts\bootstrap.ps1` sets up the
Qwen-TTS sidecar (venv + models) exactly like `bootstrap.sh` does
elsewhere — the sidecar lock pulls the CUDA torch build from the PyTorch
cu130 index because the plain PyPI torch wheel on Windows is CPU-only —
and `.\run-tts.ps1 start` runs it (verified on an RTX 2000 Ada: cuda:0,
bfloat16). Status: current as of 2026-12-12.

Quick per-OS commands live in the README; this document is the full
walkthrough with the hardware tiers and the gotchas.

## 1. What you are building

Three moving parts:

1. **Chat model** - served by LM Studio as a local OpenAI-compatible
   server (port 1234).
2. **Speech runtime** - a standalone Qwen-TTS service (port 9000) that
   produces voice replies, including the emotion channel (per-turn
   instruct delivery).
3. **Companion AI web app** - this repo: companion profiles, memory,
   the Creator flow, and the chat UI (`run_web.py`).

## 2. Validated hardware tiers (measured on this laptop)

| Tier | Chat model | Config | VRAM w/ voice | System RAM |
|---|---|---|---|---|
| High | qwen3.6-35b-a3b Q4_K_M | offload 6, vision OFF | 7698/8188 MiB | 32 GB (MoE experts in RAM) |
| Low | qwen3.5-4b Q4_K_M | full offload, vision OFF | 7384/8188 MiB | modest (dense) |

The voice runtime is Qwen3-TTS 1.7B-CustomVoice (~4206 MiB) in both
tiers; 8 GB VRAM is the floor for the full experience (voice + emotion
channel). The low row trades some expressiveness (occasional meta-hedging
on emotional turns) for lower RAM and ~1.0 s latency.

## 3. Prerequisites

- Ubuntu 24.04 with an NVIDIA driver that LM Studio can use
- python3-venv, git
- LM Studio installed
- **FIXED:** `scripts/bootstrap.sh` now creates both venvs and fetches
  the speech weights; steps 4-5 collapse to that one command

## 4. Install the app

```bash
git clone <repo-url> && cd companion-ai
scripts/bootstrap.sh
```

On Windows, replace the bootstrap line with
`powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1`
(creates the app venv only; steps 5 and 7 do not apply there).

CPU-only torch wheels are deliberate: app-side speech recognition
(Whisper) and VAD run on CPU by design.

## 5. Speech sidecar workspace

**FIXED:** `scripts/bootstrap.sh` (or `scripts/setup-qwen-tts-models.sh`
for weights only) creates the workspace at
`~/companion-workspace/qwen-tts/` with its own CUDA venv
(`services/requirements-qwen-tts.txt`) and downloads the model weights:

- `Qwen3-TTS-12Hz-1.7B-CustomVoice` - runtime voice (required)
- `Qwen3-TTS-12Hz-1.7B-Base` - Creator x-vector extraction (required)
- `Qwen3-TTS-12Hz-1.7B-VoiceDesign` - Creator voice design (use
  `--runtime-only` to skip)

The launcher scripts `run-tts.sh`, `run-xvec-extract.sh`, and
`run-voice-design.sh` are git-tracked in `scripts/` and resolve the
workspace via `$QWEN_TTS_DIR` (default above).

**AMD GPUs (ROCm, Linux):** the sidecar also runs on AMD cards via
PyTorch's ROCm build - no application changes are needed. Build the
sidecar venv from your distro's system Python, install
`torch torchaudio --index-url https://download.pytorch.org/whl/rocm7.2`
first, then `services/requirements-qwen-tts-rocm.txt`. Validated on
an RX 9070 XT (gfx1201): synthesis is healthy but roughly 5x slower
than an equivalent NVIDIA card, which is fine for background speech
and noticeable for call-style back-and-forth.

**dtype is automatic on RDNA3/RDNA4.** Consumer RDNA cards (gfx11xx /
gfx12xx, e.g. RX 7900 XTX or RX 9070 XT) emulate bfloat16 in hardware,
so the sidecar's `auto` dtype picks float16 for them and bfloat16
elsewhere on CUDA. No flag needed; `--dtype fp16` remains available as
an explicit override.

On ROCm runtimes the sidecar also sets `MIOPEN_FIND_MODE=FAST`
automatically before loading the model. Consumer RDNA cards ship
without tuned MIOpen kernels, and the default exhaustive find mode
re-searches convolution kernels for every new input shape - measured
at roughly 25x slower synthesis on an RX 9070 XT. Exporting
`MIOPEN_FIND_MODE` yourself before launch overrides the default.

**Faster engine (token-level streaming) - recommended:** the sidecar
runs on [faster-qwen3-tts](https://github.com/andimarafioti/faster-qwen3-tts),
which captures each decode step as a CUDA graph (HIP graphs on AMD)
and streams audio *while generating*, so playback starts after the
first fraction of a second with no chunk-boundary seams. It lives in
the same sidecar venv as the fallback engine - select it with
`--runtime`:

```bash
./scripts/run-tts.sh --runtime faster-qwen3-tts
```

On Apple Silicon the same engine runs on the **GGML backend**
(`--backend ggml`, Metal via qwentts.cpp; the GGUFs resolve from the
public GGUF repo on first launch). Pin the engine — and any backend
flags — for every launch path by writing them as the first line of
`~/companion-workspace/qwen-tts/tts-extra-args` (or setting
`QWEN_TTS_EXTRA_ARGS`); see `docs/user-guide/macos.md`.

The health endpoint reports `"engine": "faster-qwen3-tts"` and
`"streaming": true` when the faster engine is resident. Voices are
shared: provisioning and the Creator flow are identical across
engines. The original `--runtime qwen-tts` engine stays available as
the maintained fallback (no stream endpoint, no per-reply length cap).

Token streaming is **on by default**: the provider sends each reply as
one request to the sidecar's stream endpoint and plays audio fragments
as they arrive - no word chunking, no chunk seams. If the resident
sidecar has no stream endpoint (an older engine), the provider falls
back to the word-chunk path automatically, so nothing breaks when the
flag is left on against any sidecar. `"token_streaming": false` in the
qwen speech provider config pins the old chunking contract explicitly
(only useful to work around a broken stream endpoint); `true` is the
same as the default.

## 6. Chat model in LM Studio

1. Install the tier GGUF.
2. **Critical:** disable the vision/mmproj adapter for Qwen3.5/3.6
   GGUFs. Left enabled, the projector's ~861 MiB GPU allocation crashes
   the load on 8 GB cards (clip_model_loader abort).
3. Offload per tier (high: 6; low: full). 8k context is sufficient.
4. Start the local server (port 1234).

## 7. Speech service

```bash
PYTHONPATH=$HOME/companion-workspace/companion-ai \
  ~/companion-workspace/qwen-tts/run-tts.sh
curl -s http://127.0.0.1:9000/health
# expect: ready:true ... custom_voice_runtime:true
```

## 8. App configuration

Settings live in the app settings JSON (not environment variables):
chat model, speech provider (default http://127.0.0.1:9000), microphone
mode, startup companion. First run:

```bash
.venv/bin/python run_web.py
```

The web UI binds http://127.0.0.1:8765 by default (printed at startup).
Open the web UI and select the LM Studio chat model and the qwen speech
provider.

A companion profile is `companions/<id>/` containing `companion.toml`
(id, prompt file, voice provider + voice id, avatar) and `prompt.md`.

## 9. Create your first companion (Creator flow)

The web app Creator flow walks: persona questions, prompt sections,
then voice. For voice: record or upload a **6-12 s expressive clip**
(this window is what gives the emotion instruct headroom), audition,
canonicalize, provision.

x-vector extraction is automated: the Creator flow's delivery
provisioner (`run_web.py` wires `QwenCreatorVoiceDeliveryProvisioner`)
runs the extraction choreography itself - stop the runtime service,
load the 1.7B Base speaker encoder, write `xvec.npy`, restart - with
stage progress shown in the UI. The manual CLI
(`scripts/run-xvec-extract.sh`) remains for debugging.

## 10. First conversation

Select the companion in the web UI. Text chat works immediately. Voice
replies require the provisioned voice with its x-vector (step 9). The
emotion tag on each chat turn automatically drives voice delivery.

## GAP summary

| # | Gap | Status |
|---|---|---|
| 1 | No installer/bootstrap | **FIXED** - `scripts/bootstrap.sh` (app venv + sidecar venv + weights; LM Studio stays manual by design) |
| 2 | qwen-tts workspace + launchers not git-tracked | **FIXED** - launchers + `services/requirements-qwen-tts.txt` in repo; `scripts/setup-qwen-tts-models.sh` fetches weights |
| 3 | xvec extraction is a manual CLI | **FIXED** - Creator flow provisioner runs `scripts/run-xvec-extract-flow.sh` automatically with stage progress |
| 4 | mmproj-disable gotcha is folklore | **FIXED** - System Setup now flags an active vision projector on the selected model (GAP 4 note); llama.cpp tier profiles launch with `--no-mmproj-auto` |
| 5 | (not a gap) Creator flow generates the prompt from guided questions and shows an editable preview before voice selection | none - by design |

