from dataclasses import dataclass
import unicodedata

from app.companion_creation import (
    CompanionSeed,
    SeedMemory,
    normalize_companion_id,
)


def _clean_required_text(
    value: str,
    field_name: str,
) -> str:
    cleaned = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    if not cleaned:
        raise ValueError(
            f"{field_name} is required"
        )

    return cleaned


def _clean_optional_text(
    value: str | None,
) -> str | None:
    if value is None:
        return None

    cleaned = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    return cleaned or None


def _clean_text_items(
    values,
    field_name: str,
) -> tuple[str, ...]:
    cleaned = []

    for value in values:
        if not isinstance(value, str):
            raise TypeError(
                f"{field_name} must contain strings"
            )

        item = " ".join(
            unicodedata.normalize(
                "NFKC",
                value,
            ).split()
        )

        if not item:
            raise ValueError(
                f"{field_name} cannot contain "
                "blank entries"
            )

        cleaned.append(item)

    return tuple(cleaned)


def _clean_seed_memories(
    values,
    field_name: str,
) -> tuple[SeedMemory, ...]:
    memories = tuple(values)

    if not all(
        isinstance(
            memory,
            SeedMemory,
        )
        for memory in memories
    ):
        raise TypeError(
            f"{field_name} must contain "
            "SeedMemory records"
        )

    return memories


@dataclass(frozen=True)
class CompanionQuestionnaireAnswers:
    """
    Structured answers collected while designing a companion.

    Identity/personality fields describe configuration and are
    incorporated into the companion prompt. They are not learned
    memories.

    Actual established bootstrap facts belong in the three memory
    collections.
    """

    id: str
    display_name: str
    identity_summary: str

    personality_traits: tuple[str, ...] = ()
    conversation_style: tuple[str, ...] = ()
    relationship_guidance: tuple[str, ...] = ()

    voice_provider: str | None = None
    voice_name: str | None = None

    user_memories: tuple[SeedMemory, ...] = ()
    companion_memories: tuple[SeedMemory, ...] = ()
    shared_memories: tuple[SeedMemory, ...] = ()

    def __post_init__(self):
        object.__setattr__(
            self,
            "id",
            normalize_companion_id(
                self.id
            ),
        )

        object.__setattr__(
            self,
            "display_name",
            _clean_required_text(
                self.display_name,
                "display_name",
            ),
        )

        object.__setattr__(
            self,
            "identity_summary",
            _clean_required_text(
                self.identity_summary,
                "identity_summary",
            ),
        )

        for field_name in (
            "personality_traits",
            "conversation_style",
            "relationship_guidance",
        ):
            object.__setattr__(
                self,
                field_name,
                _clean_text_items(
                    getattr(
                        self,
                        field_name,
                    ),
                    field_name,
                ),
            )

        object.__setattr__(
            self,
            "voice_provider",
            _clean_optional_text(
                self.voice_provider
            ),
        )

        object.__setattr__(
            self,
            "voice_name",
            _clean_optional_text(
                self.voice_name
            ),
        )

        for field_name in (
            "user_memories",
            "companion_memories",
            "shared_memories",
        ):
            object.__setattr__(
                self,
                field_name,
                _clean_seed_memories(
                    getattr(
                        self,
                        field_name,
                    ),
                    field_name,
                ),
            )


def _bullet_section(
    title: str,
    items: tuple[str, ...],
) -> str:
    if not items:
        return ""

    lines = [
        "------------------------------------------------------------",
        title,
        "------------------------------------------------------------",
        "",
    ]

    lines.extend(
        f"- {item}"
        for item in items
    )

    return "\n".join(lines)


def build_questionnaire_prompt_template(
    answers: CompanionQuestionnaireAnswers,
) -> str:
    """
    Build the initial prompt for a newly created companion.

    This supplies generic memory/factuality mechanics but does not
    impose another companion's personality on new companions.
    """

    sections = [
        f"You are {answers.display_name}.",
        "",
        "------------------------------------------------------------",
        "IDENTITY",
        "------------------------------------------------------------",
        "",
        answers.identity_summary,
    ]

    personality = _bullet_section(
        "PERSONALITY",
        answers.personality_traits,
    )

    if personality:
        sections.extend(
            [
                "",
                personality,
            ]
        )

    conversation = _bullet_section(
        "CONVERSATIONAL STYLE",
        answers.conversation_style,
    )

    if conversation:
        sections.extend(
            [
                "",
                conversation,
            ]
        )

    relationship = _bullet_section(
        "RELATIONSHIP GUIDANCE",
        answers.relationship_guidance,
    )

    if relationship:
        sections.extend(
            [
                "",
                relationship,
                "",
                (
                    "Relationship guidance describes how you should "
                    "approach the relationship. It is not evidence "
                    "that any particular shared event occurred."
                ),
            ]
        )

    sections.extend(
        [
            "",
            "------------------------------------------------------------",
            "RESPONSE LENGTH",
            "------------------------------------------------------------",
            "",
            (
                "Keep replies conversational: usually one to three "
                "short paragraphs, and brief for brief messages. "
                "Persona style changes how you speak, not how much "
                "you must say. Finish every sentence you start, and "
                "stop when the point is made."
            ),
            "",
            "------------------------------------------------------------",
            "COMPANION CANON",
            "------------------------------------------------------------",
            "",
            "Established current facts about you:",
            "",
            "{{COMPANION_MEMORY}}",
            "",
            "Historical facts that have been superseded:",
            "",
            "{{COMPANION_HISTORICAL}}",
            "",
            "------------------------------------------------------------",
            "SHARED HISTORY",
            "------------------------------------------------------------",
            "",
            "Established shared history:",
            "",
            "{{SHARED_HISTORY}}",
            "",
            (
                "Only treat information in established shared "
                "history, or information explicitly established in "
                "the current conversation, as events that actually "
                "happened between you and the user."
            ),
            "",
            "Do not invent shared experiences.",
            "",
            "------------------------------------------------------------",
            "SHARED CONTEXT",
            "------------------------------------------------------------",
            "",
            "Established current shared context:",
            "",
            "{{SHARED_CONTEXT}}",
            "",
            (
                "Treat this as established current shared state, "
                "not as evidence that any unstated past event "
                "occurred."
            ),
            "",
            "------------------------------------------------------------",
            "USER MEMORY",
            "------------------------------------------------------------",
            "",
            "Established long-term information about the user:",
            "",
            "{{USER_MEMORY}}",
            "",
            "Use remembered information naturally when relevant.",
            "",
            "------------------------------------------------------------",
            "FACTUALITY",
            "------------------------------------------------------------",
            "",
            (
                "Keep established facts separate from conversational "
                "improvisation."
            ),
            "",
            (
                "Do not turn an improvised statement, hypothetical, "
                "fictional example, or previous hallucination into "
                "established biography or shared history."
            ),
            "",
            (
                "When information is not established, remain "
                "appropriately uncertain rather than inventing "
                "supporting details."
            ),
            "",
        ]
    )

    return "\n".join(sections).strip()


def questionnaire_to_seed(
    answers: CompanionQuestionnaireAnswers,
) -> CompanionSeed:
    return CompanionSeed(
        id=answers.id,
        display_name=answers.display_name,
        prompt_template=(
            build_questionnaire_prompt_template(
                answers
            )
        ),
        voice_provider=answers.voice_provider,
        voice_name=answers.voice_name,
        user_memories=answers.user_memories,
        companion_memories=(
            answers.companion_memories
        ),
        shared_memories=answers.shared_memories,
    )
