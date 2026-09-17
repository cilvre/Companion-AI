from dataclasses import dataclass, field
from enum import IntEnum
import unicodedata


class PersonaLevel(IntEnum):
    """
    Five-point intensity scale used by persona dimensions.

    The scale describes degree, not quality. A low value is not worse
    than a high value; it simply produces a different personality.
    """

    VERY_LOW = 1
    LOW = 2
    BALANCED = 3
    HIGH = 4
    VERY_HIGH = 5


def _clean_required_text(
    value,
    field_name,
):
    if not isinstance(value, str):
        raise TypeError(
            f"{field_name} must be a string"
        )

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


def _clean_text_items(
    values,
    field_name,
):
    if isinstance(values, str):
        raise TypeError(
            f"{field_name} must be a collection "
            "of strings"
        )

    try:
        items = tuple(values)
    except TypeError as exc:
        raise TypeError(
            f"{field_name} must be a collection "
            "of strings"
        ) from exc

    cleaned = []

    for value in items:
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


def _coerce_level(
    value,
    field_name,
):
    if isinstance(value, PersonaLevel):
        return value

    if (
        isinstance(value, bool)
        or not isinstance(value, int)
    ):
        raise TypeError(
            f"{field_name} must be a PersonaLevel "
            "or integer from 1 through 5"
        )

    try:
        return PersonaLevel(value)
    except ValueError as exc:
        raise ValueError(
            f"{field_name} must be between 1 and 5"
        ) from exc


@dataclass(frozen=True)
class TemperamentProfile:
    """
    Core emotional and personality tendencies.

    These are deliberately independent dimensions. For example, a
    companion can be warm but reserved, confident but gentle, or
    playful while still being patient and thoughtful.
    """

    warmth: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    emotional_expressiveness: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    confidence: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    assertiveness: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    curiosity: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    playfulness: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    optimism: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    patience: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    spontaneity: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    independence: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    presence_traits: tuple[str, ...] = ()
    traits: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def __post_init__(self):
        for field_name in (
            "warmth",
            "emotional_expressiveness",
            "confidence",
            "assertiveness",
            "curiosity",
            "playfulness",
            "optimism",
            "patience",
            "spontaneity",
            "independence",
        ):
            object.__setattr__(
                self,
                field_name,
                _coerce_level(
                    getattr(self, field_name),
                    field_name,
                ),
            )

        for field_name in (
            "presence_traits",
            "traits",
            "notes",
        ):
            object.__setattr__(
                self,
                field_name,
                _clean_text_items(
                    getattr(self, field_name),
                    field_name,
                ),
            )


@dataclass(frozen=True)
class ConversationProfile:
    """
    How the companion tends to communicate.

    These dimensions describe conversational behavior, not factual
    knowledge or relationship history.
    """

    verbosity: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    directness: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    initiative: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    question_frequency: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    humor_frequency: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    teasing: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    formality: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    emotional_reflection: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    style_notes: tuple[str, ...] = ()
    language_preferences: tuple[str, ...] = ()

    def __post_init__(self):
        for field_name in (
            "verbosity",
            "directness",
            "initiative",
            "question_frequency",
            "humor_frequency",
            "teasing",
            "formality",
            "emotional_reflection",
        ):
            object.__setattr__(
                self,
                field_name,
                _coerce_level(
                    getattr(self, field_name),
                    field_name,
                ),
            )

        for field_name in (
            "style_notes",
            "language_preferences",
        ):
            object.__setattr__(
                self,
                field_name,
                _clean_text_items(
                    getattr(self, field_name),
                    field_name,
                ),
            )


@dataclass(frozen=True)
class RelationshipProfile:
    """
    How the companion approaches closeness and interaction with the
    user.

    This is relationship guidance, not evidence that any relationship
    milestone or shared event has already occurred.
    """

    closeness: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    affection: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    reassurance: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    challenge: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    autonomy: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    relational_initiative: PersonaLevel | int = (
        PersonaLevel.BALANCED
    )

    guidance: tuple[str, ...] = ()
    boundaries: tuple[str, ...] = ()

    def __post_init__(self):
        for field_name in (
            "closeness",
            "affection",
            "reassurance",
            "challenge",
            "autonomy",
            "relational_initiative",
        ):
            object.__setattr__(
                self,
                field_name,
                _coerce_level(
                    getattr(self, field_name),
                    field_name,
                ),
            )

        for field_name in (
            "guidance",
            "boundaries",
        ):
            object.__setattr__(
                self,
                field_name,
                _clean_text_items(
                    getattr(self, field_name),
                    field_name,
                ),
            )


@dataclass(frozen=True)
class InnerLifeProfile:
    """
    Design-level interests, values, motivations, tastes, and quirks.

    Concrete biography, past events, and other established factual
    claims do not belong here. Those should become explicit companion
    canon during the starting-context stage.
    """

    values: tuple[str, ...] = ()
    motivations: tuple[str, ...] = ()
    interest_themes: tuple[str, ...] = ()
    preferences: tuple[str, ...] = ()
    quirks: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def __post_init__(self):
        for field_name in (
            "values",
            "motivations",
            "interest_themes",
            "preferences",
            "quirks",
            "notes",
        ):
            object.__setattr__(
                self,
                field_name,
                _clean_text_items(
                    getattr(self, field_name),
                    field_name,
                ),
            )


@dataclass(frozen=True)
class PersonaBlueprint:
    """
    Structured description of a companion persona.

    This model intentionally contains no user-memory, companion-memory,
    or shared-history collections. It describes identity and behavior.
    Established facts are handled separately by the creation context.
    """

    identity_summary: str

    temperament: TemperamentProfile = field(
        default_factory=TemperamentProfile
    )

    conversation: ConversationProfile = field(
        default_factory=ConversationProfile
    )

    relationship: RelationshipProfile = field(
        default_factory=RelationshipProfile
    )

    inner_life: InnerLifeProfile = field(
        default_factory=InnerLifeProfile
    )

    identity_notes: tuple[str, ...] = ()

    schema_version: int = field(
        default=1,
        init=False,
    )

    def __post_init__(self):
        object.__setattr__(
            self,
            "identity_summary",
            _clean_required_text(
                self.identity_summary,
                "identity_summary",
            ),
        )

        expected_types = {
            "temperament": TemperamentProfile,
            "conversation": ConversationProfile,
            "relationship": RelationshipProfile,
            "inner_life": InnerLifeProfile,
        }

        for field_name, expected_type in (
            expected_types.items()
        ):
            if not isinstance(
                getattr(self, field_name),
                expected_type,
            ):
                raise TypeError(
                    f"{field_name} must be "
                    f"{expected_type.__name__}"
                )

        object.__setattr__(
            self,
            "identity_notes",
            _clean_text_items(
                self.identity_notes,
                "identity_notes",
            ),
        )
