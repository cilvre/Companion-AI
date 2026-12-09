"""Vision capability probe for the active chat model (M14 F2).

Sends a 1x1 image inside an OpenAI content-part array to the chat
completions endpoint and classifies the response:

* 200                -> "yes"  (the model accepted an image)
* 400/404/415/422    -> "no"   (the endpoint refused image content)
* anything else      -> "unknown" (auth faults, 5xx, offline: never
                                   guess capability from non-evidence)

The verdict only SEEDS the stored per-model setting
(chat_model.accepts_images). The user confirms once and the stored
boolean is the source of truth from then on - approved design
2026-12-05, because same-family text/vision twins cannot be told
apart by architecture and LM Studio exposes no vision flag.
"""

import threading
import time

import requests

# Smallest valid 1x1 transparent PNG.
PROBE_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ"
    "AAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)

# Generous: the endpoint may cold-load the model before answering.
PROBE_TIMEOUT_SECONDS = 60.0

VERDICT_YES = "yes"
VERDICT_NO = "no"
VERDICT_UNKNOWN = "unknown"

# Statuses that specifically evidence "this model refuses image
# content". Auth problems and server faults are NOT capability
# evidence and classify as unknown instead.
_REJECTION_STATUSES = frozenset({400, 404, 415, 422})


def completions_url(endpoint_url):
    """Normalize a stored endpoint base URL to a completions URL.

    Settings store the endpoint base (e.g. http://host:1234 or
    .../v1); the probe needs the full chat-completions path. Values
    that already carry the path pass through untouched.
    """
    base = (endpoint_url or "").strip().rstrip("/")
    if not base:
        raise ValueError("endpoint_url is required for the vision probe")
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


def probe_payload(model_key):
    """The one-turn image question; max_tokens=1 keeps it cheap."""
    return {
        "model": model_key,
        "max_tokens": 1,
        "stream": False,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "What is in this image?"},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": "data:image/png;base64,"
                            + PROBE_PNG_B64
                        },
                    },
                ],
            }
        ],
    }


def probe_endpoint(
    endpoint_url,
    model_key,
    *,
    transport=None,
    timeout=PROBE_TIMEOUT_SECONDS,
):
    """Classify one endpoint/model pair: yes | no | unknown."""
    url = completions_url(endpoint_url)
    post = transport or requests.post
    try:
        response = post(
            url, json=probe_payload(model_key), timeout=timeout
        )
    except Exception:
        return VERDICT_UNKNOWN
    status = getattr(response, "status_code", None)
    if status == 200:
        return VERDICT_YES
    if status in _REJECTION_STATUSES:
        return VERDICT_NO
    return VERDICT_UNKNOWN


class VisionProbeState:
    """Background one-shot probe of the active chat model.

    Mirrors CapabilityState: /api/state never blocks on network work.
    ensure_started probes at most once per process per model_key, and
    only while the stored setting is still null (seeding is a
    first-time convenience; a decided model is never re-probed
    automatically). refresh() is the synchronous "Test now" path.
    """

    def __init__(self, settings_provider=None):
        self._settings_provider = settings_provider
        self._lock = threading.Lock()
        self._started_keys = set()
        self._result = None

    def set_settings_provider(self, provider):
        self._settings_provider = provider

    def _active_chat_model(self):
        settings = self._settings_provider()
        return getattr(settings, "chat_model", None)

    def ensure_started(self):
        model = self._active_chat_model()
        if model is None or not model.endpoint_url:
            return
        if getattr(model, "accepts_images", None) is not None:
            return  # already probed-and-confirmed: seeding only
        with self._lock:
            if model.model_key in self._started_keys:
                return
            self._started_keys.add(model.model_key)
        thread = threading.Thread(
            target=self._probe,
            args=(model,),
            name="vision-probe",
            daemon=True,
        )
        thread.start()

    def _probe(self, model):
        verdict = probe_endpoint(model.endpoint_url, model.model_key)
        self._store(model.model_key, verdict)

    def refresh(self, model=None):
        """Probe synchronously (settings page 'Test now', tests)."""
        model = model if model is not None else self._active_chat_model()
        if model is None or not model.endpoint_url:
            self._store(getattr(model, "model_key", None), VERDICT_UNKNOWN)
        else:
            self._store(
                model.model_key,
                probe_endpoint(model.endpoint_url, model.model_key),
            )
        return self.result

    def _store(self, model_key, verdict):
        with self._lock:
            self._result = {
                "model_key": model_key,
                "verdict": verdict,
                "probed_at": time.strftime(
                    "%Y-%m-%dT%H:%M:%SZ", time.gmtime()
                ),
            }

    @property
    def result(self):
        with self._lock:
            return dict(self._result) if self._result else None


# Process-wide singleton wired by the web server.
VISION_PROBE = VisionProbeState()
