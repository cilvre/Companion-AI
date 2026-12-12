# Setup Guides

Companion AI runs entirely on your own machine: a persona you create
through a guided flow, with persistent memory, optional voice replies,
and image identity. Nothing leaves your hardware.

Pick your platform:

| Platform | Chat | Voice replies | Guide |
|---|---|---|---|
| Linux (NVIDIA GPU) | ✅ | ✅ | [linux.md](linux.md) |
| Windows 10/11 (NVIDIA GPU) | ✅ | ✅ | [windows.md](windows.md) |
| macOS (Apple Silicon) | ✅ | ❌ chat-only | [macos.md](macos.md) |

Voice is CUDA-pinned on both supported platforms, so macOS runs
chat-only today.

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

Docker is deliberately not used — the reasoning is in
[docs/docker-decision.md](../docker-decision.md).
