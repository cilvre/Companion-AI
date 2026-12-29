# Windows Setup (Windows 10/11, NVIDIA GPU)

Full experience: chat + voice replies with the emotion channel.
Validated on an RTX 2000 Ada (8 GB VRAM).

## 1. Prerequisites

- **Python 3.12+** from [python.org](https://python.org) — check
  "Add python.exe to PATH" in the installer
- **git** (Git for Windows)
- An NVIDIA driver (`nvidia-smi` in PowerShell should print your GPU)

Run everything below in **PowerShell** from the repo folder. If script
execution is blocked on your machine, prefix script calls with
`powershell -ExecutionPolicy Bypass -File`.

## 2. Clone and bootstrap

```powershell
git clone <repo-url>
cd companion-ai
powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1
```

One run creates everything the repo owns:

- the **app venv** (`.venv\`, CPU-only torch by design)
- the **speech sidecar venv** (`%USERPROFILE%\companion-workspace\qwen-tts\venv`)
  — the sidecar lock pulls the **CUDA torch build from the PyTorch
  cu130 index**, because the plain PyPI torch wheel on Windows is
  CPU-only
- the three **speech model weights** (~4.2 GB each) via the pinned
  `hf.exe` in the sidecar venv

Useful flags: `-RuntimeOnly` (skip VoiceDesign), `-SkipSidecar
-SkipModels` (chat-only install), `-SkipApp` (voice-only rerun),
`-ForceVenv` (rebuild from scratch). Idempotent — safe to re-run.

## 3. Chat model (LM Studio)

1. Install [LM Studio](https://lmstudio.ai) and download a tier GGUF:

   | Tier | Model | Config | VRAM w/ voice |
   |---|---|---|---|
   | High | qwen3.6-35b-a3b Q4_K_M | offload 6 layers | ~7.7/8.2 GiB (32 GB RAM) |
   | Low | qwen3.5-4b Q4_K_M | full offload | ~7.4/8.2 GiB (modest RAM) |

2. **Critical on 8 GB cards:** disable the vision/mmproj adapter for
   Qwen3.5/3.6 GGUFs — its ~861 MiB allocation crashes the load.
3. Start the local server on port 1234.

## 4. Start the services

```powershell
.\run-tts.ps1 start           # speech sidecar (port 9000)
.\run_web.ps1 start           # the app (port 8765)
```

`run-tts.ps1` wraps the cross-platform supervisor
(`python -m app.services up|down|status tts`), same contract as
`scripts/tts.sh` on Linux. Health check:

```powershell
curl.exe http://127.0.0.1:9000/health   # expect ready:true
```

## 5. Verify

```powershell
.venv\Scripts\python.exe -m app.doctor
```

`doctor` prints pass/fail for Python version, dependencies, GPU, and
each provider endpoint. A green doctor is the bar for "installed
correctly."

## 6. First run

Open <http://127.0.0.1:8765>. **System Setup** shows the four
readiness checks (chat endpoint → chat model → speech provider →
companion exists). Pick your LM Studio model and the Qwen speech
provider (default `http://127.0.0.1:9000`).

Then use the **Creator**: a guided interview builds the persona and
prompt; for voice, record or upload a **6–12 s expressive clip**
(that window gives the emotion channel headroom), audition, and
provision. x-vector extraction runs automatically as part of
provisioning with stage progress in the UI.

Text chat works immediately; voice replies use the provisioned voice,
and the emotion tag on each turn steers delivery.

## Troubleshooting

- **Model load crashes on 8 GB cards** → vision/mmproj adapter still
  enabled (step 3.2).
- **Speech sidecar won't start** → check
  `%USERPROFILE%\.local\share\companion-ai\services\logs\tts.log`, and
  confirm CUDA torch installed (the bootstrap prints the index it
  used).
- **ExecutionPolicy error** → use the
  `powershell -ExecutionPolicy Bypass -File ...` form.
- **Browser still warns "Not Secure" after generating or regenerating
  the HTTPS certificate** → the web service reads the HTTPS setting and
  loads the certificate only at startup, so restart it after any
  certificate change or HTTPS toggle
  (`python -m app.services down web && ... up web`). Then confirm the
  served cert covers the address you type (the SAN hosts shown in
  System Setup must include the IP or hostname you browse to), and
  import the CA in the browser's own store: Firefox keeps a separate
  one (Settings → Privacy & Security → View Certificates →
  Authorities → Import, tick "trust this CA to identify websites");
  re-download the CA after a regeneration that rotated it.
- Full measured details and gotchas:
  [docs/onboarding-new-user.md](../onboarding-new-user.md).
