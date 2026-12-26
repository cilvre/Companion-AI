# Migration Runbook — moving companion-ai to a new machine

This is the checklist for relocating a live companion-ai install (for
example, a laptop -> a rebuilt desktop box, or onto a MacBook).
It is the acceptance test for the portability work: a clean move should
need **zero code edits**, only file copies and settings edits.

Run the doctor on the OLD host first to capture what is currently wired
up, and again on the NEW host as the final gate.

```
.venv/bin/python -m app.doctor
```

## 1. On the old host — stop services and note config

1. Stop the web app: `./run_web.sh stop`
2. Stop the TTS service (Ctrl-C its terminal, or `pkill -f qwen_tts_service`).
3. Note the endpoints in `~/.local/share/companion-ai/settings.json`
   (`image_endpoint`, chat model `endpoint_url`, speech provider).
   You will re-point these on the new host.

## 2. Copy the code

```
git clone <repo-url> ~/companion-workspace/companion-ai
# or rsync the existing checkout if you have uncommitted local data
```

Then bootstrap both Python environments and fetch the speech models:

```
cd ~/companion-workspace/companion-ai
scripts/bootstrap.sh              # app venv + sidecar venv + models
# variants: --runtime-only, --skip-models, --force-venv
```

## 3. Copy the data (the part git does NOT track)

The entire runtime data home must move. Default location:
`~/.local/share/companion-ai/` (override: `COMPANION_DATA_HOME`).

```
# from the old host -> new host
rsync -a ~/.local/share/companion-ai/ newhost:~/.local/share/companion-ai/
```

That directory holds everything user-generated:
- `settings.json` — application settings (endpoints, model selection)
- `companions/<id>/` — per-companion data homes (memory DBs, transcripts)
- `creator-drafts/` — in-progress creator sessions
- `speech/qwen/voices/` — cloned/designed voice profiles
- speech artifacts (generated greeting/response audio)
- `trash/` — deleted companions still inside the 30-day window

**Companion definitions:** the canonical definitions home is
`~/.local/share/companion-ai/definitions/<id>/` (i.e. inside the data
home above, so the rsync already carries them). No companion definitions
are git-tracked as of 2026-12-09 (the last definition left git that
day; definitions live in the data home like everyone else's). Resolution order for code
that looks up definitions: `COMPANION_DEFINITIONS_DIR` env override →
`<data_home>/definitions` (if it exists) → legacy `<repo>/companions`.
Older site checkouts may still hold definitions under the repo
`companions/` directory — the legacy fallback keeps them working, but
moving them into the data home is the supported layout:

```
mkdir -p ~/.local/share/companion-ai/definitions
mv companions/<id> ~/.local/share/companion-ai/definitions/
```

**Preferred transfer for a single companion:** the bundle CLI works
across machines and verifies every file by sha256 before writing:

```
.venv/bin/python export_companion.py <id> --scope full --out /tmp \
    --passphrase-file /path/to/passphrase.txt
# copy the .cabundle to the new host (scp, rsync, USB - anything)
# full-scope bundles are encrypted; the import prompts for the
# passphrase (or set COMPANION_BUNDLE_PASSPHRASE / --passphrase-file)
.venv/bin/python import_companion.py /tmp/<id>-full-<stamp>.cabundle
```

The chooser UI offers the same export/import (Manage -> Export /
Import, with a passphrase field) and produces the identical bundle
format, so CLI and UI bundles are interchangeable.

## 4. Copy the model + voice assets

These are large and live outside the repo:

- **Chat model:** re-download in LM Studio on the new host (simplest),
  or copy LM Studio's model dir (`~/.cache/lm-studio/models`).
- **Qwen TTS models:** the CustomVoice / VoiceDesign / Base model dirs.
  Copy `~/companion-workspace/qwen-tts/models/` or let them re-download
  from the HF cache (`~/.cache/huggingface/hub`).
- **TTS venv:** recreate on the new host (do NOT copy the venv — it is
  not portable). See `services/launch/run-tts.sh` header for the venv
  and model env vars.

## 5. Re-point endpoints on the new host

Open System Setup (or edit `settings.json`) and set:
- Chat model endpoint -> the new host's LM Studio (often
  `http://127.0.0.1:1234/v1`).
- `image_endpoint` -> the new ComfyUI. If ComfyUI is now local to this
  box, set `http://127.0.0.1:8189`.
- Speech provider endpoint -> the local TTS (`http://127.0.0.1:9000`).

## 6. Start services and verify

```
scripts/run-tts.sh &              # or via the supervisor (inc 3)
./run_web.sh start
.venv/bin/python -m app.doctor      # must be 0 failed
```

The doctor is the gate: **0 failed** means the migration is healthy.
Warnings (e.g. no GPU on a CPU-only box) are acceptable and expected
where hardware is intentionally degraded.

## Moving files between hosts

Any file transfer works: `scp`, `rsync`, a USB drive, or a LAN share if
you run one. Full-scope bundles are encrypted end to end, so they are
safe to move over any transport. Verify hand-copied files (databases,
model dirs) with `sha256sum` on both ends; bundle import verifies every
payload file's checksum itself.

## Gotchas

- **TTS venv needs Python headers for triton JIT.** Without
  flash-attn installed, the Qwen TTS sidecar compiles triton kernels
  at first synthesis, which needs `Python.h`. Install the
  version-matched dev package (e.g. `python3.14-dev` on Ubuntu 26.04)
  or the first `/api/synthesize` call returns 503 with
  `fatal error: Python.h: No such file or directory` in tts.log.
  Found live during migration testing.
- **`startup_companion_mode: choose` requires `default_companion_id:
  null`** - the settings loader rejects the combination at service
  start. When hand-writing settings.json, keep them consistent.
- **Photo identity travels in full-scope bundles** (fixed
  2026-12-09): the `image_identity.toml` overlay in the companion's
  data dir is exported under `data/` and lands on import. Bundles
  made BEFORE that fix do not carry it - after importing one, set the
  identity once on the new host (Settings -> Photo identity, or
  `POST /api/image-identity` with lora+trigger+strength).
- **Starter portraits travel in full-scope bundles** (fixed in e8211bb,
  issue #3): the `portrait.<fmt>` file in the companion's data dir is
  exported under `data/` and lands on import. Bundles made BEFORE that
  commit do not carry it - after importing one, re-upload the portrait
  on the new host (Settings -> Portrait).
- **Cold photo renders are slow by design.** First render after >=15
  min idle measured 304 s on an RTX 3090 (QwenImage stages ~19.5 GB
  into VRAM); the 420 s cold budget covers it. Warm renders run ~60 s.
- **`POST /api/message` blocks until the turn completes** - a short
  curl `--max-time` returns 000 client-side while the server still
  finishes the turn. Poll `/api/transcript` instead of trusting the
  POST's exit code in scripts.

- **Do not copy Python venvs between machines** — recreate them.
- **CUDA vs ROCm vs MPS:** the TTS venv's torch build must match the new
  host's GPU vendor. Recreate the venv with the right torch on the new
  hardware rather than copying.
- **Voice profiles are portable:** each voice dir holds only
  metadata.json / provisioning.json / reference.txt / reference.wav /
  xvec.npy - no absolute paths. A plain copy works.
- **settings.json stores absolute helper-script paths** (the x-vector
  extract flow and voice-design swap scripts point into the repo's
  scripts/ directory). If the repo lands at a different path on the new
  host, re-run those creator flows once or edit the stored paths.
- **Trash window:** companions in `trash/` keep their 30-day recovery
  clock based on `deleted_at`; moving hosts does not reset it.
- **Ubuntu needs the versioned venv package** (`apt install
  python3.14-venv`, not the generic `python3-venv` hint). A bootstrap
  run that dies mid-venv-creation used to wedge retries; bootstrap now
  treats a pip-less venv as broken and recreates it (a58cee1).
- **Headless/root service startup needs an audio server pointer.**
  `sounddevice` requires `libportaudio2` plus a Pulse/PipeWire socket.
  Running the app as the desktop user works automatically; running as
  root over SSH needs `XDG_RUNTIME_DIR=/run/user/<uid>` and
  `PULSE_SERVER=unix:/run/user/<uid>/pulse/native` exported before
  `app.services up`.
- **If ComfyUI runs as a systemd service** (`systemctl
  stop/start comfyui`); the app degrades image to `degraded` while it
  is down and recovers to `ok` without an app restart.

## Alternate chat backends

The chat provider is selected by the stored `chat_model.provider_id`
(`lmstudio` | `llamacpp` | `vllm`); no env vars are required. Notes for
running llama.cpp or vLLM beside the app on a single-GPU box:

- **Free VRAM first.** Stop ComfyUI (it holds ~17 GB VRAM + ~22 GB RAM)
  and the TTS service before loading a large second model, or the
  loader OOMs. Restart them when done.
- **llama.cpp** (prebuilt CUDA binaries work without cmake/nvcc):
  `llama-server --model <gguf> [--mmproj <mmproj>] --host 0.0.0.0
  --port 10001 --ctx-size 8192 --jinja`. Use absolute paths; launching
  two servers with `cd x && a & b &` runs the second from the wrong cwd.
- **vLLM**: `vllm serve <hf-safetensors-dir> --port 10003
  --max-model-len 8192 --gpu-memory-utilization 0.88`. vLLM cannot read
  GGUF (needs HF safetensors). `--max-model-len` must be >= 8192: the
  companion system prompt is ~26k chars (~5.2k tokens); 4096 returns
  400. For a vision model add `--limit-mm-per-prompt '{"image":1}'`.
  Cold start runs 1.5-3 min.
- **Point the app** at a backend by writing `chat_model` in
  `~/.local/share/companion-ai/settings.json` (provider_id, model_key =
  the served model id/path, endpoint_url = server root, accepts_images
  true/false), then restart the web app.
- **Context accounting:** non-lmstudio providers use a heuristic token
  estimator (llama.cpp reads served n_ctx from /props; vLLM uses an
  8192 default window). LM Studio keeps exact SDK token counts.
