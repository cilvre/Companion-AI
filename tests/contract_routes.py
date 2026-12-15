"""Route catalog for the web-server migration contract (increment 7).

One catalog drives BOTH capture and replay. Each entry:
    (server, method, path, payload, strictness)

strictness:
- "full":  status + content-type + normalized JSON body must match
- "shape": status + content-type only (static assets whose bytes change
           with every commit, and environment-dependent routes)

Routes deliberately NOT captured (documented in
docs/webserver-route-inventory.md):
- /api/transcribe (needs real audio + whisper service)
- /api/gallery/generate, /api/speech/regenerate happy paths (need live
  providers; the error paths ARE captured with a missing id)
- /api/gallery/delete happy path (destructive on real galleries; covered
  by unit tests)
- creator flow POSTs that advance draft state machines (covered by the
  15k-line chooser suite, which is itself ported in increment 3)
"""

CHAT_ROUTES = [
    ("chat", "GET", "/", None, "shape"),
    ("chat", "GET", "/settings", None, "shape"),
    ("chat", "GET", "/styles.css", None, "shape"),
    ("chat", "GET", "/app.js", None, "shape"),
    ("chat", "GET", "/settings.js", None, "shape"),
    ("chat", "GET", "/api/memory/pending", None, "full"),
    ("chat", "GET", "/api/memory/user", None, "full"),
    ("chat", "POST", "/api/memory/user/delete", {"memory_id": 0}, "full"),
    ("chat", "GET", "/api/memory/all", None, "full"),
    ("chat", "POST", "/api/memory/delete", {"source": "user", "memory_id": 0}, "full"),
    ("chat", "GET", "/api/state", None, "full"),
    ("chat", "GET", "/api/settings", None, "shape"),
    ("chat", "GET", "/api/companions", None, "shape"),
    ("chat", "GET", "/api/transcript", None, "full"),
    ("chat", "GET", "/api/transcript?after=0&since=1", None, "full"),
    ("chat", "GET", "/api/avatar", None, "shape"),
    ("chat", "GET", "/api/gallery", None, "full"),
    ("chat", "GET", "/api/gallery/image?artifact_id=missing", None, "full"),
    ("chat", "GET", "/api/speech?artifact_id=missing", None, "full"),
    ("chat", "POST", "/api/message", {"text": "contract probe"}, "full"),
    ("chat", "POST", "/api/audio", {"voice_enabled": True, "volume": 0.5}, "full"),
    ("chat", "POST", "/api/speech/regenerate", {"message_id": "missing"}, "full"),
    ("chat", "POST", "/api/gallery/delete", {"artifact_id": "missing"}, "full"),
]

CHOOSER_ROUTES = [
    ("chooser", "GET", "/", None, "shape"),
    ("chooser", "GET", "/creator", None, "shape"),
    ("chooser", "GET", "/settings", None, "shape"),
    ("chooser", "GET", "/settings.js", None, "shape"),
    ("chooser", "GET", "/chooser.js", None, "shape"),
    ("chooser", "GET", "/styles.css", None, "shape"),
    ("chooser", "GET", "/api/companions", None, "shape"),
    ("chooser", "GET", "/api/models", None, "shape"),
    ("chooser", "GET", "/api/settings", None, "shape"),
    ("chooser", "GET", "/api/avatar?companion_id=rowan", None, "shape"),
    ("chooser", "GET", "/api/avatar", None, "full"),
    ("chooser", "GET", "/api/creator/state", None, "full"),
    ("chooser", "GET", "/api/creator/drafts", None, "full"),
    ("chooser", "GET", "/api/model/status", None, "shape"),
    ("chooser", "GET", "/api/speech/providers", None, "shape"),
    ("chooser", "GET", "/api/speech/status", None, "shape"),
    ("chooser", "GET", "/api/system/hardware", None, "shape"),
    ("chooser", "GET", "/api/system/recommendations", None, "shape"),
    ("chooser", "POST", "/api/select", {"companion_id": "ghost"}, "full"),
    ("chooser", "POST", "/api/creator/resume", {"draft_id": "ghost"}, "full"),
]

ALL_ROUTES = CHAT_ROUTES + CHOOSER_ROUTES


def fixture_name(entry):
    server, method, path, payload, strictness = entry
    clean = (
        path.strip("/")
        .replace("/", "_")
        .replace("?", "_")
        .replace("=", "-")
        .replace("&", "_")
    )
    if not clean:
        clean = "root"
    if "missing" in clean:
        clean = clean.replace("artifact_id-missing", "missing")
        clean = clean.replace("message_id-missing", "missing")
        clean = clean.rstrip("_")
    if "ghost" in clean:
        clean = clean.replace("companion_id-ghost", "ghost")
        clean = clean.replace("draft_id-ghost", "ghost")
        clean = clean.rstrip("_")
    base = f"{server}_{method}_{clean}"
    return base.replace("__", "_") + ".json"
