"""One shared photo-generation service for both trigger routes.

Two entry points exist in the app (the user asks for a photo; the
companion authors one into its reply), but they must behave
identically: same template composition, same provider, same artifact
store, same truthful failure taxonomy. That shared path lives here.

The service never raises for expected failures. It returns a result
dict that is either::

    {"ok": True, "artifact": <artifact dict>, "prompt": ..., "seed": ...}

or::

    {"ok": False, "error_code": <IMAGE_ERROR_CODES>, "detail": ...}

so a companion turn can degrade gracefully ("the photo didn't come
out") without the conversation path needing exception handling.
"""

import time
from datetime import datetime, timezone

from app.image_generation.artifacts import (
    ImageArtifactError,
    ImageArtifactStore,
    ImageProvenance,
)
from app.image_generation.contract import (
    ImageContractError,
    ImageRequest,
    ImageSize,
)
from app.image_generation.templates import (
    NEGATIVE_PROMPT,
    PromptTemplateError,
    compose_prompt,
)

DEFAULT_POLL_INTERVAL = 2.0
DEFAULT_TIMEOUT = 180.0

# A cold ComfyUI render (model staged to VRAM after idle) measured
# ~5 minutes on the 3090box, well past the warm budget above, while
# warm renders run ~60s. The first render after an idle period gets
# this longer budget so a genuine cold start is not killed as a
# timeout; renders soon after a success keep the tight warm budget so
# real hangs still fail fast.
DEFAULT_COLD_TIMEOUT = 420.0
COLD_AFTER_IDLE_SECONDS = 900.0

# Process-global because PhotoService is constructed per request:
# monotonic time of the last successful render, or None if this
# process has never completed one (treated as cold).
_last_success_monotonic = None


def note_render_success(now=None):
    """Record a successful render (marks the provider warm)."""
    global _last_success_monotonic
    _last_success_monotonic = (
        time.monotonic() if now is None else now
    )


def reset_provider_warmth():
    """Forget warmth state (tests; also usable after a provider swap)."""
    global _last_success_monotonic
    _last_success_monotonic = None


class PhotoServiceError(Exception):
    """Construction-time misconfiguration (not a generation failure)."""


class PhotoService:
    """Generate one companion photo end to end.

    provider: a ComfyUIProvider configured for qwen-image-v1 mode.
    poll_interval / timeout: job wait policy; tests inject small
    values and a scripted transport.
    """

    def __init__(
        self,
        provider,
        *,
        poll_interval=DEFAULT_POLL_INTERVAL,
        timeout=DEFAULT_TIMEOUT,
        cold_timeout=DEFAULT_COLD_TIMEOUT,
        sleep=time.sleep,
        store_root=None,
    ):
        if provider is None or not hasattr(provider, "submit"):
            raise PhotoServiceError("provider must be a ComfyUIProvider")
        if isinstance(poll_interval, bool) or not isinstance(
            poll_interval, (int, float)
        ) or poll_interval <= 0:
            raise PhotoServiceError("poll_interval must be positive")
        if isinstance(timeout, bool) or not isinstance(
            timeout, (int, float)
        ) or timeout <= 0:
            raise PhotoServiceError("timeout must be positive")
        if (
            isinstance(cold_timeout, bool)
            or not isinstance(cold_timeout, (int, float))
            or cold_timeout < timeout
        ):
            raise PhotoServiceError(
                "cold_timeout must be >= timeout"
            )

        self._provider = provider
        self._poll_interval = float(poll_interval)
        self._timeout = float(timeout)
        self._cold_timeout = float(cold_timeout)
        self._sleep = sleep
        self._store_root = store_root

    def list_loras(self):
        """LoRA filenames the endpoint can load, or None if unknown.

        Used by the settings UI and the pre-flight check. A transport
        failure is reported as None ("unknown") rather than raising:
        an unreachable listing must not block generation.
        """

        lister = getattr(self._provider, "list_loras", None)

        if lister is None:
            return None

        try:
            return lister()
        except Exception:
            return None

    def _effective_budget(self, started):
        """Warm budget after a recent success, cold budget after idle.

        Cold means this process never completed a render, or the last
        one is older than COLD_AFTER_IDLE_SECONDS. Tests can pin the
        choice by injecting equal timeout/cold_timeout.
        """
        last = _last_success_monotonic
        if last is not None and (started - last) < COLD_AFTER_IDLE_SECONDS:
            return self._timeout
        return max(self._timeout, self._cold_timeout)

    def request_photo(
        self,
        companion_id,
        *,
        description=None,
        slots=None,
        seed=None,
        size=None,
        presentation_state=None,
        identity=None,
    ):
        """Compose, generate, and store one photo. Never raises for
        expected failures; returns the ok/error result dict."""

        if not isinstance(companion_id, str) or not companion_id.strip():
            return {
                "ok": False,
                "error_code": "invalid_request",
                "detail": "companion_id is required",
            }

        try:
            prompt = compose_prompt(
                description, identity=identity, **(slots or {})
            )
        except PromptTemplateError as exc:
            return {
                "ok": False,
                "error_code": "invalid_request",
                "detail": str(exc),
            }

        if size is None:
            size = ImageSize(1024, 1024)
        elif not isinstance(size, ImageSize):
            return {
                "ok": False,
                "error_code": "invalid_request",
                "detail": "size must be an ImageSize",
            }

        try:
            request = ImageRequest(
                companion_id=companion_id.strip(),
                prompt=prompt,
                size=size,
                seed=seed,
                presentation_state=presentation_state,
                negative_prompt=NEGATIVE_PROMPT,
            )
        except ImageContractError as exc:
            return {
                "ok": False,
                "error_code": "invalid_request",
                "detail": str(exc),
            }

        started = time.monotonic()

        try:
            job = self._provider.submit(request)
        except ImageContractError as exc:
            return {
                "ok": False,
                "error_code": "invalid_request",
                "detail": str(exc),
            }

        deadline = started + self._effective_budget(started)

        while job.state in ("queued", "running"):
            if time.monotonic() >= deadline:
                return {
                    "ok": False,
                    "error_code": "timeout",
                    "detail": "generation did not finish in time",
                }
            self._sleep(self._poll_interval)
            job = self._provider.poll(job)

        if job.state == "failed":
            return {
                "ok": False,
                "error_code": job.error_code or "generation_failed",
                "detail": f"provider job failed ({job.job_id})",
            }

        try:
            data, _ref = self._provider.fetch_image(job)
        except ImageContractError as exc:
            return {
                "ok": False,
                "error_code": "generation_failed",
                "detail": str(exc),
            }

        provenance = ImageProvenance(
            provider_id=self._provider.provider_id,
            model=self._provider.model_name,
            workflow_version=self._provider.workflow_version,
            prompt=prompt,
            seed=self._provider.seed_used(job.job_id),
            presentation_state=presentation_state,
            generation_seconds=round(time.monotonic() - started, 3),
        )

        try:
            artifact = ImageArtifactStore(
                companion_id.strip(),
                root=self._store_root,
            ).store(
                data=data,
                width=size.width,
                height=size.height,
                provenance=provenance,
                created_at=datetime.now(timezone.utc),
            )
        except ImageArtifactError as exc:
            return {
                "ok": False,
                "error_code": "generation_failed",
                "detail": f"generation succeeded but storing failed: {exc}",
            }

        note_render_success()

        return {
            "ok": True,
            "artifact": artifact.as_dict(),
            "prompt": prompt,
            "seed": provenance.seed,
        }
