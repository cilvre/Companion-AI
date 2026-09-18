from pathlib import Path
from typing import Mapping

import requests

from app.voice_catalog import (
    AvailableVoice,
    VoiceCatalogUnavailable,
)


DEFAULT_PROVIDER_ID = "alltalk"


def _display_name(
    voice_id,
):
    stem = Path(
        voice_id
    ).stem

    return " ".join(
        stem.replace(
            "_",
            " ",
        ).split()
    )


class AllTalkVoiceCatalog:
    """
    Bootstrap-safe adapter for AllTalk's installed-voice endpoint.

    It deliberately does not import app.config or active-companion state.
    """

    def __init__(
        self,
        endpoint_url,
        *,
        provider_id=DEFAULT_PROVIDER_ID,
        timeout_seconds=10,
        get=None,
    ):
        if (
            not isinstance(
                endpoint_url,
                str,
            )
            or not endpoint_url.strip()
        ):
            raise ValueError(
                "endpoint_url is required"
            )

        if (
            not isinstance(
                provider_id,
                str,
            )
            or not provider_id.strip()
        ):
            raise ValueError(
                "provider_id is required"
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
                "timeout_seconds must be positive"
            )

        self.endpoint_url = (
            endpoint_url.strip()
        )

        self.provider_id = (
            provider_id.strip()
        )

        self.timeout_seconds = float(
            timeout_seconds
        )

        self._get = (
            requests.get
            if get is None
            else get
        )

    def list_voices(
        self,
    ):
        try:
            response = self._get(
                self.endpoint_url,
                timeout=(
                    self.timeout_seconds
                ),
            )

            response.raise_for_status()

            payload = response.json()
        except Exception as exc:
            raise VoiceCatalogUnavailable(
                "Could not load available voices"
            ) from exc

        if not isinstance(
            payload,
            Mapping,
        ):
            raise VoiceCatalogUnavailable(
                "Voice catalog response must "
                "be an object"
            )

        if payload.get(
            "status"
        ) != "success":
            raise VoiceCatalogUnavailable(
                "Voice catalog did not report success"
            )

        raw_voices = payload.get(
            "voices"
        )

        if not isinstance(
            raw_voices,
            list,
        ):
            raise VoiceCatalogUnavailable(
                "Voice catalog voices must "
                "be an array"
            )

        voices = []
        seen = set()

        for raw_voice in raw_voices:
            if (
                not isinstance(
                    raw_voice,
                    str,
                )
                or not raw_voice.strip()
            ):
                raise VoiceCatalogUnavailable(
                    "Voice catalog contains "
                    "an invalid voice identifier"
                )

            voice_id = (
                raw_voice.strip()
            )

            if (
                "/" in voice_id
                or "\\" in voice_id
            ):
                raise VoiceCatalogUnavailable(
                    "Voice catalog voice identifiers "
                    "must not contain paths"
                )

            if voice_id in seen:
                raise VoiceCatalogUnavailable(
                    "Voice catalog contains "
                    "duplicate voice identifiers"
                )

            seen.add(
                voice_id
            )

            voices.append(
                AvailableVoice(
                    provider_id=(
                        self.provider_id
                    ),
                    voice_id=voice_id,
                    display_name=(
                        _display_name(
                            voice_id
                        )
                    ),
                )
            )

        return tuple(
            sorted(
                voices,
                key=lambda voice: (
                    voice
                    .display_name
                    .casefold(),
                    voice.voice_id,
                ),
            )
        )
