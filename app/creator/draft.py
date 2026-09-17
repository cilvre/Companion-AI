from dataclasses import dataclass, field
import unicodedata

from app.creator.persona import (
    PersonaBlueprint,
    PersonaLevel,
)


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


def _clean_optional_text(
    value,
    field_name,
):
    if value is None:
        return None

    if not isinstance(value, str):
        raise TypeError(
            f"{field_name} must be a string or None"
        )

    cleaned = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    return cleaned or None


def _clean_text_tuple(
    values,
    field_name,
):
    try:
        values = tuple(values)
    except TypeError as exc:
        raise TypeError(
            f"{field_name} must be an iterable of strings"
        ) from exc

    cleaned = []
    seen = set()

    for value in values:
        if not isinstance(value, str):
            raise TypeError(
                f"{field_name} must contain strings"
            )

        normalized = " ".join(
            unicodedata.normalize(
                "NFKC",
                value,
            ).split()
        )

        if not normalized:
            raise ValueError(
                f"{field_name} cannot contain blank entries"
            )

        if normalized in seen:
            continue

        seen.add(
            normalized
        )

        cleaned.append(
            normalized
        )

    return tuple(
        cleaned
    )


@dataclass(frozen=True)
class PresentationBlueprint:
    """
    Desired vocal and presentation character.

    This deliberately does not require a concrete TTS voice. The
    creator can describe how a companion should sound before the UI
    discovers and previews voices actually available on the system.
    """

    vocal_presentation: str
    voice_qualities: tuple[str, ...]
    vocal_energy: PersonaLevel
    speaking_pace: str

    accent_notes: str | None = None
    notes: tuple[str, ...] = ()

    voice_provider: str | None = None
    voice_name: str | None = None

    def __post_init__(self):
        object.__setattr__(
            self,
            "vocal_presentation",
            _clean_required_text(
                self.vocal_presentation,
                "vocal_presentation",
            ),
        )

        object.__setattr__(
            self,
            "voice_qualities",
            _clean_text_tuple(
                self.voice_qualities,
                "voice_qualities",
            ),
        )

        if not self.voice_qualities:
            raise ValueError(
                "voice_qualities requires at least one entry"
            )

        try:
            vocal_energy = PersonaLevel(
                self.vocal_energy
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise ValueError(
                "vocal_energy must be a PersonaLevel"
            ) from exc

        object.__setattr__(
            self,
            "vocal_energy",
            vocal_energy,
        )

        object.__setattr__(
            self,
            "speaking_pace",
            _clean_required_text(
                self.speaking_pace,
                "speaking_pace",
            ),
        )

        object.__setattr__(
            self,
            "accent_notes",
            _clean_optional_text(
                self.accent_notes,
                "accent_notes",
            ),
        )

        object.__setattr__(
            self,
            "notes",
            _clean_text_tuple(
                self.notes,
                "notes",
            ),
        )

        object.__setattr__(
            self,
            "voice_provider",
            _clean_optional_text(
                self.voice_provider,
                "voice_provider",
            ),
        )

        object.__setattr__(
            self,
            "voice_name",
            _clean_optional_text(
                self.voice_name,
                "voice_name",
            ),
        )


@dataclass(frozen=True)
class StartingContextBlueprint:
    """
    Explicit facts and shared state that are already established when
    the companion's first runtime conversation begins.

    These fields are separate because they eventually map to different
    memory/canon domains.
    """

    relationship_state: str

    user_facts: tuple[str, ...] = ()
    companion_facts: tuple[str, ...] = ()
    shared_history: tuple[str, ...] = ()
    shared_context: tuple[str, ...] = ()

    def __post_init__(self):
        object.__setattr__(
            self,
            "relationship_state",
            _clean_required_text(
                self.relationship_state,
                "relationship_state",
            ),
        )

        for field_name in (
            "user_facts",
            "companion_facts",
            "shared_history",
            "shared_context",
        ):
            object.__setattr__(
                self,
                field_name,
                _clean_text_tuple(
                    getattr(
                        self,
                        field_name,
                    ),
                    field_name,
                ),
            )


@dataclass(frozen=True)
class CompanionCreationDraft:
    """
    Structured result of the questionnaire and synthesis stages.

    This is still pre-persistence. create_companion() remains the
    authoritative boundary that writes an actual companion.
    """

    display_name: str
    persona: PersonaBlueprint
    presentation: PresentationBlueprint
    context: StartingContextBlueprint

    schema_version: int = field(
        default=1,
        init=False,
    )

    def __post_init__(self):
        object.__setattr__(
            self,
            "display_name",
            _clean_required_text(
                self.display_name,
                "display_name",
            ),
        )

        if not isinstance(
            self.persona,
            PersonaBlueprint,
        ):
            raise TypeError(
                "persona must be a PersonaBlueprint"
            )

        if not isinstance(
            self.presentation,
            PresentationBlueprint,
        ):
            raise TypeError(
                "presentation must be a "
                "PresentationBlueprint"
            )

        if not isinstance(
            self.context,
            StartingContextBlueprint,
        ):
            raise TypeError(
                "context must be a "
                "StartingContextBlueprint"
            )
