# Companion AI

A local, private companion: a persona you create through a guided flow,
with persistent memory, an optional voice, and image identity — all
served on your own machine. Nothing leaves your hardware.

Three moving parts:

1. **Chat model** — a local OpenAI-compatible server you run yourself
   (LM Studio, llama.cpp, or vLLM). The app only talks to it; it never
   starts or stops it.
2. **Speech runtime** (optional — Linux, Windows, and Apple Silicon
   macOS) — a Qwen-TTS service that adds voice replies with an emotion
   channel. The fast engine (token-level streaming, sub-second first
   audio) runs on CUDA/ROCm graphs, or on the GGML/Metal backend on
   Apple Silicon.
3. **This repo** — the companion profiles, memory, the Creator flow, and
   the chat UI.

## Requirements

- **Python 3.12+** (3.14 is the known-good runtime)
- **git**
- A GPU for the chat model. 8 GB VRAM is the floor for the full
  voice + emotion experience; smaller cards run chat-only. CPU-only
  chat works but slowly.
- **LM Studio** (or another OpenAI-compatible server) for the chat model

Step-by-step setup guides for each platform live in
[docs/user-guide/](docs/user-guide/) ([Linux](docs/user-guide/linux.md)
· [Windows](docs/user-guide/windows.md) ·
[macOS](docs/user-guide/macos.md)). Full detail, hardware tiers, and
the model-choice gotchas live in
[docs/onboarding-new-user.md](docs/onboarding-new-user.md).

## Quickstart

### Linux / macOS

```bash
git clone https://github.com/cilvre/Companion-AI.git && cd companion-ai
scripts/bootstrap.sh          # app venv + speech sidecar + voice weights
./run_web.sh start            # or: ./run_web.sh status
```

Then open <http://127.0.0.1:8765>.

### Windows (PowerShell)

```powershell
git clone https://github.com/cilvre/Companion-AI.git
cd companion-ai
powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1
.\run_web.ps1 start
```

Then open <http://127.0.0.1:8765>.

> Voice replies work on Windows too: `bootstrap.ps1` creates the Qwen-TTS
> sidecar venv (CUDA torch from the PyTorch cu130 index — the plain PyPI
> torch wheel on Windows is CPU-only) and downloads the speech models,
> then `.\run-tts.ps1 start` runs the sidecar like `scripts/tts.sh` does
> on Linux/macOS. Skip it with `-SkipSidecar -SkipModels` for a chat-only
> install.

### Before the app is usable

The app needs a chat model reachable on an OpenAI-compatible endpoint.
Install LM Studio, load a tier GGUF, and start its local server (port
1234). **On 8 GB cards, keep the vision/mmproj adapter disabled** for
Qwen3.5/3.6 GGUFs — left on, its ~861 MiB allocation crashes the model
load. The in-app **System Setup** page detects your hardware, points at
the endpoint, and flags a live vision projector.

## Verify

```bash
# Linux / macOS
.venv/bin/python -m app.doctor
```

```powershell
# Windows
.venv\Scripts\python.exe -m app.doctor
```

`doctor` checks the Python version, dependencies, GPU, and provider
endpoints and prints a pass/fail line for each. A green doctor is the
bar for "installed correctly."

## First run

Open <http://127.0.0.1:8765>, pick your chat model and (Linux/Windows)
speech provider in **System Setup**, then use the **Creator** to build
your first companion through a guided interview. Text chat works
immediately; voice replies need a provisioned voice (CUDA on
Linux/Windows, MPS on Apple Silicon).

## Docker

Not used, on purpose. The app's GPU-first services (chat, speech,
image generation) are user-owned external processes the app only
observes, and the two desktop-first target platforms make a container
layer a net negative: it would add a device-ownership suspect to every
GPU failure without replacing the bootstrap/doctor install path.

## Development

```bash
.venv/bin/python -m pytest tests/ -q
```

Docs in this repo: [setup guides](docs/user-guide/),
[onboarding & hardware tiers](docs/onboarding-new-user.md), the
[migration runbook](docs/migration-runbook.md) for moving a live
install to a new machine, and
[chat model recommendations](docs/chat-model-recommendations.md)
with our bake-off results for picking a chat model.

## License

Companion AI is licensed under the **GNU GPL v3** — see [LICENSE](LICENSE).
You are free to run, study, modify, and share this software (including
commercially), provided derivatives release their source under the same
license. The "nothing leaves your hardware" promise applies to the
software itself: it phones home to no one.
