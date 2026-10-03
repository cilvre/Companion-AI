import os
import re

import requests

from app.speech_provider import (
    SpeechSynthesisRequest,
)


_ALLTALK_CONFIG_FIELDS = frozenset(
    {
        "host_output_dir",
        "language",
        "timeout_seconds",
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


def _alltalk_output_file_name(
    companion_id,
):
    safe_id = re.sub(
        r"[^A-Za-z0-9_]+",
        "_",
        companion_id,
    ).strip("_")

    if not safe_id:
        safe_id = "companion"

    return f"{safe_id}_conversation"


def _raise_for_tts_error(
    response,
):
    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        detail = response.text.strip()

        message = (
            f"AllTalk TTS request failed: {exc}"
        )

        if detail:
            message += (
                f" Response: {detail[:1000]}"
            )

        raise RuntimeError(
            message
        ) from exc


class AllTalkSpeechProvider:
    """
    Runtime adapter for an explicitly configured AllTalk provider.

    The companion supplies canonical voice identity through
    SpeechSynthesisRequest. Application settings supply the AllTalk endpoint
    and provider-owned runtime configuration.

    No app.config TTS constants or active-companion globals are consulted.
    """

    provider_id = "alltalk"

    def __init__(
        self,
        endpoint_url,
        *,
        config=None,
        post=None,
        isfile=None,
    ):
        self.endpoint_url = _required_text(
            endpoint_url,
            field_name="endpoint_url",
        )

        if config is None:
            config = {}

        if not isinstance(
            config,
            dict,
        ):
            raise TypeError(
                "config must be an object or null"
            )

        unknown = (
            set(config)
            - _ALLTALK_CONFIG_FIELDS
        )

        if unknown:
            raise ValueError(
                "Unsupported AllTalk config field: "
                + ", ".join(
                    sorted(
                        unknown
                    )
                )
            )

        if "host_output_dir" not in config:
            raise ValueError(
                "config.host_output_dir is required"
            )

        self.host_output_dir = (
            _required_text(
                config[
                    "host_output_dir"
                ],
                field_name=(
                    "config.host_output_dir"
                ),
            )
        )

        language = config.get(
            "language",
            "en",
        )

        self.language = _required_text(
            language,
            field_name="config.language",
        )

        timeout_seconds = config.get(
            "timeout_seconds",
            180,
        )

        if (
            isinstance(
                timeout_seconds,
                bool,
            )
            or not isinstance(
                timeout_seconds,
                (int, float),
            )
            or timeout_seconds <= 0
        ):
            raise ValueError(
                "config.timeout_seconds must "
                "be a positive number"
            )

        self.timeout_seconds = float(
            timeout_seconds
        )

        if (
            post is not None
            and not callable(post)
        ):
            raise TypeError(
                "post must be callable"
            )

        if (
            isfile is not None
            and not callable(isfile)
        ):
            raise TypeError(
                "isfile must be callable"
            )

        self._post = (
            requests.post
            if post is None
            else post
        )

        self._isfile = (
            os.path.isfile
            if isfile is None
            else isfile
        )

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

        response = self._post(
            self.endpoint_url,
            data={
                "text_input": request.text,
                "text_filtering": "standard",
                "character_voice_gen": (
                    request.voice_id
                ),
                "language": self.language,
                "output_file_name": (
                    _alltalk_output_file_name(
                        request.companion_id
                    )
                ),
            },
            timeout=self.timeout_seconds,
        )

        _raise_for_tts_error(
            response
        )

        try:
            result = response.json()
        except Exception as exc:
            raise RuntimeError(
                "AllTalk returned an invalid "
                "JSON response."
            ) from exc

        if not isinstance(
            result,
            dict,
        ):
            raise RuntimeError(
                "AllTalk response must be "
                "an object."
            )

        container_output = result.get(
            "output_file_path"
        )

        if (
            not isinstance(
                container_output,
                str,
            )
            or not container_output.strip()
        ):
            raise RuntimeError(
                "AllTalk did not return an "
                "output file path."
            )

        filename = os.path.basename(
            container_output
        )

        if not filename:
            raise RuntimeError(
                "AllTalk returned an invalid "
                "output file path."
            )

        host_output = os.path.expanduser(
            os.path.join(
                self.host_output_dir,
                filename,
            )
        )

        if not self._isfile(
            host_output
        ):
            raise FileNotFoundError(
                "Audio file not found on host: "
                f"{host_output}"
            )

        return host_output
