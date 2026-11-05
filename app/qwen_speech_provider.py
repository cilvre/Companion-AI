from copy import deepcopy
from pathlib import Path
import re
import tempfile

import requests

from app.paths import runtime_data_dir
from app.speech_provider import (
    SpeechSynthesisRequest,
)


_DEFAULT_TIMEOUT_SECONDS = 180.0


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


def _runtime_config(
    config,
):
    """
    Extract only Qwen configuration needed for ordinary runtime synthesis.

    Other provider-owned sections, such as VoiceDesign or provisioning
    configuration, deliberately remain outside the runtime request.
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

    runtime = config.get(
        "runtime"
    )

    if not isinstance(
        runtime,
        dict,
    ):
        raise ValueError(
            "config.runtime must be an object"
        )

    runtime = deepcopy(
        runtime
    )

    if "model" not in runtime:
        raise ValueError(
            "config.runtime.model is required"
        )

    runtime["model"] = _required_text(
        runtime["model"],
        field_name="config.runtime.model",
    )

    return runtime


def _qwen_output_prefix(
    companion_id,
):
    safe_id = re.sub(
        r"[^A-Za-z0-9_]+",
        "_",
        companion_id,
    ).strip("_")

    if not safe_id:
        safe_id = "companion"

    return (
        f"{safe_id}_conversation_"
    )


def _raise_for_qwen_error(
    response,
):
    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        detail = response.text.strip()

        message = (
            "Qwen TTS request failed: "
            f"{exc}"
        )

        if detail:
            message += (
                f" Response: {detail[:1000]}"
            )

        raise RuntimeError(
            message
        ) from exc


def _wav_bytes(
    response,
):
    content = response.content

    if not isinstance(
        content,
        (bytes, bytearray),
    ):
        raise RuntimeError(
            "Qwen TTS returned invalid "
            "audio data."
        )

    content = bytes(
        content
    )

    if (
        len(content) < 12
        or content[:4] != b"RIFF"
        or content[8:12] != b"WAVE"
    ):
        raise RuntimeError(
            "Qwen TTS did not return "
            "WAV audio."
        )

    return content


class QwenSpeechProvider:
    """
    Runtime HTTP adapter for an external Qwen speech service.

    Companion AI intentionally does not import qwen_tts or model-runtime PyTorch here.
    The Qwen service owns the hardware-specific model process.

    The companion supplies canonical voice identity through
    SpeechSynthesisRequest. Application settings supply the service endpoint
    and provider-owned configuration.

    Only config.runtime crosses the ordinary synthesis boundary.
    VoiceDesign, provisioning, hidden delivery calibration, and persona canon
    remain separate concerns.
    """

    provider_id = "qwen"

    def __init__(
        self,
        endpoint_url,
        *,
        config=None,
        post=None,
        output_dir=None,
    ):
        self.endpoint_url = _required_text(
            endpoint_url,
            field_name="endpoint_url",
        )

        self.runtime_config = (
            _runtime_config(
                config
            )
        )

        if (
            post is not None
            and not callable(post)
        ):
            raise TypeError(
                "post must be callable"
            )

        self._post = (
            requests.post
            if post is None
            else post
        )

        if output_dir is None:
            output_dir = (
                runtime_data_dir()
                / "speech"
                / "qwen"
            )

        self.output_dir = Path(
            output_dir
        ).expanduser()

    def synthesize(
        self,
        request: SpeechSynthesisRequest,
    ) -> str | None:
        if not isinstance(
            request,
            SpeechSynthesisRequest,
        ):
            raise TypeError(
                "request must be a "
                "SpeechSynthesisRequest"
            )

        payload = {
            "text": request.text,
            "companion_id": (
                request.companion_id
            ),
            "voice_id": (
                request.voice_id
            ),
            "runtime": deepcopy(
                self.runtime_config
            ),
        }

        if request.emotion is not None:
            payload["emotion"] = request.emotion

        response = self._post(
            self.endpoint_url,
            json=payload,
            timeout=(
                _DEFAULT_TIMEOUT_SECONDS
            ),
        )

        _raise_for_qwen_error(
            response
        )

        audio = _wav_bytes(
            response
        )

        try:
            self.output_dir.mkdir(
                parents=True,
                exist_ok=True,
            )

            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=(
                    _qwen_output_prefix(
                        request.companion_id
                    )
                ),
                suffix=".wav",
                dir=self.output_dir,
                delete=False,
            ) as output:
                output.write(
                    audio
                )

                path = output.name

        except OSError as exc:
            raise RuntimeError(
                "Qwen TTS audio could not "
                "be saved locally."
            ) from exc

        return path
