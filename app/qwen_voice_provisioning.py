import base64
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading

import requests

from app.creator.voice_provisioning import (
    CreatorVoiceDeliveryProvisioningRequest,
    CreatorVoiceDeliveryProvisioningResult,
    CreatorVoiceDeliveryProvisioningUnavailable,
)


_DEFAULT_TIMEOUT_SECONDS = 180.0

_PROVISIONING_CONFIG_FIELDS = frozenset(
    {
        "endpoint_url",
        "timeout_seconds",
        "extraction_command",
        "extraction_timeout_seconds",
    }
)

# The extraction step stops the runtime service, loads the 1.7B Base
# speaker encoder, writes xvec.npy, and restarts the service. On an 8 GB
# card that whole choreography can take a couple of minutes; the default
# leaves generous headroom for model load plus health wait.
_DEFAULT_EXTRACTION_TIMEOUT_SECONDS = 600.0

_PROVISIONING_COMPATIBILITY_FIELDS = frozenset(
    {
        "model",
        "seed",
    }
)


def _required_text(
    value,
    *,
    field_name,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{field_name} must be a string"
        )

    value = value.strip()

    if not value:
        raise ValueError(
            f"{field_name} is required"
        )

    return value


def _provisioning_config(
    config,
):
    """
    Extract only Qwen configuration owned by delivery provisioning.

    Provisioning has its own explicit external-service endpoint. It is never
    inferred from the ordinary runtime synthesis endpoint or VoiceDesign
    endpoint.

    Historical model/seed placeholders deliberately have no semantics here.
    """

    if config is None:
        config = {}

    if not isinstance(
        config,
        dict,
    ):
        raise TypeError(
            "config must be an object or null"
        )

    provisioning = config.get(
        "provisioning"
    )

    if not isinstance(
        provisioning,
        dict,
    ):
        raise ValueError(
            "config.provisioning must be "
            "an object"
        )

    provisioning = deepcopy(
        provisioning
    )

    unknown = (
        set(provisioning)
        - _PROVISIONING_CONFIG_FIELDS
        - _PROVISIONING_COMPATIBILITY_FIELDS
    )

    if unknown:
        raise ValueError(
            "Unsupported config.provisioning "
            "field: "
            + ", ".join(
                sorted(
                    unknown
                )
            )
        )

    if "endpoint_url" not in provisioning:
        raise ValueError(
            "config.provisioning.endpoint_url "
            "is required"
        )

    endpoint_url = _required_text(
        provisioning[
            "endpoint_url"
        ],
        field_name=(
            "config.provisioning.endpoint_url"
        ),
    )

    timeout_seconds = (
        provisioning.get(
            "timeout_seconds",
            _DEFAULT_TIMEOUT_SECONDS,
        )
    )

    if (
        isinstance(
            timeout_seconds,
            bool,
        )
        or not isinstance(
            timeout_seconds,
            (
                int,
                float,
            ),
        )
    ):
        raise TypeError(
            "config.provisioning.timeout_seconds "
            "must be a number"
        )

    timeout_seconds = float(
        timeout_seconds
    )

    if timeout_seconds <= 0:
        raise ValueError(
            "config.provisioning.timeout_seconds "
            "must be positive"
        )

    extraction_command = provisioning.get(
        "extraction_command"
    )

    if extraction_command is not None:
        if (
            not isinstance(extraction_command, list)
            or not extraction_command
            or not all(
                isinstance(part, str) and part.strip()
                for part in extraction_command
            )
        ):
            raise TypeError(
                "config.provisioning.extraction_command "
                "must be null or a non-empty list "
                "of command strings"
            )

    extraction_timeout_seconds = provisioning.get(
        "extraction_timeout_seconds",
        _DEFAULT_EXTRACTION_TIMEOUT_SECONDS,
    )

    if (
        isinstance(extraction_timeout_seconds, bool)
        or not isinstance(
            extraction_timeout_seconds,
            (int, float),
        )
    ):
        raise TypeError(
            "config.provisioning.extraction_timeout_seconds "
            "must be a number"
        )

    extraction_timeout_seconds = float(
        extraction_timeout_seconds
    )

    if extraction_timeout_seconds <= 0:
        raise ValueError(
            "config.provisioning.extraction_timeout_seconds "
            "must be positive"
        )

    return {
        "endpoint_url": endpoint_url,
        "timeout_seconds": (
            timeout_seconds
        ),
        "extraction_command": extraction_command,
        "extraction_timeout_seconds": (
            extraction_timeout_seconds
        ),
    }


def _raise_for_response_error(
    response,
):
    try:
        response.raise_for_status()

    except requests.HTTPError as exc:
        detail = ""

        try:
            detail = (
                response.text
                .strip()
            )
        except (
            AttributeError,
            TypeError,
        ):
            pass

        message = (
            "Qwen voice provisioning "
            f"request failed: {exc}"
        )

        if detail:
            message += (
                f" Response: {detail[:1000]}"
            )

        raise (
            CreatorVoiceDeliveryProvisioningUnavailable(
                message
            )
        ) from exc


def _response_result(
    response,
):
    try:
        payload = response.json()
    except (
        AttributeError,
        TypeError,
        ValueError,
    ) as exc:
        raise (
            CreatorVoiceDeliveryProvisioningUnavailable(
                "Qwen voice provisioning "
                "returned an invalid response"
            )
        ) from exc

    if not isinstance(
        payload,
        dict,
    ):
        raise (
            CreatorVoiceDeliveryProvisioningUnavailable(
                "Qwen voice provisioning "
                "response must be an object"
            )
        )

    expected = {
        "provider_id",
        "voice_id",
    }

    # speaker_embedding is an optional service capability report:
    # whether the provisioned asset already carries xvec.npy. Older
    # services omit it, which means "unknown", not "absent".
    optional = {"speaker_embedding"}

    if not expected.issubset(set(payload)) or set(
        payload
    ) - expected - optional:
        raise (
            CreatorVoiceDeliveryProvisioningUnavailable(
                "Qwen voice provisioning "
                "response has an unsupported shape"
            )
        )

    try:
        provider_id = _required_text(
            payload[
                "provider_id"
            ],
            field_name=(
                "provisioning response "
                "provider_id"
            ),
        )

        voice_id = _required_text(
            payload[
                "voice_id"
            ],
            field_name=(
                "provisioning response "
                "voice_id"
            ),
        )

    except (
        TypeError,
        ValueError,
    ) as exc:
        raise (
            CreatorVoiceDeliveryProvisioningUnavailable(
                "Qwen voice provisioning "
                "response identity is invalid"
            )
        ) from exc

    if provider_id != "qwen":
        raise (
            CreatorVoiceDeliveryProvisioningUnavailable(
                "Qwen voice provisioning "
                "returned the wrong provider"
            )
        )

    speaker_embedding = payload.get("speaker_embedding")

    if speaker_embedding is not None and not isinstance(
        speaker_embedding, bool
    ):
        raise (
            CreatorVoiceDeliveryProvisioningUnavailable(
                "Qwen voice provisioning "
                "speaker_embedding flag is invalid"
            )
        )

    try:
        result = (
            CreatorVoiceDeliveryProvisioningResult(
                provider_id=provider_id,
                voice_id=voice_id,
            )
        )
    except (
        TypeError,
        ValueError,
    ) as exc:
        raise (
            CreatorVoiceDeliveryProvisioningUnavailable(
                "Qwen voice provisioning "
                "result is invalid"
            )
        ) from exc

    return result, speaker_embedding


class QwenCreatorVoiceDeliveryProvisioner:
    """
    Application-side adapter for external Qwen delivery provisioning.

    The adapter receives already-accepted provider-neutral canonical source
    material and one durable operation identity. It sends only the service
    provisioning contract and returns the provider-owned runtime voice id.

    It does not generate canonical identity, mutate Creator state, choose or
    manage models, start/stop services, or perform ordinary speech synthesis.
    """

    provider_id = "qwen"

    def __init__(
        self,
        *,
        config,
        post=None,
        subprocess_run=None,
        progress_callback=None,
    ):
        if (
            post is not None
            and not callable(
                post
            )
        ):
            raise TypeError(
                "post must be callable"
            )

        if (
            subprocess_run is not None
            and not callable(
                subprocess_run
            )
        ):
            raise TypeError(
                "subprocess_run must be callable"
            )

        if (
            progress_callback is not None
            and not callable(
                progress_callback
            )
        ):
            raise TypeError(
                "progress_callback must be callable"
            )

        self._config = (
            _provisioning_config(
                config
            )
        )

        self._post = (
            requests.post
            if post is None
            else post
        )

        self._subprocess_run = (
            subprocess.run
            if subprocess_run is None
            else subprocess_run
        )

        self._progress_callback = progress_callback

    @property
    def provisioning_config(
        self,
    ):
        return deepcopy(
            self._config
        )

    def set_progress_callback(
        self,
        progress_callback,
    ):
        """
        Attach or detach the per-attempt extraction progress callback.

        The Creator flow attaches a callback before each provisioning
        attempt and detaches it afterwards. Only one delivery attempt can
        be in flight at a time (enforced by Creator delivery state), so
        swapping the callback here is safe.
        """

        if (
            progress_callback is not None
            and not callable(
                progress_callback
            )
        ):
            raise TypeError(
                "progress_callback must be callable or None"
            )

        self._progress_callback = progress_callback

    def provision(
        self,
        request: CreatorVoiceDeliveryProvisioningRequest,
    ) -> CreatorVoiceDeliveryProvisioningResult:
        if not isinstance(
            request,
            CreatorVoiceDeliveryProvisioningRequest,
        ):
            raise TypeError(
                "request must be a "
                "CreatorVoiceDeliveryProvisioningRequest"
            )

        canonical = (
            request.canonical_asset
        )

        audio_path = (
            canonical.audio_path
        )

        if (
            not audio_path.exists()
            or audio_path.is_symlink()
            or not audio_path.is_file()
        ):
            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    "Canonical voice source audio "
                    "is missing or unsafe"
                )
            )

        try:
            audio = audio_path.read_bytes()
        except OSError as exc:
            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    "Canonical voice source audio "
                    "could not be read"
                )
            ) from exc

        if (
            len(audio) < 12
            or audio[:4] != b"RIFF"
            or audio[8:12] != b"WAVE"
        ):
            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    "Canonical voice source audio "
                    "is not WAV audio"
                )
            )

        payload = {
            "operation_id": (
                request.operation_id
            ),
            "audio_base64": (
                base64.b64encode(
                    audio
                ).decode(
                    "ascii"
                )
            ),
            "reference_text": (
                canonical.reference_text
            ),
            "language": (
                canonical.language
            ),
            "media_type": (
                canonical.media_type
            ),
        }

        try:
            response = self._post(
                self._config[
                    "endpoint_url"
                ],
                json=payload,
                timeout=(
                    self._config[
                        "timeout_seconds"
                    ]
                ),
            )

        except requests.RequestException as exc:
            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    "Qwen voice provisioning "
                    "service could not be reached"
                )
            ) from exc

        _raise_for_response_error(
            response
        )

        result, speaker_embedding = _response_result(
            response
        )

        # The CustomVoice runtime can only synthesize from a stored
        # speaker embedding, and provisioning itself never extracts one:
        # the 1.7B Base encoder cannot co-reside with the runtime service
        # on an 8 GB card. Unless the service reports the embedding is
        # already present, run the operator-configured extraction
        # command. That command owns the stop-service -> extract ->
        # restart choreography; the application deliberately never
        # manages the provider process itself.
        if speaker_embedding is False or (
            speaker_embedding is None
            and self._config["extraction_command"] is not None
        ):
            self._run_extraction_step(
                result.voice_id,
            )

        return result

    def _run_extraction_step(
        self,
        voice_id,
    ):
        command = self._config["extraction_command"]

        if command is None:
            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    "Provisioned voice has no speaker embedding "
                    "and config.provisioning.extraction_command "
                    "is not configured, so the Creator flow "
                    "cannot complete voice delivery"
                )
            )

        status_file = None

        if self._progress_callback is not None:
            handle = tempfile.NamedTemporaryFile(
                prefix="xvec-status-",
                suffix=".jsonl",
                delete=False,
            )
            handle.close()
            status_file = Path(handle.name)

        argv = [*command, "--voice-id", voice_id]

        if status_file is not None:
            argv += ["--status-file", str(status_file)]

        stop_tailing = threading.Event()
        tail_thread = None

        if status_file is not None:
            tail_thread = threading.Thread(
                target=self._tail_status_file,
                args=(status_file, stop_tailing),
                name="xvec-extract-status-tail",
                daemon=True,
            )
            tail_thread.start()

        try:
            completed = self._subprocess_run(
                argv,
                capture_output=True,
                text=True,
                timeout=self._config[
                    "extraction_timeout_seconds"
                ],
            )
        except subprocess.TimeoutExpired as exc:
            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    "Voice speaker-embedding extraction "
                    "timed out"
                )
            ) from exc
        except OSError as exc:
            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    "Voice speaker-embedding extraction "
                    "command could not be started"
                )
            ) from exc

        finally:
            if tail_thread is not None:
                stop_tailing.set()
                tail_thread.join(timeout=2)
            if status_file is not None:
                try:
                    status_file.unlink()
                except OSError:
                    pass

        if getattr(completed, "returncode", 1) != 0:
            detail = ""

            for stream in (
                getattr(completed, "stderr", None),
                getattr(completed, "stdout", None),
            ):
                if isinstance(stream, str) and stream.strip():
                    detail = stream.strip()
                    break

            message = "Voice speaker-embedding extraction failed"

            if detail:
                message += f": {detail[:1000]}"

            raise (
                CreatorVoiceDeliveryProvisioningUnavailable(
                    message
                )
            )

    def _tail_status_file(
        self,
        status_file,
        stop_event,
    ):
        """
        Forward extraction stages from the flow script's status file.

        The status file is tiny (a handful of appended JSON lines), so the
        tailer simply re-reads it on a short interval and reports each new
        complete line. Malformed or partial lines are skipped; the tailer
        is best-effort and never affects the provisioning outcome. A final
        drain runs after stop_event is set so the last stage is not lost.
        """

        processed = 0

        def drain():
            nonlocal processed

            try:
                content = status_file.read_text(
                    encoding="utf-8",
                    errors="replace",
                )
            except OSError:
                return

            lines = content.splitlines()

            complete_count = len(lines)
            if content and not content.endswith("\n"):
                complete_count -= 1

            for line in lines[processed:complete_count]:
                stage = self._parse_status_line(line)
                if stage is not None:
                    try:
                        self._progress_callback(stage)
                    except Exception:
                        pass

            processed = max(processed, complete_count)

        while True:
            drain()

            if stop_event.is_set():
                # Final drain: the subprocess may have finished (and the
                # main thread set the event) between this drain and the
                # stop check, so re-read once more before exiting. The
                # processed counter makes the extra drain idempotent.
                drain()
                return

            stop_event.wait(0.5)

    @staticmethod
    def _parse_status_line(line):
        line = line.strip()

        if not line:
            return None

        try:
            payload = json.loads(line)
        except ValueError:
            return None

        if not isinstance(payload, dict):
            return None

        stage = payload.get("stage")

        if not isinstance(stage, str) or not stage:
            return None

        return stage
