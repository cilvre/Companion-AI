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
from app.creator.persona import (
    PersonaLevel,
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
