# systemd service units

System-level units for a host running the Companion AI stack as root
(paths assume the repo at /root/companion-workspace/companion-ai and
data under /root/.local/share/companion-ai; adjust ExecStart paths for
other layouts).

| unit | port | role |
|---|---|---|
| `llama-chat.service` | 10003 | llama.cpp chat server (llamacpp provider for chat + creator) |
| `companion-tts.service` | 9000 | Qwen TTS speech service (wraps scripts/run-tts.sh) |
| `companion-web.service` | 8765 | web chooser/creator/chat UI |
| `llama-embed.service` | 10004 | llama.cpp embedding server (semantic memory recall, optional) |

Install:

    sudo cp deploy/systemd/*.service /etc/systemd/system/
    sudo systemctl daemon-reload
    sudo systemctl enable --now llama-chat companion-tts companion-web

`llama-embed.service` is optional. To enable semantic memory recall,
point companion-web at it with a drop-in:

    sudo mkdir -p /etc/systemd/system/companion-web.service.d
    printf '[Service]\nEnvironment=COMPANION_MEMORY_EMBED_URL=http://127.0.0.1:10004\n' \
      | sudo tee /etc/systemd/system/companion-web.service.d/memory-embed.conf
    sudo systemctl daemon-reload && sudo systemctl restart companion-web

Without that variable set, retrieval stays lexical-only (FTS5 bm25);
if the embed server is down, retrieval also falls back to lexical-only
automatically.

Notes:

- These replace `python -m app.services up` for always-on hosts. Do not
  run both supervisors for the same service; `app.services up` will
  detect a live port and skip, but `app.services down` would stop the
  systemd-managed process. Pick one per host.
- No audio environment is required: host speaker playback degrades to
  silent fallback when no Pulse/PipeWire server is reachable (web-only
  deployments deliver speech through the browser).
- `llama-chat.service` is the chat/creator backend; companion-web
  readiness probes depend on it being up, so start it first.
