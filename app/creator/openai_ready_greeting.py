from collections.abc import Mapping
from copy import deepcopy
import math
import time

import requests

from app.creator.ready_greeting import (
    ReadyGreetingRequest,
    ReadyGreetingResult,
    build_ready_greeting_prompt,
)
from app.creator.openai_synthesis import (
    single_field_json_schema,
)


DEFAULT_READY_GREETING_TEMPERATURE = 0.4
DEFAULT_READY_GREETING_MAX_TOKENS = 500
DEFAULT_READY_GREETING_TIMEOUT_SECONDS = 120.0

_RESERVED_REQUEST_FIELDS = frozenset(
    {
        "model",
        "messages",
        "temperature",
        "max_tokens",
        "stream",
        "response_format",
    }
)


def _required_text(
    value,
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


class ReadyGreetingContractError(
    ValueError,
):
    """
    Model output reached the greeting parser but failed its strict contract.

    The exact assistant content is retained for diagnostics. The content is
    never repaired, rewritten, or partially accepted.
    """

    def __init__(
        self,
        message,
        *,
        raw_content,
    ):
        super().__init__(
            message
        )

        self.raw_content = (
            raw_content
        )


class OpenAICompatibleReadyGreetingGenerator:
    """
    Generate one Ready greeting through an OpenAI-compatible endpoint.

    Endpoint and model identity are explicit dependencies. Provider-specific
    request extensions may be supplied without entering the provider-neutral
    Ready greeting domain contract.
    """

    def __init__(
        self,
        endpoint_url,
        model,
        *,
        temperature=(
            DEFAULT_READY_GREETING_TEMPERATURE
        ),
        max_tokens=(
            DEFAULT_READY_GREETING_MAX_TOKENS
        ),
        timeout_seconds=(
            DEFAULT_READY_GREETING_TIMEOUT_SECONDS
        ),
        extra_request_fields=None,
        post=None,
    ):
        self.endpoint_url = _required_text(
            endpoint_url,
            "endpoint_url",
        )

        self.model = _required_text(
            model,
            "model",
        )

        if (
            isinstance(
                temperature,
                bool,
            )
            or not isinstance(
                temperature,
                (int, float),
            )
        ):
            raise TypeError(
                "temperature must be a number"
            )

        temperature = float(
            temperature
        )

        if (
            not math.isfinite(
                temperature
            )
            or not 0.0
            <= temperature
            <= 2.0
        ):
            raise ValueError(
                "temperature must be between "
                "0.0 and 2.0"
            )

        if (
            isinstance(
                max_tokens,
                bool,
            )
            or not isinstance(
                max_tokens,
                int,
            )
        ):
            raise TypeError(
                "max_tokens must be an integer"
            )

        if max_tokens <= 0:
            raise ValueError(
                "max_tokens must be positive"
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
        ):
            raise TypeError(
                "timeout_seconds must be a number"
            )

        timeout_seconds = float(
            timeout_seconds
        )

        if (
            not math.isfinite(
                timeout_seconds
            )
            or timeout_seconds <= 0.0
        ):
            raise ValueError(
                "timeout_seconds must be positive"
            )

        if extra_request_fields is None:
            extra_request_fields = {}

        if not isinstance(
            extra_request_fields,
            Mapping,
        ):
            raise TypeError(
                "extra_request_fields must be a mapping"
            )

        reserved = (
            set(
                extra_request_fields
            )
            & _RESERVED_REQUEST_FIELDS
        )

        if reserved:
            raise ValueError(
                "extra_request_fields cannot override "
                "reserved fields: "
                + ", ".join(
                    sorted(
                        reserved
                    )
                )
            )

        if (
            post is not None
            and not callable(
                post
            )
        ):
            raise TypeError(
                "post must be callable"
            )

        self.temperature = (
            temperature
        )

        self.max_tokens = (
            max_tokens
        )

        self.timeout_seconds = (
            timeout_seconds
        )

        self.extra_request_fields = (
            deepcopy(
                dict(
                    extra_request_fields
                )
            )
        )

        self._post = (
            post
            if post is not None
            else requests.post
        )

    def _request_payload(
        self,
        request,
    ):
        if not isinstance(
            request,
            ReadyGreetingRequest,
        ):
            raise TypeError(
                "request must be a "
                "ReadyGreetingRequest"
            )

        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Generate one companion's first "
                        "visible greeting from the supplied "
                        "reviewed persona and established "
                        "Starting Context. Follow the "
                        "response contract exactly and "
                        "return only the requested JSON "
                        "object."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        build_ready_greeting_prompt(
                            request
                        )
                    ),
                },
            ],
            "temperature": (
                self.temperature
            ),
            "max_tokens": (
                self.max_tokens
            ),
            "stream": False,
            "response_format": (
                single_field_json_schema("greeting")
            ),
        }

        payload.update(
            deepcopy(
                self.extra_request_fields
            )
        )

        return payload

    def _generate_content(
        self,
        request,
    ):
        payload = (
            self._request_payload(
                request
            )
        )

        started = time.monotonic()

        response = self._post(
            self.endpoint_url,
            json=payload,
            timeout=self.timeout_seconds,
        )

        _elapsed_seconds = (
            time.monotonic()
            - started
        )

        response.raise_for_status()

        try:
            data = response.json()
        except ValueError as exc:
            raise RuntimeError(
                "Ready greeting endpoint returned "
                "invalid JSON"
            ) from exc

        if not isinstance(
            data,
            dict,
        ):
            raise RuntimeError(
                "Ready greeting endpoint response "
                "must be a JSON object"
            )

        choices = data.get(
            "choices"
        )

        if (
            not isinstance(
                choices,
                list,
            )
            or not choices
        ):
            raise RuntimeError(
                "Ready greeting endpoint returned "
                "no response choices"
            )

        choice = choices[0]

        if not isinstance(
            choice,
            dict,
        ):
            raise RuntimeError(
                "Ready greeting response choice "
                "must be an object"
            )

        if (
            choice.get(
                "finish_reason"
            )
            == "length"
        ):
            raise RuntimeError(
                "Ready greeting response was truncated "
                "by the model token limit"
            )

        message = choice.get(
            "message"
        )

        if not isinstance(
            message,
            dict,
        ):
            raise RuntimeError(
                "Ready greeting endpoint returned "
                "no response message"
            )

        content = message.get(
            "content"
        )

        if not isinstance(
            content,
            str,
        ):
            raise RuntimeError(
                "Ready greeting response content "
                "must be a string"
            )

        content = content.strip()

        if not content:
            raise RuntimeError(
                "Ready greeting endpoint returned "
                "empty greeting content"
            )

        # Deliberately strict: reasoning_content, Markdown repair, substring
        # extraction, and other response recovery paths are not accepted.
        return content

    def generate_ready_greeting(
        self,
        request,
    ):
        if not isinstance(
            request,
            ReadyGreetingRequest,
        ):
            raise TypeError(
                "request must be a "
                "ReadyGreetingRequest"
            )

        content = self._generate_content(
            request
        )

        try:
            return ReadyGreetingResult.from_json(
                content
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise ReadyGreetingContractError(
                str(
                    exc
                ),
                raw_content=content,
            ) from exc
