# Setup Guides

Companion AI runs entirely on your own machine: a persona you create
through a guided flow, with persistent memory, optional voice replies,
and image identity. Nothing leaves your hardware.

Pick your platform:

| Platform | Chat | Voice replies | Guide |
|---|---|---|---|
| Linux (NVIDIA GPU) | ✅ | ✅ | [linux.md](linux.md) |
| Windows 10/11 (NVIDIA GPU) | ✅ | ✅ | [windows.md](windows.md) |
| macOS (Apple Silicon) | ✅ | ✅ (MPS) | [macos.md](macos.md) |

Voice runs on CUDA (Linux/Windows) or MPS (Apple Silicon).

## The three moving parts

1. **Chat model** — a local OpenAI-compatible server you run yourself
   (LM Studio is the documented path; llama.cpp or vLLM also work).
   The app only talks to it on port 1234; it never starts or stops it.
2. **Speech runtime** (optional) — a standalone Qwen-TTS service on
   port 9000 that produces voice replies, including an emotion
   channel. You start and stop it; the app only observes it.
3. **The companion app** — this repo: companion profiles, memory, the
   Creator flow, and the chat UI at <http://127.0.0.1:8765>.

## What you need on every platform

- **Python 3.12+** (3.14 is the known-good runtime)
- **git**
- An NVIDIA GPU for the full experience. 8 GB VRAM is the floor for
  voice + emotion; smaller cards or no GPU run chat-only (CPU chat
  works, slowly).
- **LM Studio** (or another OpenAI-compatible server) for the chat model

## Where things live

- Companion profiles: `companions/<id>/` in the repo
  (`companion.toml` + `prompt.md`)
- App settings + service logs: `~/.local/share/companion-ai/`
  (override with `COMPANION_DATA_HOME`)
- Speech sidecar workspace: `~/companion-workspace/qwen-tts/`
  (override with `QWEN_TTS_DIR`)

## After installing on any platform

1. Start the app and open <http://127.0.0.1:8765>.
2. The **System Setup** page walks the four readiness checks: chat
   endpoint reachable → chat model loaded → speech provider healthy →
   at least one companion exists.
3. Use the **Creator** to build your first companion through a guided
   interview (persona → prompt → voice). Text chat works immediately;
   voice replies need a provisioned voice.

## Using it from your phone or tablet

By default the app is reachable only from the machine it runs on.
To use your companion from another device on the same Wi-Fi:

1. Open **System Setup → Network access** on the host machine.
2. Tick **Allow access from my network**, then restart the app.
   It now listens on your local network address (for example
   `http://192.168.1.100:8765`).
3. Click **Generate access token**. The token is shown once —
   write it down.
4. On your phone, open the host's address and enter the token.
   The device stays signed in until you revoke access.

The host machine never needs the token. **Revoke access** signs every
device out at once and invalidates the token; generating a new token
does the same. If network access is on but no token exists, outside
devices are refused until you create one.

Only devices on your own network can reach the app; it is not exposed
to the internet. Keep the token private anyway — it protects your
conversations and memories.

Docker is deliberately not used: the app's GPU-first services are
user-owned external processes it only observes, and a container layer
would only complicate device ownership on the desktop-first target
platforms.
