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

from app.creator.draft import (
    CompanionCreationDraft,
)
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


def _level(
    value,
):
    if not isinstance(
        value,
        PersonaLevel,
    ):
        value = PersonaLevel(
            value
        )

    return int(
        value
    )


def _list(
    values,
):
    return list(
        values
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
class PersonaSynthesisRequest:
    """
    Backend-neutral input for persona synthesis.

    Starting context and concrete speech-backend selections are
    deliberately absent. Synthesis describes the companion; it does
    not invent facts, shared history, or runtime infrastructure.
    """

    display_name: str
    persona: object
    vocal_presentation: str
    voice_qualities: tuple[str, ...]
    vocal_energy: PersonaLevel
    speaking_pace: str
    accent_notes: str | None = None
    presentation_notes: tuple[str, ...] = ()

    schema_version: int = field(
        default=2,
        init=False,
    )

    @classmethod
    def from_draft(
        cls,
        draft,
    ):
        if not isinstance(
            draft,
            CompanionCreationDraft,
        ):
            raise TypeError(
                "draft must be a CompanionCreationDraft"
            )

        presentation = draft.presentation

        return cls(
            display_name=draft.display_name,
            persona=draft.persona,
            vocal_presentation=(
                presentation.vocal_presentation
            ),
            voice_qualities=(
                presentation.voice_qualities
            ),
            vocal_energy=(
                presentation.vocal_energy
            ),
            speaking_pace=(
                presentation.speaking_pace
            ),
            accent_notes=(
                presentation.accent_notes
            ),
            presentation_notes=(
                presentation.notes
            ),
        )

    def to_payload(
        self,
    ):
        persona = self.persona

        temperament = (
            persona.temperament
        )

        conversation = (
            persona.conversation
        )

        relationship = (
            persona.relationship
        )

        inner_life = (
            persona.inner_life
        )

        return {
            "schema_version": (
                self.schema_version
            ),
            "display_name": (
                self.display_name
            ),
            "identity_summary": (
                persona.identity_summary
            ),
            "identity_notes": _list(persona.identity_notes),
            "temperament": {
                "presence_traits": _list(temperament.presence_traits),
                "warmth": _level(
                    temperament.warmth
                ),
                "emotional_expressiveness": _level(
                    temperament.emotional_expressiveness
                ),
                "confidence": _level(
                    temperament.confidence
                ),
                "assertiveness": _level(
                    temperament.assertiveness
                ),
                "curiosity": _level(
                    temperament.curiosity
                ),
                "playfulness": _level(
                    temperament.playfulness
                ),
                "optimism": _level(
                    temperament.optimism
                ),
                "patience": _level(
                    temperament.patience
                ),
                "spontaneity": _level(
                    temperament.spontaneity
                ),
                "independence": _level(
                    temperament.independence
                ),
                "traits": _list(
                    temperament.traits
                ),
                "notes": _list(
                    temperament.notes
                ),
            },
            "conversation": {
                "verbosity": _level(
                    conversation.verbosity
                ),
                "directness": _level(
                    conversation.directness
                ),
                "initiative": _level(
                    conversation.initiative
                ),
                "question_frequency": _level(
                    conversation.question_frequency
                ),
                "humor_frequency": _level(
                    conversation.humor_frequency
                ),
                "teasing": _level(
                    conversation.teasing
                ),
                "formality": _level(
                    conversation.formality
                ),
                "emotional_reflection": _level(
                    conversation.emotional_reflection
                ),
                "style_notes": _list(
                    conversation.style_notes
                ),
                "language_preferences": _list(
                    conversation.language_preferences
                ),
            },
            "relationship": {
                "closeness": _level(
                    relationship.closeness
                ),
                "affection": _level(
                    relationship.affection
                ),
                "reassurance": _level(
                    relationship.reassurance
                ),
                "challenge": _level(
                    relationship.challenge
                ),
                "autonomy": _level(
                    relationship.autonomy
                ),
                "relational_initiative": _level(
                    relationship.relational_initiative
                ),
                "guidance": _list(
                    relationship.guidance
                ),
                "boundaries": _list(
                    relationship.boundaries
                ),
            },
            "inner_life": {
                "values": _list(
                    inner_life.values
                ),
                "motivations": _list(
                    inner_life.motivations
                ),
                "interest_themes": _list(
                    inner_life.interest_themes
                ),
                "preferences": _list(
                    inner_life.preferences
                ),
                "quirks": _list(
                    inner_life.quirks
                ),
                "notes": _list(
                    inner_life.notes
                ),
            },
            "presentation": {
                "vocal_presentation": (
                    self.vocal_presentation
                ),
                "voice_qualities": _list(
                    self.voice_qualities
                ),
                "vocal_energy": _level(
                    self.vocal_energy
                ),
                "speaking_pace": (
                    self.speaking_pace
                ),
                "accent_notes": (
                    self.accent_notes
                ),
                "notes": _list(
                    self.presentation_notes
                ),
            },
        }


@dataclass(frozen=True)
class SectionSynthesisResult:
    """
    Editable prose produced for one isolated synthesis output.

    The strict parsing factories bind the result to the request that
    authorized it. Inner-life nullability is determined by whether that
    request contained any authored inner-life content.
    """

    output: SynthesisOutput
    text: str | None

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

        if (
            output
            is SynthesisOutput.INNER_LIFE
            and self.text is None
        ):
            cleaned = None
        else:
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

        if (
            request.output
            is SynthesisOutput.INNER_LIFE
        ):
            if (
                request.empty_inputs
                and result_value is not None
            ):
                raise ValueError(
                    "Empty inner-life synthesis "
                    "must return null"
                )

            if (
                not request.empty_inputs
                and result_value is None
            ):
                raise ValueError(
                    "Authored inner-life synthesis "
                    "must return text"
                )

        elif result_value is None:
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
    inner_life: str | None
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

            if (
                field_name == "inner_life"
                and value is None
            ):
                cleaned = None
            else:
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


@runtime_checkable
class PersonaSynthesisBackend(
    Protocol,
):
    """
    Replaceable backend contract for local or remote synthesis models.
    """

    def synthesize(
        self,
        request: PersonaSynthesisRequest,
    ) -> PersonaSynthesisResult:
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
        result_instruction = (
            'Return exactly this JSON object and no other text: '
            '{"inner_life":null}'
        )
    else:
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


def build_synthesis_prompt(
    request,
):
    """
    Produce the canonical model input used by every synthesis backend.

    Keeping this prompt backend-neutral gives the future benchmark
    harness a stable workload across model sizes and families.
    """

    if not isinstance(
        request,
        PersonaSynthesisRequest,
    ):
        raise TypeError(
            "request must be a PersonaSynthesisRequest"
        )

    raw_payload = request.to_payload()

    inner_life_payload = raw_payload[
        "inner_life"
    ]

    inner_life_has_content = any(
        inner_life_payload.values()
    )

    if inner_life_has_content:
        inner_life_instruction = (
            "- The inner_life domain contains "
            "user-authored content. Return inner_life "
            "as a JSON string synthesized only from "
            "those inner_life fields. Do not add "
            "values, motivations, interests, "
            "preferences, quirks, beliefs, or internal "
            "drives that are not represented there."
        )
    else:
        inner_life_instruction = (
            "- The inner_life domain contains no "
            "user-authored content. Return exactly "
            "\"inner_life\": null. Do not infer or "
            "invent inner-life content from identity, "
            "temperament, conversation style, "
            "relationship style, identity notes, or "
            "presentation."
        )

    payload = json.dumps(
        raw_payload,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )

    return f"""You are synthesizing a companion persona from structured, user-authored configuration.

Your job is to turn the supplied structure into coherent prose that preserves the specific person the user designed.

Rules:
- Preserve distinctive qualities, tensions, contradictions, and unusual combinations.
- Do not smooth the person into a generic agreeable, supportive, or helpful assistant.
- Do not invent biography, past events, shared experiences, relationship history, user facts, or current circumstances.
- Do not infer factual history from personality traits, interests, values, relationship style, or presentation preferences.
- Treat 1-to-5 numeric dimensions as degree, not quality. Translate them into natural behavioral language. Never mention scores or numeric values in the result.
- Describe tendencies rather than rigid behaviors. Avoid turning every trait into something the companion must perform in every response.
- Treat the structured input domains as source boundaries.
- Use temperament to synthesize personality, conversation to synthesize conversational style, relationship to synthesize relationship style, inner_life to synthesize inner life, and presentation to synthesize voice and presentation.
- Identity may summarize the identity summary and the overall authored design, but it must not create new factual claims.
- Do not fill a missing or empty domain by borrowing, extrapolating, or inventing content from another domain.
- Keep conversational style distinct from personality and relationship style.
- Keep relationship style distinct from evidence that any relationship event actually happened.
- Keep voice and presentation descriptions separate from personality claims.
{inner_life_instruction}
- Do not mention AI models, speech systems, configuration fields, questionnaire mechanics, or implementation details.
- Do not create memory sections, factuality rules, runtime instructions, or template markers.
- Avoid repetitive generic language. Prefer concrete behavioral descriptions grounded in the supplied structure.
- Do not add qualities merely because they would make the companion seem nicer, healthier, wiser, or more useful.
- Return JSON only. Do not use Markdown or code fences.
- Return exactly these six fields and no others:
  identity: string
  personality: string
  conversation: string
  relationship: string
  inner_life: string or null according to the inner-life rule above
  presentation: string

Structured companion configuration:
{payload}
"""
