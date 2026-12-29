# macOS Setup (Apple Silicon)

Full experience: chat + voice replies with the emotion channel,
running on Apple Silicon MPS. Validated on an M1 Pro (32 GB):
synthesis on `mps` with sdpa attention, float32.

## 1. Prerequisites

- **Python 3.12+** — `brew install python@3.12` (or newer)
- **git** (`xcode-select --install` or Homebrew)
- [LM Studio](https://lmstudio.ai) for the chat model (Metal GPU)

No NVIDIA anything — the speech sidecar runs on MPS.

## 2. Clone and bootstrap the app

```bash
git clone <repo-url> && cd companion-ai
scripts/bootstrap.sh --skip-sidecar --skip-models
```

The app venv (`.venv/`) is created by bootstrap. The sidecar step is
skipped because `bootstrap.sh` installs the CUDA sidecar lock, which
doesn't exist on macOS — the next step installs the macOS lock
instead.

## 3. Speech sidecar (voice)

```bash
python3.12 -m venv ~/companion-workspace/qwen-tts/venv
~/companion-workspace/qwen-tts/venv/bin/pip install \
    -r services/requirements-qwen-tts-macos.txt
scripts/setup-qwen-tts-models.sh
```

- The macOS lock (`services/requirements-qwen-tts-macos.txt`) is the
  same core stack as Linux without the CUDA pins — the plain PyPI
  torch wheel on Apple Silicon already ships MPS, and the default
  `faster-qwen3-tts` install includes the GGML/Metal runtime
  (macOS 14+; Intel Macs use the fallback engine).
- `setup-qwen-tts-models.sh` downloads the three speech models
  (~4.2 GB each): `Qwen3-TTS-12Hz-1.7B-CustomVoice` (runtime voice),
  `-Base` (voice cloning extraction), `-VoiceDesign` (Creator voice
  design). Skip VoiceDesign by running it with `--runtime-only`.
- **Recommended: the fast engine on the GGML backend.** It streams
  audio while generating (sub-second first audio on Apple Silicon
  Metal) instead of synthesizing whole replies on MPS. One small file
  pins it for every launch path (manual, supervisor, voice-design
  swap):

  ```bash
  echo '--runtime faster-qwen3-tts --backend ggml \
  --model-id Qwen/Qwen3-TTS-12Hz-1.7B-Base' \
    > ~/companion-workspace/qwen-tts/tts-extra-args
  ```

  The GGUFs download automatically on first launch (a few GB, cached
  under `~/.cache`). `/health` then reports
  `"engine": "faster-qwen3-tts", "backend": "ggml", "streaming":
  true`. Without the file, the sidecar runs the MPS fallback engine —
  fully functional, just slower. Known GGML gap: emotion/instruct
  styling is not applied on the clone path (upstream limitation).

## 4. Chat model (LM Studio)

1. Install [LM Studio](https://lmstudio.ai) and download a GGUF that
   fits your unified memory — on 16–32 GB Macs the qwen3.5-4b Q4_K_M
   class runs comfortably; larger MoE builds work too since macOS
   offloads to unified memory.
2. Disable the vision/mmproj adapter for Qwen3.5/3.6 GGUFs unless you
   specifically need vision.
3. Start the local server on port 1234.

## 5. Start the services

```bash
.venv/bin/python -m app.services up tts    # speech sidecar (port 9000)
./run_web.sh start                         # the app (port 8765)
```

The supervisor detects Apple Silicon and launches the sidecar with
`--device mps --dtype float32` (the `mac-mps` profile). Check:

```bash
curl -s http://127.0.0.1:9000/health
# expect: "ready":true ... "device":"mps" ... "custom_voice_runtime":true
```

## 6. Verify

```bash
.venv/bin/python -m app.doctor
```

`doctor` prints pass/fail per check, including the speech endpoint —
it should be green when the sidecar is up.

## 7. First run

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

- **Sidecar won't start** → check
  `~/.local/share/companion-ai/services/logs/tts.log`; confirm the
  sidecar venv has the macOS lock installed (step 3).
- **Slow synthesis** → MPS runs the TTS model in float32; keep other
  GPU-heavy apps off the unified memory, or close some LM Studio
  context.
- **Chat endpoint unreachable** → confirm LM Studio's local server is
  running on port 1234 and the model is loaded.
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
