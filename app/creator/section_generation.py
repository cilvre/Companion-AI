from dataclasses import dataclass
from enum import Enum
import unicodedata

from app.creator.section_revision import (
    SectionRevision,
)


SYNTHESIZED_SECTION_STAGE_IDS = frozenset(
    {
        "basics",
        "personality",
        "conversation",
        "relationship",
        "own_life",
        "voice_presentation",
    }
)


class SectionGenerationStatus(
    str,
    Enum,
):
    ABSENT = "absent"
    SYNTHESIZING = "synthesizing"
    READY = "ready"
    STALE = "stale"
    FAILED = "failed"


def _clean_stage_id(
    value,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            "stage_id must be a string"
        )

    value = value.strip()

    if value not in (
        SYNTHESIZED_SECTION_STAGE_IDS
    ):
        raise ValueError(
            "stage_id must identify a "
            "synthesized creator section"
        )

    return value


def _clean_text(
    value,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            "generated section text "
            "must be a string"
        )

    normalized = unicodedata.normalize(
        "NFKC",
        value,
    )

    lines = [
        line.rstrip()
        for line in normalized.splitlines()
    ]

    while (
        lines
        and not lines[0].strip()
    ):
        lines.pop(0)

    while (
        lines
        and not lines[-1].strip()
    ):
        lines.pop()

    cleaned = "\n".join(
        lines
    ).strip()

    if not cleaned:
        raise ValueError(
            "generated section text "
            "cannot be blank"
        )

    return cleaned


def _clean_error(
    value,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            "generation error must be a string"
        )

    cleaned = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    if not cleaned:
        raise ValueError(
            "generation error cannot be blank"
        )

    return cleaned


@dataclass(frozen=True)
class SectionGeneration:
    """
    Generation state for one isolated creator section.

    revision_number identifies the exact confirmed section revision that
    produced, or is producing, this state. Stale content may be retained
    for presentation, but it is never authoritative.
    """

    stage_id: str
    status: SectionGenerationStatus
    revision_number: int | None = None
    text: str | None = None
    error_message: str | None = None

    def __post_init__(
        self,
    ):
        stage_id = _clean_stage_id(
            self.stage_id
        )

        try:
            status = (
                SectionGenerationStatus(
                    self.status
                )
            )
        except ValueError as exc:
            raise ValueError(
                "unsupported section "
                "generation status"
            ) from exc

        revision_number = (
            self.revision_number
        )

        if revision_number is not None:
            if (
                isinstance(
                    revision_number,
                    bool,
                )
                or not isinstance(
                    revision_number,
                    int,
                )
                or revision_number < 1
            ):
                raise ValueError(
                    "revision_number must be "
                    "a positive integer or None"
                )

        text = self.text
        error_message = (
            self.error_message
        )

        if (
            status
            is SectionGenerationStatus.ABSENT
        ):
            if (
                revision_number is not None
                or text is not None
                or error_message is not None
            ):
                raise ValueError(
                    "absent generation cannot "
                    "contain revision data"
                )

        elif (
            status
            is SectionGenerationStatus.SYNTHESIZING
        ):
            if revision_number is None:
                raise ValueError(
                    "synthesizing generation "
                    "requires revision_number"
                )

            if (
                text is not None
                or error_message is not None
            ):
                raise ValueError(
                    "synthesizing generation cannot "
                    "contain result data"
                )

        elif (
            status
            is SectionGenerationStatus.READY
        ):
            if revision_number is None:
                raise ValueError(
                    "ready generation requires "
                    "revision_number"
                )

            text = _clean_text(
                text
            )

            if error_message is not None:
                raise ValueError(
                    "ready generation cannot "
                    "contain an error"
                )

        elif (
            status
            is SectionGenerationStatus.FAILED
        ):
            if revision_number is None:
                raise ValueError(
                    "failed generation requires "
                    "revision_number"
                )

            if text is not None:
                raise ValueError(
                    "failed generation cannot "
                    "contain generated text"
                )

            error_message = (
                _clean_error(
                    error_message
                )
            )

        elif (
            status
            is SectionGenerationStatus.STALE
        ):
            if revision_number is None:
                raise ValueError(
                    "stale generation requires "
                    "revision_number"
                )

            if text is not None:
                text = _clean_text(
                    text
                )

            if error_message is not None:
                raise ValueError(
                    "stale generation cannot "
                    "contain an error"
                )

        object.__setattr__(
            self,
            "stage_id",
            stage_id,
        )

        object.__setattr__(
            self,
            "status",
            status,
        )

        object.__setattr__(
            self,
            "text",
            text,
        )

        object.__setattr__(
            self,
            "error_message",
            error_message,
        )

    @classmethod
    def absent(
        cls,
        stage_id,
    ):
        return cls(
            stage_id=stage_id,
            status=(
                SectionGenerationStatus
                .ABSENT
            ),
        )

    @property
    def authoritative(
        self,
    ):
        return (
            self.status
            is SectionGenerationStatus.READY
        )


def begin_section_generation(
    revision,
):
    if not isinstance(
        revision,
        SectionRevision,
    ):
        raise TypeError(
            "revision must be a "
            "SectionRevision"
        )

    if revision.stage_id not in (
        SYNTHESIZED_SECTION_STAGE_IDS
    ):
        raise ValueError(
            "revision does not belong to "
            "a synthesized section"
        )

    return SectionGeneration(
        stage_id=revision.stage_id,
        status=(
            SectionGenerationStatus
            .SYNTHESIZING
        ),
        revision_number=revision.number,
    )


def complete_section_generation(
    generation,
    revision,
    text,
):
    """
    Accept one model result only for the exact generation still in flight.

    This prevents a late response from an earlier revision from replacing
    newer user choices.
    """

    _require_active_generation(
        generation,
        revision,
    )

    return SectionGeneration(
        stage_id=generation.stage_id,
        status=(
            SectionGenerationStatus
            .READY
        ),
        revision_number=(
            revision.number
        ),
        text=text,
    )


def fail_section_generation(
    generation,
    revision,
    error_message,
):
    _require_active_generation(
        generation,
        revision,
    )

    return SectionGeneration(
        stage_id=generation.stage_id,
        status=(
            SectionGenerationStatus
            .FAILED
        ),
        revision_number=(
            revision.number
        ),
        error_message=error_message,
    )


def mark_section_generation_stale(
    generation,
):
    """
    Invalidate generated work after section input changes.

    Ready text is retained only so the UI may show the previous result.
    It is no longer authoritative. An in-flight or failed generation has
    no reusable generated text.
    """

    if not isinstance(
        generation,
        SectionGeneration,
    ):
        raise TypeError(
            "generation must be a "
            "SectionGeneration"
        )

    if (
        generation.status
        is SectionGenerationStatus.ABSENT
    ):
        return generation

    if (
        generation.status
        is SectionGenerationStatus.STALE
    ):
        return generation

    return SectionGeneration(
        stage_id=generation.stage_id,
        status=(
            SectionGenerationStatus
            .STALE
        ),
        revision_number=(
            generation.revision_number
        ),
        text=(
            generation.text
            if generation.status
            is SectionGenerationStatus.READY
            else None
        ),
    )


def _require_active_generation(
    generation,
    revision,
):
    if not isinstance(
        generation,
        SectionGeneration,
    ):
        raise TypeError(
            "generation must be a "
            "SectionGeneration"
        )

    if not isinstance(
        revision,
        SectionRevision,
    ):
        raise TypeError(
            "revision must be a "
            "SectionRevision"
        )

    if (
        generation.status
        is not SectionGenerationStatus
        .SYNTHESIZING
    ):
        raise ValueError(
            "section generation is not "
            "currently synthesizing"
        )

    if (
        generation.stage_id
        != revision.stage_id
        or generation.revision_number
        != revision.number
    ):
        raise ValueError(
            "generation result does not match "
            "the active section revision"
        )
