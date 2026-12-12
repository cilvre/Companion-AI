# macOS Setup (Apple Silicon)

**Chat-only today.** The Qwen-TTS speech sidecar lock is CUDA-pinned,
so voice replies are not available on macOS; everything else — the
Creator flow, persistent memory, the chat UI, image identity — works.
Validated on an M1 Pro (32 GB).

## 1. Prerequisites

- **Python 3.12+** — `brew install python@3.12` (or newer)
- **git** (`xcode-select --install` or Homebrew)
- [LM Studio](https://lmstudio.ai) for the chat model (runs on Apple
  Silicon GPU via Metal)

## 2. Clone and bootstrap (app only)

```bash
git clone <repo-url> && cd companion-ai
scripts/bootstrap.sh --skip-sidecar --skip-models
```

This creates the app venv (`.venv/`) and installs dependencies. The
skip flags leave out the speech sidecar and its ~12 GB of model
weights, which macOS can't run today.

## 3. Chat model (LM Studio)

1. Install [LM Studio](https://lmstudio.ai) and download a GGUF that
   fits your unified memory — on 16–32 GB Macs the qwen3.5-4b Q4_K_M
   class runs comfortably; larger MoE builds work too since macOS
   offloads to unified memory.
2. Disable the vision/mmproj adapter for Qwen3.5/3.6 GGUFs unless you
   specifically need vision.
3. Start the local server on port 1234.

## 4. Start the app

```bash
./run_web.sh start            # or: .venv/bin/python run_web.py
```

Open <http://127.0.0.1:8765>.

## 5. Verify

```bash
.venv/bin/python -m app.doctor
```

`doctor` prints pass/fail per check; the speech-provider check reports
**skipped** on macOS with a hint, which is expected — everything else
should be green.

## 6. First run

**System Setup** shows the readiness checks (chat endpoint → chat
model → companion exists; speech shows as skipped). Pick your LM
Studio model, then use the **Creator** to build your first companion
through the guided interview.

In the Creator's voice step you can **defer voice setup** — the
companion is created without a voice and text chat works fully. (If
you later move the profile to a Linux/Windows machine, the same
companion can provision voice there.)

## Troubleshooting

- **Chat endpoint unreachable** → confirm LM Studio's local server is
  running on port 1234 and the model is loaded.
- **Slow first token** → pick a smaller GGUF tier or raise GPU offload
  in LM Studio.
- Full measured details and gotchas:
  [docs/onboarding-new-user.md](../onboarding-new-user.md).
