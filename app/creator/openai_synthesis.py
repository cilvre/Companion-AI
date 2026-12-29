from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
import json
import math
import time

import requests

from app.creator.synthesis import (
    SectionSynthesisRequest,
    SectionSynthesisResult,
    SynthesisReadiness,
    SynthesisReadinessFailureKind,
    build_section_synthesis_prompt,
)


DEFAULT_SYNTHESIS_TEMPERATURE = 0.2
DEFAULT_SYNTHESIS_MAX_TOKENS = 1800
DEFAULT_SYNTHESIS_TIMEOUT_SECONDS = 120.0

DEFAULT_CREATOR_SYNTHESIS_EXTRA_REQUEST_FIELDS = {
    # Two provider spellings of the same intent: synthesis is strict-JSON
    # extraction work, not reasoning work, and thinking tokens count
    # against max_tokens (a thinking Qwen truncated identity synthesis at
    # 1800 tokens on LM Studio, 2026-11-07). chat_template_kwargs is the
    # vLLM-style spelling; LM Studio and llama.cpp honor reasoning_effort.
    "chat_template_kwargs": {
        "enable_thinking": False,
    },
    "reasoning_effort": "none",
}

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


def single_field_json_schema(field_name):
    """
    Strict OpenAI-compatible response_format for one nonblank string field.

    Constrained decoding is the reliable contract: qwen3.6-35b-a3b on
    LM Studio returned bare prose instead of the requested JSON object in
    most attempts even with explicit instructions (measured 2026-11-07:
    5 of 6 failures), while json_schema strict mode produced valid output
    every time. LM Studio rejects response_format json_object but honors
    json_schema; llama.cpp and vLLM also support json_schema.
    """

    return {
        "type": "json_schema",
        "json_schema": {
            "name": f"synthesis_{field_name}",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    field_name: {
                        "type": "string",
                        "minLength": 1,
                    },
                },
                "required": [field_name],
                "additionalProperties": False,
            },
        },
    }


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


def _usage_count(
    usage,
    key,
):
    value = usage.get(
        key
    )

    if (
        isinstance(value, bool)
        or not isinstance(
            value,
            int,
        )
        or value < 0
    ):
        return None

    return value


@dataclass(frozen=True)
class SynthesisGenerationMetadata:
    requested_model: str
    reported_model: str | None
    finish_reason: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    elapsed_seconds: float


class SynthesisContractError(ValueError):
    """
    Model output reached the synthesis parser but did not satisfy the
    synthesis result contract.

    The exact assistant content is preserved for diagnostics and
    benchmark review. The content is not repaired or accepted.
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


class OpenAICompatibleSynthesisBackend:
    """
    Persona synthesis through an OpenAI-compatible chat-completions
    endpoint.

    Runtime companion configuration is deliberately not imported here.
    The creator's endpoint and model are explicit dependencies.

    Provider-specific request extensions can be supplied through
    extra_request_fields without making them part of the creator's
    domain contract.
    """

    def __init__(
        self,
        endpoint_url,
        model,
        *,
        temperature=DEFAULT_SYNTHESIS_TEMPERATURE,
        max_tokens=DEFAULT_SYNTHESIS_MAX_TOKENS,
        timeout_seconds=(
            DEFAULT_SYNTHESIS_TIMEOUT_SECONDS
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

        self._last_generation_metadata = None

    @property
    def last_generation_metadata(
        self,
    ):
        return (
            self._last_generation_metadata
        )

    def check_readiness(
        self,
    ):
        """
        Verify the real synthesis generation path and strict JSON behavior.

        This deliberately performs an actual model generation rather than
        relying on a model-list or health endpoint.
        """

        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are performing a synthesis "
                        "backend readiness check. Follow "
                        "the requested response format "
                        "exactly."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        "Return exactly this JSON object "
                        "and no other text:\n"
                        '{"status":"ready"}'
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
            "response_format": single_field_json_schema(
                "status"
            ),
        }

        payload.update(
            deepcopy(
                self.extra_request_fields
            )
        )

        started = time.monotonic()

        try:
            response = self._post(
                self.endpoint_url,
                json=payload,
                timeout=self.timeout_seconds,
            )

            response.raise_for_status()

        except requests.RequestException as exc:
            return SynthesisReadiness(
                ready=False,
                requested_model=self.model,
                reported_model=None,
                elapsed_seconds=(
                    time.monotonic()
                    - started
                ),
                failure_kind=(
                    SynthesisReadinessFailureKind
                    .TRANSPORT
                ),
                message=str(
                    exc
                )
                or "Synthesis backend request failed",
            )

        elapsed_seconds = (
            time.monotonic()
            - started
        )

        try:
            data = response.json()
        except ValueError:
            return SynthesisReadiness(
                ready=False,
                requested_model=self.model,
                reported_model=None,
                elapsed_seconds=elapsed_seconds,
                failure_kind=(
                    SynthesisReadinessFailureKind
                    .RESPONSE
                ),
                message=(
                    "Synthesis endpoint returned "
                    "invalid JSON"
                ),
            )

        if not isinstance(
            data,
            dict,
        ):
            return SynthesisReadiness(
                ready=False,
                requested_model=self.model,
                reported_model=None,
                elapsed_seconds=elapsed_seconds,
                failure_kind=(
                    SynthesisReadinessFailureKind
                    .RESPONSE
                ),
                message=(
                    "Synthesis endpoint response "
                    "must be a JSON object"
                ),
            )

        reported_model = data.get(
            "model"
        )

        if not isinstance(
            reported_model,
            str,
        ):
            reported_model = None
        else:
            reported_model = (
                reported_model.strip()
                or None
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
            return SynthesisReadiness(
                ready=False,
                requested_model=self.model,
                reported_model=reported_model,
                elapsed_seconds=elapsed_seconds,
                failure_kind=(
                    SynthesisReadinessFailureKind
                    .RESPONSE
                ),
                message=(
                    "Synthesis endpoint returned "
                    "no response choices"
                ),
            )

        choice = choices[0]

        if not isinstance(
            choice,
            dict,
        ):
            return SynthesisReadiness(
                ready=False,
                requested_model=self.model,
                reported_model=reported_model,
                elapsed_seconds=elapsed_seconds,
                failure_kind=(
                    SynthesisReadinessFailureKind
                    .RESPONSE
                ),
                message=(
                    "Synthesis response choice "
                    "must be an object"
                ),
            )

        if (
            choice.get(
                "finish_reason"
            )
            == "length"
        ):
            return SynthesisReadiness(
                ready=False,
                requested_model=self.model,
                reported_model=reported_model,
                elapsed_seconds=elapsed_seconds,
                failure_kind=(
                    SynthesisReadinessFailureKind
                    .RESPONSE
                ),
                message=(
                    "Synthesis readiness response "
                    "was truncated"
                ),
            )

        message = choice.get(
            "message"
        )

        if not isinstance(
            message,
            dict,
        ):
            return SynthesisReadiness(
                ready=False,
                requested_model=self.model,
                reported_model=reported_model,
                elapsed_seconds=elapsed_seconds,
                failure_kind=(
                    SynthesisReadinessFailureKind
                    .RESPONSE
                ),
                message=(
                    "Synthesis endpoint returned "
                    "no response message"
                ),
            )

        content = message.get(
            "content"
        )

        if not isinstance(
            content,
            str,
        ):
            return SynthesisReadiness(
                ready=False,
                requested_model=self.model,
                reported_model=reported_model,
                elapsed_seconds=elapsed_seconds,
                failure_kind=(
                    SynthesisReadinessFailureKind
                    .RESPONSE
                ),
                message=(
                    "Synthesis response content "
                    "must be a string"
                ),
            )

        content = content.strip()

        if not content:
            return SynthesisReadiness(
                ready=False,
                requested_model=self.model,
                reported_model=reported_model,
                elapsed_seconds=elapsed_seconds,
                failure_kind=(
                    SynthesisReadinessFailureKind
                    .CONTRACT
                ),
                message=(
                    "Synthesis model returned "
                    "empty readiness content"
                ),
                raw_content=content,
            )

        try:
            decoded = json.loads(
                content
            )
        except json.JSONDecodeError:
            return SynthesisReadiness(
                ready=False,
                requested_model=self.model,
                reported_model=reported_model,
                elapsed_seconds=elapsed_seconds,
                failure_kind=(
                    SynthesisReadinessFailureKind
                    .CONTRACT
                ),
                message=(
                    "Synthesis model did not return "
                    "valid bare JSON"
                ),
                raw_content=content,
            )

        if decoded != {
            "status": "ready",
        }:
            return SynthesisReadiness(
                ready=False,
                requested_model=self.model,
                reported_model=reported_model,
                elapsed_seconds=elapsed_seconds,
                failure_kind=(
                    SynthesisReadinessFailureKind
                    .CONTRACT
                ),
                message=(
                    "Synthesis model did not satisfy "
                    "the readiness JSON contract"
                ),
                raw_content=content,
            )

        return SynthesisReadiness(
            ready=True,
            requested_model=self.model,
            reported_model=reported_model,
            elapsed_seconds=elapsed_seconds,
        )

    def _request_payload(
        self,
        request,
    ):
        if not isinstance(
            request,
            SectionSynthesisRequest,
        ):
            raise TypeError(
                "request must be a "
                "SectionSynthesisRequest"
            )

        prompt = (
            build_section_synthesis_prompt(
                request
            )
        )

        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You synthesize one companion "
                        "persona from structured creator "
                        "input. Follow the supplied "
                        "synthesis contract exactly. "
                        "Return only the requested JSON "
                        "object with no markdown fences, "
                        "commentary, or additional keys."
                    ),
                },
                {
                    "role": "user",
                    "content": prompt,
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
                single_field_json_schema(
                    request.output.value
                )
            ),
        }

        payload.update(
            deepcopy(
                self.extra_request_fields
            )
        )

        return payload

    def _record_metadata(
        self,
        data,
        choice,
        elapsed_seconds,
    ):
        usage = data.get(
            "usage"
        )

        if not isinstance(
            usage,
            dict,
        ):
            usage = {}

        reported_model = data.get(
            "model"
        )

        if not isinstance(
            reported_model,
            str,
        ):
            reported_model = None
        else:
            reported_model = (
                reported_model.strip()
                or None
            )

        finish_reason = choice.get(
            "finish_reason"
        )

        if not isinstance(
            finish_reason,
            str,
        ):
            finish_reason = None

        self._last_generation_metadata = (
            SynthesisGenerationMetadata(
                requested_model=(
                    self.model
                ),
                reported_model=(
                    reported_model
                ),
                finish_reason=(
                    finish_reason
                ),
                prompt_tokens=(
                    _usage_count(
                        usage,
                        "prompt_tokens",
                    )
                ),
                completion_tokens=(
                    _usage_count(
                        usage,
                        "completion_tokens",
                    )
                ),
                total_tokens=(
                    _usage_count(
                        usage,
                        "total_tokens",
                    )
                ),
                elapsed_seconds=(
                    elapsed_seconds
                ),
            )
        )

    def _generate_content(
        self,
        request,
    ):
        """
        Execute one strict OpenAI-compatible synthesis generation.

        Request-specific prompt construction happens in _request_payload().
        This method owns only shared transport, endpoint-response validation,
        metadata recording, and extraction of exact assistant content.
        """

        # Metadata belongs to one exact generation attempt.
        # A failure before response metadata is available must
        # never inherit metadata from the previous attempt.
        self._last_generation_metadata = None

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

        elapsed_seconds = (
            time.monotonic()
            - started
        )

        response.raise_for_status()

        try:
            data = response.json()
        except ValueError as exc:
            raise RuntimeError(
                "Synthesis endpoint returned "
                "invalid JSON"
            ) from exc

        if not isinstance(
            data,
            dict,
        ):
            raise RuntimeError(
                "Synthesis endpoint response "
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
                "Synthesis endpoint returned "
                "no response choices"
            )

        choice = choices[0]

        if not isinstance(
            choice,
            dict,
        ):
            raise RuntimeError(
                "Synthesis response choice "
                "must be an object"
            )

        self._record_metadata(
            data,
            choice,
            elapsed_seconds,
        )

        if (
            choice.get(
                "finish_reason"
            )
            == "length"
        ):
            raise RuntimeError(
                "Synthesis response was truncated "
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
                "Synthesis endpoint returned "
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
                "Synthesis response content "
                "must be a string"
            )

        content = content.strip()

        if not content:
            raise RuntimeError(
                "Synthesis endpoint returned "
                "empty synthesis content"
            )

        # Deliberately strict: do not strip markdown fences,
        # recover reasoning text, or extract a JSON-looking
        # substring. Invalid model output must fail closed.
        return content


    def synthesize_section(
        self,
        request,
    ):
        if not isinstance(
            request,
            SectionSynthesisRequest,
        ):
            raise TypeError(
                "request must be a "
                "SectionSynthesisRequest"
            )

        content = self._generate_content(
            request
        )

        try:
            return SectionSynthesisResult.from_json(
                request,
                content,
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise SynthesisContractError(
                str(
                    exc
                ),
                raw_content=content,
            ) from exc
