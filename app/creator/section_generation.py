from dataclasses import dataclass
from enum import Enum
import unicodedata

from app.creator.output_provenance import (
    OutputProvenance,
)
from app.creator.section_ownership import (
    SynthesisOutput,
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


def _clean_output(
    value,
):
    try:
        return SynthesisOutput(
            value
        )
    except (
        TypeError,
        ValueError,
    ) as exc:
        raise ValueError(
            "unsupported synthesis output"
        ) from exc


def _clean_attempt_number(
    value,
    *,
    allow_zero,
):
    if (
        isinstance(
            value,
            bool,
        )
        or not isinstance(
            value,
            int,
        )
    ):
        raise ValueError(
            "attempt_number must be "
            "an integer"
        )

    minimum = (
        0
        if allow_zero
        else 1
    )

    if value < minimum:
        raise ValueError(
            "attempt_number is outside "
            "the valid range"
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
        for line
        in normalized.splitlines()
    ]

    while (
        lines
        and not lines[0].strip()
    ):
        lines.pop(
            0
        )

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
            "generation error must "
            "be a string"
        )

    cleaned = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    if not cleaned:
        raise ValueError(
            "generation error cannot "
            "be blank"
        )

    return cleaned


@dataclass(
    frozen=True,
)
class SectionGeneration:
    """
    Lifecycle state for one synthesized persona output.

    provenance records the semantic inputs that authorized the current
    attempt or result. attempt_number prevents an older request from
    becoming authoritative after a retry or replacement attempt.
    """

    output: SynthesisOutput
    status: SectionGenerationStatus
    attempt_number: int = 0
    provenance: OutputProvenance | None = None
    text: str | None = None
    error_message: str | None = None

    def __post_init__(
        self,
    ):
        output = _clean_output(
            self.output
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

        attempt_number = (
            _clean_attempt_number(
                self.attempt_number,
                allow_zero=(
                    status
                    is SectionGenerationStatus
                    .ABSENT
                ),
            )
        )

        provenance = (
            self.provenance
        )

        if provenance is not None:
            if not isinstance(
                provenance,
                OutputProvenance,
            ):
                raise TypeError(
                    "provenance must be an "
                    "OutputProvenance or None"
                )

            if (
                provenance.output
                is not output
            ):
                raise ValueError(
                    "generation provenance belongs "
                    "to a different synthesis output"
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
                attempt_number != 0
                or provenance is not None
                or text is not None
                or error_message is not None
            ):
                raise ValueError(
                    "absent generation cannot "
                    "contain attempt or result data"
                )

        else:
            if attempt_number < 1:
                raise ValueError(
                    "non-absent generation requires "
                    "a positive attempt_number"
                )

            if provenance is None:
                raise ValueError(
                    "non-absent generation requires "
                    "provenance"
                )

        if (
            status
            is SectionGenerationStatus
            .SYNTHESIZING
        ):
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
            if error_message is not None:
                raise ValueError(
                    "ready generation cannot "
                    "contain an error"
                )

            if text is None:
                if (
                    output
                    is not SynthesisOutput
                    .INNER_LIFE
                ):
                    raise ValueError(
                        "only inner_life may have "
                        "an intentionally absent "
                        "ready result"
                    )

                if not provenance.is_empty:
                    raise ValueError(
                        "inner_life may be ready "
                        "without text only when its "
                        "semantic inputs are empty"
                    )

            else:
                text = _clean_text(
                    text
                )

        elif (
            status
            is SectionGenerationStatus.FAILED
        ):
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
            "output",
            output,
        )

        object.__setattr__(
            self,
            "status",
            status,
        )

        object.__setattr__(
            self,
            "attempt_number",
            attempt_number,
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
        output,
    ):
        return cls(
            output=output,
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

    def is_current(
        self,
        provenance,
    ):
        if not isinstance(
            provenance,
            OutputProvenance,
        ):
            raise TypeError(
                "provenance must be an "
                "OutputProvenance"
            )

        if (
            provenance.output
            is not self.output
        ):
            raise ValueError(
                "current provenance belongs "
                "to a different synthesis output"
            )

        return (
            self.authoritative
            and self.provenance is not None
            and self.provenance.same_inputs(
                provenance
            )
        )


@dataclass(
    frozen=True,
)
class SectionGenerationAttempt:
    """
    Immutable identity carried by one synthesis request.
    """

    output: SynthesisOutput
    attempt_number: int
    provenance: OutputProvenance

    def __post_init__(
        self,
    ):
        output = _clean_output(
            self.output
        )

        attempt_number = (
            _clean_attempt_number(
                self.attempt_number,
                allow_zero=False,
            )
        )

        if not isinstance(
            self.provenance,
            OutputProvenance,
        ):
            raise TypeError(
                "provenance must be an "
                "OutputProvenance"
            )

        if (
            self.provenance.output
            is not output
        ):
            raise ValueError(
                "attempt provenance belongs "
                "to a different synthesis output"
            )

        object.__setattr__(
            self,
            "output",
            output,
        )

        object.__setattr__(
            self,
            "attempt_number",
            attempt_number,
        )


@dataclass(
    frozen=True,
)
class SectionGenerationStart:
    generation: SectionGeneration
    attempt: SectionGenerationAttempt

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.generation,
            SectionGeneration,
        ):
            raise TypeError(
                "generation must be a "
                "SectionGeneration"
            )

        if not isinstance(
            self.attempt,
            SectionGenerationAttempt,
        ):
            raise TypeError(
                "attempt must be a "
                "SectionGenerationAttempt"
            )

        if (
            self.generation.status
            is not SectionGenerationStatus
            .SYNTHESIZING
        ):
            raise ValueError(
                "generation start must contain "
                "a synthesizing generation"
            )

        if (
            self.generation.output
            is not self.attempt.output
            or self.generation.attempt_number
            != self.attempt.attempt_number
            or self.generation.provenance
            != self.attempt.provenance
        ):
            raise ValueError(
                "generation and attempt do not match"
            )


def begin_section_generation(
    generation,
    provenance,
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
        provenance,
        OutputProvenance,
    ):
        raise TypeError(
            "provenance must be an "
            "OutputProvenance"
        )

    if (
        generation.output
        is not provenance.output
    ):
        raise ValueError(
            "generation and provenance belong "
            "to different synthesis outputs"
        )

    attempt_number = (
        generation.attempt_number
        + 1
    )

    next_generation = SectionGeneration(
        output=generation.output,
        status=(
            SectionGenerationStatus
            .SYNTHESIZING
        ),
        attempt_number=attempt_number,
        provenance=provenance,
    )

    attempt = SectionGenerationAttempt(
        output=generation.output,
        attempt_number=attempt_number,
        provenance=provenance,
    )

    return SectionGenerationStart(
        generation=next_generation,
        attempt=attempt,
    )


def complete_section_generation(
    generation,
    attempt,
    current_provenance,
    text,
):
    _require_active_generation(
        generation,
        attempt,
        current_provenance,
    )

    return SectionGeneration(
        output=generation.output,
        status=(
            SectionGenerationStatus.READY
        ),
        attempt_number=(
            generation.attempt_number
        ),
        provenance=(
            generation.provenance
        ),
        text=text,
    )


def fail_section_generation(
    generation,
    attempt,
    current_provenance,
    error_message,
):
    _require_active_generation(
        generation,
        attempt,
        current_provenance,
    )

    return SectionGeneration(
        output=generation.output,
        status=(
            SectionGenerationStatus.FAILED
        ),
        attempt_number=(
            generation.attempt_number
        ),
        provenance=(
            generation.provenance
        ),
        error_message=error_message,
    )


def mark_section_generation_stale(
    generation,
):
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
        output=generation.output,
        status=(
            SectionGenerationStatus.STALE
        ),
        attempt_number=(
            generation.attempt_number
        ),
        provenance=(
            generation.provenance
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
    attempt,
    current_provenance,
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
        attempt,
        SectionGenerationAttempt,
    ):
        raise TypeError(
            "attempt must be a "
            "SectionGenerationAttempt"
        )

    if not isinstance(
        current_provenance,
        OutputProvenance,
    ):
        raise TypeError(
            "current_provenance must be an "
            "OutputProvenance"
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
        attempt.output
        is not generation.output
        or current_provenance.output
        is not generation.output
    ):
        raise ValueError(
            "generation result belongs to "
            "a different synthesis output"
        )

    if (
        attempt.attempt_number
        != generation.attempt_number
    ):
        raise ValueError(
            "generation result belongs to "
            "a superseded attempt"
        )

    if (
        attempt.provenance
        != generation.provenance
    ):
        raise ValueError(
            "generation attempt provenance "
            "does not match active state"
        )

    if not generation.provenance.same_inputs(
        current_provenance
    ):
        raise ValueError(
            "generation inputs are no "
            "longer current"
        )
