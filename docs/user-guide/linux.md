# Linux Setup (Ubuntu 24.04 reference)

Full experience: chat + voice replies with the emotion channel.
Reference machine for the measured numbers: RTX 2000 Ada (8 GB VRAM),
32 GB RAM.

## 1. Prerequisites

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip git curl
```

An NVIDIA driver that your chat server can use (LM Studio bundles its
own runtime; `nvidia-smi` should print your GPU).

## 2. Clone and bootstrap

```bash
git clone <repo-url> && cd companion-ai
scripts/bootstrap.sh
```

One run creates everything the repo owns:

- the **app venv** (`.venv/`, CPU-only torch — Whisper/VAD run on CPU
  by design)
- the **speech sidecar venv** (`~/companion-workspace/qwen-tts/venv`,
  CUDA torch — a separate venv on purpose)
- the three **speech model weights** (~4.2 GB each):
  `Qwen3-TTS-12Hz-1.7B-CustomVoice` (runtime voice), `-Base` (voice
  cloning extraction), `-VoiceDesign` (Creator voice design)

Useful flags: `--runtime-only` (skip VoiceDesign), `--skip-models`
(venvs now, weights later), `--force-venv` (rebuild from scratch).
The script is idempotent — safe to re-run.

## 3. Chat model (LM Studio)

1. Install [LM Studio](https://lmstudio.ai) and download a tier GGUF:

   | Tier | Model | Config | VRAM w/ voice |
   |---|---|---|---|
   | High | qwen3.6-35b-a3b Q4_K_M | offload 6 layers | ~7.7/8.2 GiB (32 GB RAM) |
   | Low | qwen3.5-4b Q4_K_M | full offload | ~7.4/8.2 GiB (modest RAM) |

2. **Critical on 8 GB cards:** disable the vision/mmproj adapter for
   Qwen3.5/3.6 GGUFs. Left enabled, the projector's ~861 MiB GPU
   allocation crashes the load (`clip_model_loader` abort).
3. Start the local server on port 1234.

## 4. Start the services

```bash
scripts/tts.sh start          # speech sidecar (port 9000)
curl -s http://127.0.0.1:9000/health   # expect ready:true
./run_web.sh start            # the app (port 8765)
```

`run-tts.sh` runs the sidecar in the foreground if you prefer watching
its log. `python -m app.services up|down|status` is the cross-platform
supervisor for both.

## 5. Verify

```bash
.venv/bin/python -m app.doctor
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
prompt, and for voice you record or upload a **6–12 s expressive
clip** (that window is what gives the emotion channel headroom),
audition it, and provision. x-vector extraction runs automatically as
part of provisioning — the app stops the runtime service, extracts
with the Base model, and restarts it, showing stage progress.

Text chat works immediately; voice replies use the provisioned voice,
and the emotion tag on each turn steers delivery.

## Troubleshooting

- **Model load crashes on 8 GB cards** → vision/mmproj adapter still
  enabled (step 3.2).
- **`speech_provider` check stuck** → `scripts/tts.sh status`, then
  `tail ~/.local/share/companion-ai/services/logs/tts.log`.
- **Voice reply rejected after provisioning** → re-run provisioning;
  for debugging, `scripts/run-xvec-extract.sh --voice-id <id>` is the
  manual path.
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
