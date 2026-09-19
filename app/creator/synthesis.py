from dataclasses import dataclass, field
from enum import Enum
import json
import unicodedata
from typing import (
    Mapping,
    Protocol,
    runtime_checkable,
)

from app.prompt_template import PROMPT_MARKERS

from app.creator.output_provenance import (
    OutputProvenance,
)
from app.creator.persona import (
    PersonaLevel,
)
from app.creator.section_ownership import (
    SynthesisOutput,
)


SYNTHESIS_RESULT_FIELDS = (
    "identity",
    "personality",
    "conversation",
    "relationship",
    "inner_life",
    "presentation",
)


RUNTIME_TEMPLATE_MARKERS = frozenset(
    PROMPT_MARKERS
)

RESERVED_TEMPLATE_MARKERS = (
    RUNTIME_TEMPLATE_MARKERS
    | frozenset(
        {
            "{{COMPANION_PENDING}}",
        }
    )
)


def _clean_result_text(
    value,
    field_name,
):
    if not isinstance(value, str):
        raise TypeError(
            f"{field_name} must be a string"
        )

    normalized = unicodedata.normalize(
        "NFKC",
        value,
    )

    lines = [
        line.rstrip()
        for line in normalized.splitlines()
    ]

    while lines and not lines[0].strip():
        lines.pop(0)

    while lines and not lines[-1].strip():
        lines.pop()

    cleaned = "\n".join(
        lines
    )

    if not cleaned.strip():
        raise ValueError(
            f"{field_name} is required"
        )

    for marker in RESERVED_TEMPLATE_MARKERS:
        if marker in cleaned:
            raise ValueError(
                f"{field_name} contains reserved "
                f"runtime marker {marker!r}"
            )

    return cleaned


def _clean_optional_result_text(
    value,
    field_name,
):
    if value is None:
        return None

    return _clean_result_text(
        value,
        field_name,
    )






def _serialize_section_value(
    value,
):
    if isinstance(
        value,
        PersonaLevel,
    ):
        return int(
            value
        )

    if isinstance(
        value,
        tuple,
    ):
        return list(
            value
        )

    return value


@dataclass(frozen=True)
class SectionSynthesisRequest:
    """
    Backend-neutral input for exactly one isolated synthesis output.

    The request is constructed from OutputProvenance, making the ownership
    boundary an information boundary: fields from unrelated persona domains
    are unavailable to the synthesis backend.
    """

    provenance: OutputProvenance

    schema_version: int = field(
        default=1,
        init=False,
    )

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.provenance,
            OutputProvenance,
        ):
            raise TypeError(
                "provenance must be an "
                "OutputProvenance"
            )

    @property
    def output(
        self,
    ):
        return self.provenance.output

    @property
    def empty_inputs(
        self,
    ):
        return self.provenance.is_empty

    def to_payload(
        self,
    ):
        inputs = {}

        bindings = sorted(
            (
                binding
                for source
                in self.provenance.sources
                for binding
                in source.bindings
            ),
            key=lambda binding: (
                binding.path
            ),
        )

        for binding in bindings:
            key = binding.path.rsplit(
                ".",
                1,
            )[-1]

            if key in inputs:
                raise RuntimeError(
                    "Synthesis input field names "
                    "are not unique within output "
                    f"{self.output.value!r}"
                )

            inputs[
                key
            ] = _serialize_section_value(
                binding.value
            )

        return {
            "schema_version": (
                self.schema_version
            ),
            "output": (
                self.output.value
            ),
            "inputs": inputs,
        }




@dataclass(frozen=True)
class SectionSynthesisResult:
    """
    Editable prose produced for one isolated synthesis output.

    The strict parsing factories bind the result to the request that
    authorized it. Every synthesized output is required to contain
    nonblank prose.
    """

    output: SynthesisOutput
    text: str

    schema_version: int = field(
        default=1,
        init=False,
    )

    def __post_init__(
        self,
    ):
        try:
            output = SynthesisOutput(
                self.output
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise ValueError(
                "unsupported synthesis output"
            ) from exc

        cleaned = _clean_result_text(
            self.text,
            output.value,
        )

        object.__setattr__(
            self,
            "output",
            output,
        )

        object.__setattr__(
            self,
            "text",
            cleaned,
        )

    @classmethod
    def from_mapping(
        cls,
        request,
        value,
    ):
        if not isinstance(
            request,
            SectionSynthesisRequest,
        ):
            raise TypeError(
                "request must be a "
                "SectionSynthesisRequest"
            )

        if not isinstance(
            value,
            Mapping,
        ):
            raise TypeError(
                "section synthesis result "
                "must be a mapping"
            )

        expected_key = (
            request.output.value
        )

        keys = set(
            value
        )

        if expected_key not in keys:
            raise ValueError(
                "Section synthesis result is "
                "missing field: "
                f"{expected_key!r}"
            )

        extra = (
            keys
            - {
                expected_key,
            }
        )

        if extra:
            field_name = sorted(
                extra
            )[0]

            raise ValueError(
                "Section synthesis result contains "
                "unknown field: "
                f"{field_name!r}"
            )

        result_value = value[
            expected_key
        ]

        if result_value is None:
            raise TypeError(
                f"{expected_key} must be a string"
            )

        return cls(
            output=request.output,
            text=result_value,
        )

    @classmethod
    def from_json(
        cls,
        request,
        value,
    ):
        if not isinstance(
            value,
            str,
        ):
            raise TypeError(
                "section synthesis JSON "
                "must be a string"
            )

        try:
            decoded = json.loads(
                value
            )
        except json.JSONDecodeError as exc:
            raise ValueError(
                "Section synthesis result is "
                "not valid JSON"
            ) from exc

        return cls.from_mapping(
            request,
            decoded,
        )

    def to_mapping(
        self,
    ):
        return {
            self.output.value: (
                self.text
            ),
        }


@dataclass(frozen=True)
class PersonaSynthesisResult:
    """
    Editable prose produced by a synthesis backend.

    Runtime mechanics, memory markers, factuality instructions, and
    starting-context facts do not belong in these fields.
    """

    identity: str
    personality: str
    conversation: str
    relationship: str
    inner_life: str
    presentation: str

    schema_version: int = field(
        default=1,
        init=False,
    )

    def __post_init__(self):
        for field_name in (
            SYNTHESIS_RESULT_FIELDS
        ):
            value = getattr(
                self,
                field_name,
            )

            cleaned = _clean_result_text(
                value,
                field_name,
            )

            object.__setattr__(
                self,
                field_name,
                cleaned,
            )

    @classmethod
    def from_mapping(
        cls,
        value,
    ):
        if not isinstance(
            value,
            Mapping,
        ):
            raise TypeError(
                "synthesis result must be a mapping"
            )

        keys = set(
            value
        )

        expected = set(
            SYNTHESIS_RESULT_FIELDS
        )

        missing = (
            expected
            - keys
        )

        if missing:
            field_name = sorted(
                missing
            )[0]

            raise ValueError(
                "Synthesis result is missing field: "
                f"{field_name!r}"
            )

        extra = (
            keys
            - expected
        )

        if extra:
            field_name = sorted(
                extra
            )[0]

            raise ValueError(
                "Synthesis result contains unknown field: "
                f"{field_name!r}"
            )

        return cls(
            **{
                field_name: value[
                    field_name
                ]
                for field_name in (
                    SYNTHESIS_RESULT_FIELDS
                )
            }
        )

    @classmethod
    def from_json(
        cls,
        value,
    ):
        if not isinstance(
            value,
            str,
        ):
            raise TypeError(
                "synthesis JSON must be a string"
            )

        try:
            decoded = json.loads(
                value
            )
        except json.JSONDecodeError as exc:
            raise ValueError(
                "Synthesis result is not valid JSON"
            ) from exc

        return cls.from_mapping(
            decoded
        )

    def to_mapping(
        self,
    ):
        return {
            field_name: getattr(
                self,
                field_name,
            )
            for field_name in (
                SYNTHESIS_RESULT_FIELDS
            )
        }


class SynthesisReadinessFailureKind(
    str,
    Enum,
):
    TRANSPORT = "transport"
    RESPONSE = "response"
    CONTRACT = "contract"


@dataclass(frozen=True)
class SynthesisReadiness:
    """
    Result of verifying that a creator synthesis backend is usable.

    Readiness requires both a working generation path and compliance with
    the creator's strict JSON response contract.
    """

    ready: bool
    requested_model: str
    reported_model: str | None
    elapsed_seconds: float
    failure_kind: (
        SynthesisReadinessFailureKind
        | None
    ) = None
    message: str | None = None
    raw_content: str | None = None

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.ready,
            bool,
        ):
            raise TypeError(
                "ready must be boolean"
            )

        if (
            not isinstance(
                self.requested_model,
                str,
            )
            or not self.requested_model.strip()
        ):
            raise ValueError(
                "requested_model is required"
            )

        if (
            isinstance(
                self.elapsed_seconds,
                bool,
            )
            or not isinstance(
                self.elapsed_seconds,
                (int, float),
            )
            or self.elapsed_seconds < 0
        ):
            raise ValueError(
                "elapsed_seconds must be "
                "non-negative"
            )

        if self.ready:
            if (
                self.failure_kind is not None
                or self.message is not None
                or self.raw_content is not None
            ):
                raise ValueError(
                    "ready synthesis result cannot "
                    "contain failure information"
                )
        else:
            if not isinstance(
                self.failure_kind,
                SynthesisReadinessFailureKind,
            ):
                raise ValueError(
                    "failed synthesis readiness requires "
                    "a failure kind"
                )

            if (
                not isinstance(
                    self.message,
                    str,
                )
                or not self.message.strip()
            ):
                raise ValueError(
                    "failed synthesis readiness requires "
                    "a message"
                )


@runtime_checkable
class SynthesisReadinessBackend(
    Protocol,
):
    def check_readiness(
        self,
    ) -> SynthesisReadiness:
        ...


@runtime_checkable
class SectionSynthesisBackend(
    Protocol,
):
    """
    Replaceable backend contract for one isolated synthesis output.
    """

    def synthesize_section(
        self,
        request: SectionSynthesisRequest,
    ) -> SectionSynthesisResult:
        ...




def build_section_synthesis_prompt(
    request,
):
    """
    Produce canonical model input for exactly one synthesis output.

    The structured payload contains only fields authorized for that output.
    No final model merge is performed.
    """

    if not isinstance(
        request,
        SectionSynthesisRequest,
    ):
        raise TypeError(
            "request must be a "
            "SectionSynthesisRequest"
        )

    output = request.output

    if (
        output
        is SynthesisOutput.IDENTITY
    ):
        domain_instruction = (
            "Synthesize only the companion's identity description. "
            "Preserve the authored identity concept and central identity "
            "details. Do not invent biography, events, history, or facts."
        )

    elif (
        output
        is SynthesisOutput.PERSONALITY
    ):
        domain_instruction = (
            "Synthesize only personality and temperament. Preserve "
            "distinctive combinations, tensions, contradictions, and "
            "degree differences without turning tendencies into rigid rules."
        )

    elif (
        output
        is SynthesisOutput.CONVERSATION
    ):
        domain_instruction = (
            "Synthesize only conversational style and tendencies. "
            "Do not turn conversational preferences into broader "
            "personality or relationship claims."
        )

    elif (
        output
        is SynthesisOutput.RELATIONSHIP
    ):
        domain_instruction = (
            "Synthesize only relationship style, boundaries, and "
            "relational tendencies. These are guidance, not evidence "
            "that any relationship event or shared history occurred."
        )

    elif (
        output
        is SynthesisOutput.INNER_LIFE
    ):
        domain_instruction = (
            "Synthesize only the explicitly authored inner life. "
            "Do not invent values, motivations, interests, preferences, "
            "quirks, beliefs, biography, or internal drives."
        )

    elif (
        output
        is SynthesisOutput.PRESENTATION
    ):
        domain_instruction = (
            "Synthesize only voice and presentation qualities. "
            "Do not infer personality from vocal presentation, and do "
            "not mention speech backends, provider names, or voice IDs."
        )

    else:
        raise RuntimeError(
            "Unhandled synthesis output"
        )

    if (
        output
        is SynthesisOutput.INNER_LIFE
        and request.empty_inputs
    ):
        raise ValueError(
            "inner_life synthesis requires authored inputs"
        )

    result_instruction = (
        "Return JSON only, with exactly one field named "
        f"{output.value!r}. Its value must be one nonblank "
        "string containing the synthesized prose."
    )

    payload = json.dumps(
        request.to_payload(),
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )

    return f"""You are synthesizing one isolated domain of a companion persona from structured, user-authored configuration.

{domain_instruction}

Rules:
- Use only the supplied structured inputs. Information from every other persona domain is intentionally unavailable.
- Do not invent biography, past events, shared experiences, user facts, current circumstances, or factual history.
- Treat 1-to-5 numeric dimensions as degree, not quality. Translate them into natural behavioral language and never mention scores or numeric values.
- Preserve distinctive qualities and unusual combinations rather than smoothing them into a generic agreeable or helpful assistant.
- Describe tendencies rather than rigid behavior that must appear in every response.
- Do not add qualities merely because they would make the companion seem nicer, healthier, wiser, or more useful.
- Do not mention configuration fields, questionnaire mechanics, AI models, speech systems, runtime instructions, or template markers.
- Do not create memory sections or factuality rules.
- Do not use Markdown or code fences.
- {result_instruction}

Authorized structured input:
{payload}
"""
