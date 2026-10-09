from collections.abc import Mapping
from dataclasses import dataclass
from datetime import (
    datetime,
    timezone,
)
import math
import unicodedata
from uuid import UUID

from app.creator.flow import (
    DEFAULT_CREATION_STAGES,
    QUESTIONNAIRE_STAGE_IDS,
)
from app.creator.output_provenance import (
    OutputProvenance,
    SemanticBinding,
    StageInputProjection,
)
from app.creator.persona import (
    PersonaLevel,
)
from app.creator.review import (
    CompanionCreationReview,
)
from app.creator.section_generation import (
    SectionGeneration,
    SectionGenerationStatus,
    mark_section_generation_stale,
)
from app.creator.section_ownership import (
    SynthesisOutput,
)
from app.creator.section_revision import (
    SectionInputSnapshot,
    SectionRevision,
)
from app.creator.section_synthesis import (
    SectionSynthesisState,
)
from app.creator.session import (
    CreationSession,
    CreationSessionSnapshot,
)
from app.creator.synthesis import (
    PersonaSynthesisResult,
)
from app.creator.ready_greeting_state import (
    CreatorReadyGreetingState,
)
from app.creator.voice_selection import (
    ClonedVoiceSelection,
    DeferredVoiceSelection,
    ExistingVoiceSelection,
    VoiceCloneSample,
    VoiceSelection,
)
from app.creator.voice_delivery import (
    CreatorVoiceDeliveryState,
    mark_voice_delivery_interrupted,
)
from app.creator.voice_identity import (
    CanonicalVoiceIdentity,
)
from app.creator.voice_resolution import (
    CreatorVoiceSetupResolution,
)
from app.creator.voice_workspace import (
    CreatorVoiceSetupWorkspace,
)


CREATOR_DRAFT_SCHEMA_VERSION = 3

_STAGE_IDS = tuple(
    stage.id
    for stage in DEFAULT_CREATION_STAGES
)

_STAGE_INDEX = {
    stage_id: index
    for index, stage_id
    in enumerate(_STAGE_IDS)
}

_QUESTIONNAIRE_STAGE_ORDER = tuple(
    stage_id
    for stage_id in _STAGE_IDS
    if stage_id in QUESTIONNAIRE_STAGE_IDS
)


def _require_exact_keys(
    value,
    expected,
    *,
    label,
):
    if not isinstance(
        value,
        Mapping,
    ):
        raise TypeError(
            f"{label} must be an object"
        )

    expected = set(
        expected
    )

    actual = set(
        value
    )

    missing = expected - actual

    if missing:
        field_name = sorted(
            missing
        )[0]

        raise ValueError(
            f"{label} is missing field: "
            f"{field_name!r}"
        )

    extra = actual - expected

    if extra:
        field_name = sorted(
            extra
        )[0]

        raise ValueError(
            f"{label} contains unknown field: "
            f"{field_name!r}"
        )


def _clean_nonempty_text(
    value,
    *,
    label,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{label} must be a string"
        )

    cleaned = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    if not cleaned:
        raise ValueError(
            f"{label} is required"
        )

    return cleaned


def _clean_question_id(
    value,
):
    return _clean_nonempty_text(
        value,
        label="question id",
    )


def _clean_answer_value(
    value,
):
    if isinstance(
        value,
        bool,
    ):
        raise TypeError(
            "boolean creator answers "
            "are not supported"
        )

    if isinstance(
        value,
        (str, int),
    ):
        return value

    if isinstance(
        value,
        (tuple, list),
    ):
        values = tuple(
            value
        )

        if not values:
            raise ValueError(
                "multi-choice creator answers "
                "cannot be empty"
            )

        if not all(
            isinstance(
                item,
                str,
            )
            for item in values
        ):
            raise TypeError(
                "multi-choice creator answers "
                "must contain strings"
            )

        if len(
            values
        ) != len(
            set(
                values
            )
        ):
            raise ValueError(
                "multi-choice creator answers "
                "must not contain duplicates"
            )

        return values

    raise TypeError(
        "unsupported creator answer type"
    )


def _answer_to_json(
    value,
):
    if isinstance(
        value,
        tuple,
    ):
        return list(
            value
        )

    return value


def _clean_datetime(
    value,
    *,
    label,
):
    if not isinstance(
        value,
        datetime,
    ):
        raise TypeError(
            f"{label} must be a datetime"
        )

    if (
        value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError(
            f"{label} must be timezone-aware"
        )

    return value.astimezone(
        timezone.utc
    )


def _datetime_to_text(
    value,
):
    return (
        value
        .astimezone(
            timezone.utc
        )
        .isoformat()
        .replace(
            "+00:00",
            "Z",
        )
    )


def _datetime_from_text(
    value,
    *,
    label,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{label} must be a string"
        )

    source = value.strip()

    if not source:
        raise ValueError(
            f"{label} is required"
        )

    if source.endswith(
        "Z"
    ):
        source = (
            source[:-1]
            + "+00:00"
        )

    try:
        parsed = datetime.fromisoformat(
            source
        )
    except ValueError as exc:
        raise ValueError(
            f"{label} must be an ISO 8601 datetime"
        ) from exc

    return _clean_datetime(
        parsed,
        label=label,
    )


def _clean_draft_id(
    value,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            "draft_id must be a string"
        )

    try:
        parsed = UUID(
            value.strip()
        )
    except (
        AttributeError,
        ValueError,
    ) as exc:
        raise ValueError(
            "draft_id must be a UUID"
        ) from exc

    return str(
        parsed
    )


def _clean_display_name(
    value,
):
    if value is None:
        return None

    return _clean_nonempty_text(
        value,
        label="display_name",
    )


@dataclass(
    frozen=True,
)
class CreatorDraftSessionState:
    """
    Durable questionnaire/navigation state for one unfinished creation.

    This contains only state needed to reconstruct CreationSession. Derived
    titles and progress percentages are deliberately not persisted.
    """

    current_stage_id: str
    current_question_id: str | None

    answers: tuple[
        tuple[str, object],
        ...,
    ]

    skipped_question_ids: tuple[
        str,
        ...,
    ] = ()

    completed_stage_ids: tuple[
        str,
        ...,
    ] = ()

    overall_floor: float = 0.0

    def __post_init__(
        self,
    ):
        stage_id = _clean_nonempty_text(
            self.current_stage_id,
            label="current_stage_id",
        )

        if stage_id not in _STAGE_INDEX:
            raise ValueError(
                "current_stage_id is not a "
                "creation stage"
            )

        current_question_id = (
            None
            if self.current_question_id
            is None
            else _clean_question_id(
                self.current_question_id
            )
        )

        cleaned_answers = []

        for item in self.answers:
            if (
                not isinstance(
                    item,
                    tuple,
                )
                or len(item) != 2
            ):
                raise TypeError(
                    "answers must contain "
                    "(question_id, value) pairs"
                )

            cleaned_answers.append(
                (
                    _clean_question_id(
                        item[0]
                    ),
                    _clean_answer_value(
                        item[1]
                    ),
                )
            )

        answer_ids = [
            question_id
            for question_id, _value
            in cleaned_answers
        ]

        if len(
            answer_ids
        ) != len(
            set(
                answer_ids
            )
        ):
            raise ValueError(
                "creator answers contain "
                "duplicate question ids"
            )

        skipped = tuple(
            sorted(
                _clean_question_id(
                    question_id
                )
                for question_id
                in self.skipped_question_ids
            )
        )

        if len(
            skipped
        ) != len(
            set(
                skipped
            )
        ):
            raise ValueError(
                "skipped question ids "
                "must be unique"
            )

        if (
            set(
                answer_ids
            )
            & set(
                skipped
            )
        ):
            raise ValueError(
                "a creator question cannot be "
                "both answered and skipped"
            )

        completed = []

        for stage_id_value in (
            self.completed_stage_ids
        ):
            cleaned = _clean_nonempty_text(
                stage_id_value,
                label="completed stage id",
            )

            if cleaned not in _STAGE_INDEX:
                raise ValueError(
                    "completed stage id is not "
                    "a creation stage"
                )

            completed.append(
                cleaned
            )

        if len(
            completed
        ) != len(
            set(
                completed
            )
        ):
            raise ValueError(
                "completed stage ids "
                "must be unique"
            )

        if (
            isinstance(
                self.overall_floor,
                bool,
            )
            or not isinstance(
                self.overall_floor,
                (int, float),
            )
            or not math.isfinite(
                self.overall_floor
            )
            or not 0.0
            <= self.overall_floor
            <= 1.0
        ):
            raise ValueError(
                "overall_floor must be a finite "
                "number from 0.0 through 1.0"
            )

        if (
            stage_id
            not in QUESTIONNAIRE_STAGE_IDS
            and current_question_id
            is not None
        ):
            raise ValueError(
                "non-questionnaire stages cannot "
                "have a current question"
            )

        object.__setattr__(
            self,
            "current_stage_id",
            stage_id,
        )

        object.__setattr__(
            self,
            "current_question_id",
            current_question_id,
        )

        object.__setattr__(
            self,
            "answers",
            tuple(
                sorted(
                    cleaned_answers,
                    key=lambda item: (
                        item[0]
                    ),
                )
            ),
        )

        object.__setattr__(
            self,
            "skipped_question_ids",
            skipped,
        )

        object.__setattr__(
            self,
            "completed_stage_ids",
            tuple(
                sorted(
                    completed,
                    key=lambda stage: (
                        _STAGE_INDEX[
                            stage
                        ]
                    ),
                )
            ),
        )

        object.__setattr__(
            self,
            "overall_floor",
            float(
                self.overall_floor
            ),
        )

    @classmethod
    def from_snapshot(
        cls,
        snapshot,
    ):
        if not isinstance(
            snapshot,
            CreationSessionSnapshot,
        ):
            raise TypeError(
                "snapshot must be a "
                "CreationSessionSnapshot"
            )

        return cls(
            current_stage_id=(
                snapshot.current_stage_id
            ),
            current_question_id=(
                snapshot.current_question_id
            ),
            answers=tuple(
                snapshot.answers.items()
            ),
            skipped_question_ids=(
                snapshot.skipped_question_ids
            ),
            completed_stage_ids=(
                snapshot.completed_stage_ids
            ),
            overall_floor=(
                snapshot.creation_progress
                .overall_fraction
            ),
        )

    def answer_mapping(
        self,
    ):
        return dict(
            self.answers
        )

    def to_mapping(
        self,
    ):
        return {
            "current_stage_id": (
                self.current_stage_id
            ),
            "current_question_id": (
                self.current_question_id
            ),
            "answers": {
                question_id: (
                    _answer_to_json(
                        value
                    )
                )
                for question_id, value
                in self.answers
            },
            "skipped_question_ids": list(
                self.skipped_question_ids
            ),
            "completed_stage_ids": list(
                self.completed_stage_ids
            ),
            "overall_floor": (
                self.overall_floor
            ),
        }

    @classmethod
    def from_mapping(
        cls,
        value,
    ):
        _require_exact_keys(
            value,
            {
                "current_stage_id",
                "current_question_id",
                "answers",
                "skipped_question_ids",
                "completed_stage_ids",
                "overall_floor",
            },
            label="creator draft session",
        )

        answers = value[
            "answers"
        ]

        if not isinstance(
            answers,
            Mapping,
        ):
            raise TypeError(
                "creator draft session answers "
                "must be an object"
            )

        skipped = value[
            "skipped_question_ids"
        ]

        completed = value[
            "completed_stage_ids"
        ]

        if not isinstance(
            skipped,
            list,
        ):
            raise TypeError(
                "skipped_question_ids "
                "must be an array"
            )

        if not isinstance(
            completed,
            list,
        ):
            raise TypeError(
                "completed_stage_ids "
                "must be an array"
            )

        return cls(
            current_stage_id=value[
                "current_stage_id"
            ],
            current_question_id=value[
                "current_question_id"
            ],
            answers=tuple(
                (
                    question_id,
                    _clean_answer_value(
                        answer
                    ),
                )
                for question_id, answer
                in answers.items()
            ),
            skipped_question_ids=tuple(
                skipped
            ),
            completed_stage_ids=tuple(
                completed
            ),
            overall_floor=value[
                "overall_floor"
            ],
        )


def _revision_to_mapping(
    revision,
):
    if not isinstance(
        revision,
        SectionRevision,
    ):
        raise TypeError(
            "revision must be a SectionRevision"
        )

    return {
        "stage_id": revision.stage_id,
        "number": revision.number,
        "answers": {
            question_id: (
                _answer_to_json(
                    value
                )
            )
            for question_id, value
            in revision.snapshot.answers
        },
        "skipped_question_ids": list(
            revision
            .snapshot
            .skipped_question_ids
        ),
    }


def _revision_from_mapping(
    value,
):
    _require_exact_keys(
        value,
        {
            "stage_id",
            "number",
            "answers",
            "skipped_question_ids",
        },
        label="creator draft revision",
    )

    answers = value[
        "answers"
    ]

    skipped = value[
        "skipped_question_ids"
    ]

    if not isinstance(
        answers,
        Mapping,
    ):
        raise TypeError(
            "revision answers must be an object"
        )

    if not isinstance(
        skipped,
        list,
    ):
        raise TypeError(
            "revision skipped_question_ids "
            "must be an array"
        )

    snapshot = SectionInputSnapshot.capture(
        value[
            "stage_id"
        ],
        {
            question_id: (
                _clean_answer_value(
                    answer
                )
            )
            for question_id, answer
            in answers.items()
        },
        skipped_question_ids=tuple(
            skipped
        ),
    )

    return SectionRevision(
        number=value[
            "number"
        ],
        snapshot=snapshot,
    )


def _semantic_value_to_mapping(
    value,
):
    if isinstance(
        value,
        PersonaLevel,
    ):
        return {
            "type": "persona_level",
            "value": value.value,
        }

    if value is None:
        return {
            "type": "none",
        }

    if isinstance(
        value,
        str,
    ):
        return {
            "type": "text",
            "value": value,
        }

    if isinstance(
        value,
        tuple,
    ):
        if not all(
            isinstance(
                item,
                str,
            )
            for item in value
        ):
            raise TypeError(
                "semantic tuple values "
                "must contain strings"
            )

        return {
            "type": "strings",
            "value": list(
                value
            ),
        }

    raise TypeError(
        "unsupported semantic binding value"
    )


def _semantic_value_from_mapping(
    value,
):
    if not isinstance(
        value,
        Mapping,
    ):
        raise TypeError(
            "semantic binding value "
            "must be an object"
        )

    value_type = value.get(
        "type"
    )

    if value_type == "none":
        _require_exact_keys(
            value,
            {
                "type",
            },
            label="semantic binding value",
        )

        return None

    if value_type == "text":
        _require_exact_keys(
            value,
            {
                "type",
                "value",
            },
            label="semantic binding value",
        )

        if not isinstance(
            value["value"],
            str,
        ):
            raise TypeError(
                "semantic text value "
                "must be a string"
            )

        return value[
            "value"
        ]

    if value_type == "strings":
        _require_exact_keys(
            value,
            {
                "type",
                "value",
            },
            label="semantic binding value",
        )

        items = value[
            "value"
        ]

        if not isinstance(
            items,
            list,
        ):
            raise TypeError(
                "semantic strings value "
                "must be an array"
            )

        if not all(
            isinstance(
                item,
                str,
            )
            for item in items
        ):
            raise TypeError(
                "semantic strings value "
                "must contain strings"
            )

        return tuple(
            items
        )

    if value_type == "persona_level":
        _require_exact_keys(
            value,
            {
                "type",
                "value",
            },
            label="semantic binding value",
        )

        try:
            return PersonaLevel(
                value[
                    "value"
                ]
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise ValueError(
                "semantic persona level "
                "is invalid"
            ) from exc

    raise ValueError(
        "unsupported semantic binding "
        "value type"
    )


def _provenance_to_mapping(
    provenance,
):
    if provenance is None:
        return None

    if not isinstance(
        provenance,
        OutputProvenance,
    ):
        raise TypeError(
            "provenance must be an "
            "OutputProvenance or None"
        )

    return {
        "sources": [
            {
                "stage_id": source.stage_id,
                "revision_number": (
                    source.revision_number
                ),
                "bindings": {
                    binding.path: (
                        _semantic_value_to_mapping(
                            binding.value
                        )
                    )
                    for binding
                    in source.bindings
                },
            }
            for source
            in provenance.sources
        ],
    }


def _provenance_from_mapping(
    output,
    value,
):
    if value is None:
        return None

    _require_exact_keys(
        value,
        {
            "sources",
        },
        label="generation provenance",
    )

    source_values = value[
        "sources"
    ]

    if not isinstance(
        source_values,
        list,
    ):
        raise TypeError(
            "generation provenance sources "
            "must be an array"
        )

    sources = []

    for source_value in source_values:
        _require_exact_keys(
            source_value,
            {
                "stage_id",
                "revision_number",
                "bindings",
            },
            label="generation provenance source",
        )

        binding_values = source_value[
            "bindings"
        ]

        if not isinstance(
            binding_values,
            Mapping,
        ):
            raise TypeError(
                "generation provenance bindings "
                "must be an object"
            )

        bindings = tuple(
            SemanticBinding(
                path=path,
                value=(
                    _semantic_value_from_mapping(
                        binding_value
                    )
                ),
            )
            for path, binding_value
            in binding_values.items()
        )

        sources.append(
            StageInputProjection(
                stage_id=source_value[
                    "stage_id"
                ],
                revision_number=source_value[
                    "revision_number"
                ],
                bindings=bindings,
            )
        )

    return OutputProvenance(
        output=output,
        sources=tuple(
            sources
        ),
    )


def _generation_to_mapping(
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

    return {
        "status": generation.status.value,
        "attempt_number": (
            generation.attempt_number
        ),
        "provenance": (
            _provenance_to_mapping(
                generation.provenance
            )
        ),
        "text": generation.text,
        "error_message": (
            generation.error_message
        ),
    }


def _generation_from_mapping(
    output,
    value,
):
    _require_exact_keys(
        value,
        {
            "status",
            "attempt_number",
            "provenance",
            "text",
            "error_message",
        },
        label="creator draft generation",
    )

    try:
        status = SectionGenerationStatus(
            value[
                "status"
            ]
        )
    except (
        TypeError,
        ValueError,
    ) as exc:
        raise ValueError(
            "creator draft generation "
            "status is invalid"
        ) from exc

    return SectionGeneration(
        output=output,
        status=status,
        attempt_number=value[
            "attempt_number"
        ],
        provenance=(
            _provenance_from_mapping(
                output,
                value[
                    "provenance"
                ],
            )
        ),
        text=value[
            "text"
        ],
        error_message=value[
            "error_message"
        ],
    )


def _synthesis_to_mapping(
    state,
):
    if not isinstance(
        state,
        SectionSynthesisState,
    ):
        raise TypeError(
            "synthesis_state must be a "
            "SectionSynthesisState"
        )

    by_output = {
        generation.output: generation
        for generation
        in state.generations
    }

    return {
        output.value: (
            _generation_to_mapping(
                by_output[
                    output
                ]
            )
        )
        for output in SynthesisOutput
    }


def _synthesis_from_mapping(
    value,
):
    if not isinstance(
        value,
        Mapping,
    ):
        raise TypeError(
            "creator draft synthesis "
            "must be an object"
        )

    expected = {
        output.value
        for output in SynthesisOutput
    }

    _require_exact_keys(
        value,
        expected,
        label="creator draft synthesis",
    )

    return SectionSynthesisState(
        tuple(
            _generation_from_mapping(
                output,
                value[
                    output.value
                ],
            )
            for output in SynthesisOutput
        )
    )


def _voice_selection_to_mapping(
    value,
):
    if value is None:
        return None

    if isinstance(
        value,
        ExistingVoiceSelection,
    ):
        return {
            "kind": value.kind.value,
            "provider_id": value.provider_id,
            "voice_id": value.voice_id,
            "display_name": value.display_name,
        }

    if isinstance(
        value,
        DeferredVoiceSelection,
    ):
        return {
            "kind": value.kind.value,
        }

    if isinstance(
        value,
        ClonedVoiceSelection,
    ):
        return {
            "kind": value.kind.value,
            "sample": {
                "upload_id": (
                    value.sample.upload_id
                ),
                "original_filename": (
                    value
                    .sample
                    .original_filename
                ),
                "duration_seconds": (
                    value
                    .sample
                    .duration_seconds
                ),
                "media_type": (
                    value.sample.media_type
                ),
            },
            "permission_confirmed": (
                value.permission_confirmed
            ),
        }

    raise TypeError(
        "voice selection must be an existing, "
        "cloned, or deferred voice selection"
    )


def _voice_selection_from_mapping(
    value,
):
    if value is None:
        return None

    if not isinstance(
        value,
        Mapping,
    ):
        raise TypeError(
            "creator draft voice selection "
            "must be an object or null"
        )

    kind = value.get(
        "kind"
    )

    if kind == "existing":
        _require_exact_keys(
            value,
            {
                "kind",
                "provider_id",
                "voice_id",
                "display_name",
            },
            label=(
                "creator draft existing "
                "voice selection"
            ),
        )

        return ExistingVoiceSelection(
            provider_id=value[
                "provider_id"
            ],
            voice_id=value[
                "voice_id"
            ],
            display_name=value[
                "display_name"
            ],
        )

    if kind == "clone":
        _require_exact_keys(
            value,
            {
                "kind",
                "sample",
                "permission_confirmed",
            },
            label=(
                "creator draft cloned "
                "voice selection"
            ),
        )

        sample_value = value[
            "sample"
        ]

        _require_exact_keys(
            sample_value,
            {
                "upload_id",
                "original_filename",
                "duration_seconds",
                "media_type",
            },
            label=(
                "creator draft voice "
                "clone sample"
            ),
        )

        return ClonedVoiceSelection(
            sample=VoiceCloneSample(
                upload_id=sample_value[
                    "upload_id"
                ],
                original_filename=(
                    sample_value[
                        "original_filename"
                    ]
                ),
                duration_seconds=(
                    sample_value[
                        "duration_seconds"
                    ]
                ),
                media_type=sample_value[
                    "media_type"
                ],
            ),
            permission_confirmed=value[
                "permission_confirmed"
            ],
        )

    if kind == "deferred":
        _require_exact_keys(
            value,
            {
                "kind",
            },
            label=(
                "creator draft deferred "
                "voice selection"
            ),
        )

        return DeferredVoiceSelection()

    raise ValueError(
        "unsupported creator draft "
        "voice selection kind"
    )


def _voice_setup_resolution_to_mapping(
    value,
):
    if not isinstance(
        value,
        CreatorVoiceSetupResolution,
    ):
        raise TypeError(
            "voice setup resolution must be a "
            "CreatorVoiceSetupResolution"
        )

    canonical = (
        value.canonical_voice
    )

    return {
        "canonical_voice": (
            None
            if canonical is None
            else {
                "canonical_voice_id": (
                    canonical
                    .canonical_voice_id
                ),
                "source_provider_id": (
                    canonical
                    .source_provider_id
                ),
                "source_candidate_id": (
                    canonical
                    .source_candidate_id
                ),
                "source_kind": (
                    canonical
                    .source_kind
                    .value
                ),
            }
        ),
        "disposition": (
            value.disposition.value
            if value.disposition
            is not None
            else None
        ),
    }


def _voice_setup_resolution_from_mapping(
    value,
):
    _require_exact_keys(
        value,
        {
            "canonical_voice",
            "disposition",
        },
        label=(
            "creator voice setup resolution"
        ),
    )

    canonical_value = value[
        "canonical_voice"
    ]

    canonical = None

    if canonical_value is not None:
        _require_exact_keys(
            canonical_value,
            {
                "canonical_voice_id",
                "source_provider_id",
                "source_candidate_id",
                "source_kind",
            },
            label=(
                "creator canonical voice"
            ),
        )

        canonical = CanonicalVoiceIdentity(
            canonical_voice_id=(
                canonical_value[
                    "canonical_voice_id"
                ]
            ),
            source_provider_id=(
                canonical_value[
                    "source_provider_id"
                ]
            ),
            source_candidate_id=(
                canonical_value[
                    "source_candidate_id"
                ]
            ),
            source_kind=(
                canonical_value[
                    "source_kind"
                ]
            ),
        )

    return CreatorVoiceSetupResolution(
        canonical_voice=canonical,
        disposition=value[
            "disposition"
        ],
    )

@dataclass(
    frozen=True,
)
class CreatorDraft:
    """
    Restart-safe durable representation of one unfinished companion creation.

    Runtime requests are not durable. Any SYNTHESIZING generation supplied to
    this object is normalized to STALE while preserving its provenance and
    attempt number, so a saved draft can never claim an in-flight request will
    survive process exit.
    """

    draft_id: str

    created_at: datetime
    updated_at: datetime

    display_name: str | None

    session: CreatorDraftSessionState

    revisions: tuple[
        SectionRevision,
        ...,
    ]

    synthesis_state: SectionSynthesisState

    consecutive_synthesis_failures: int = 0

    review_synthesis: (
        PersonaSynthesisResult
        | None
    ) = None

    review_synthesis_edited: bool = False

    # Transitional compatibility surface for legacy callers only.
    # Schema 3 never serializes this field.
    review_voice_selection: (
        VoiceSelection
        | None
    ) = None

    voice_setup_workspace: (
        CreatorVoiceSetupWorkspace
    ) = CreatorVoiceSetupWorkspace()

    voice_setup_resolution: (
        CreatorVoiceSetupResolution
    ) = CreatorVoiceSetupResolution()

    voice_delivery_state: (
        CreatorVoiceDeliveryState
    ) = CreatorVoiceDeliveryState()

    ready_greeting_state: (
        CreatorReadyGreetingState
    ) = CreatorReadyGreetingState()

    ready_greeting: str | None = None

    schema_version: int = (
        CREATOR_DRAFT_SCHEMA_VERSION
    )

    def __post_init__(
        self,
    ):
        if (
            isinstance(
                self.schema_version,
                bool,
            )
            or not isinstance(
                self.schema_version,
                int,
            )
            or self.schema_version
            != CREATOR_DRAFT_SCHEMA_VERSION
        ):
            raise ValueError(
                "unsupported creator draft "
                "schema_version"
            )

        draft_id = _clean_draft_id(
            self.draft_id
        )

        created_at = _clean_datetime(
            self.created_at,
            label="created_at",
        )

        updated_at = _clean_datetime(
            self.updated_at,
            label="updated_at",
        )

        if updated_at < created_at:
            raise ValueError(
                "updated_at cannot be earlier "
                "than created_at"
            )

        display_name = (
            _clean_display_name(
                self.display_name
            )
        )

        if not isinstance(
            self.session,
            CreatorDraftSessionState,
        ):
            raise TypeError(
                "session must be a "
                "CreatorDraftSessionState"
            )

        revisions = []

        for revision in self.revisions:
            if not isinstance(
                revision,
                SectionRevision,
            ):
                raise TypeError(
                    "revisions must contain "
                    "SectionRevision values"
                )

            revisions.append(
                revision
            )

        revision_stage_ids = [
            revision.stage_id
            for revision in revisions
        ]

        if len(
            revision_stage_ids
        ) != len(
            set(
                revision_stage_ids
            )
        ):
            raise ValueError(
                "creator draft revisions contain "
                "duplicate stages"
            )

        if not isinstance(
            self.synthesis_state,
            SectionSynthesisState,
        ):
            raise TypeError(
                "synthesis_state must be a "
                "SectionSynthesisState"
            )

        restart_safe_generations = tuple(
            mark_section_generation_stale(
                generation
            )
            if generation.status
            is SectionGenerationStatus
            .SYNTHESIZING
            else generation
            for generation
            in self.synthesis_state.generations
        )

        synthesis_state = (
            SectionSynthesisState(
                restart_safe_generations
            )
        )

        if (
            isinstance(
                self.consecutive_synthesis_failures,
                bool,
            )
            or not isinstance(
                self.consecutive_synthesis_failures,
                int,
            )
            or self.consecutive_synthesis_failures
            < 0
        ):
            raise ValueError(
                "consecutive_synthesis_failures "
                "must be a non-negative integer"
            )

        if not isinstance(
            self.review_synthesis_edited,
            bool,
        ):
            raise TypeError(
                "review_synthesis_edited "
                "must be boolean"
            )

        if (
            self.review_synthesis is not None
            and not isinstance(
                self.review_synthesis,
                PersonaSynthesisResult,
            )
        ):
            raise TypeError(
                "review_synthesis must be a "
                "PersonaSynthesisResult or None"
            )

        if (
            self.review_synthesis is None
            and self.review_synthesis_edited
        ):
            raise ValueError(
                "review cannot be marked edited "
                "without review synthesis"
            )

        if (
            self.review_voice_selection
            is not None
            and not isinstance(
                self.review_voice_selection,
                VoiceSelection,
            )
        ):
            raise TypeError(
                "review_voice_selection must be "
                "an existing, cloned, or deferred "
                "voice selection or None"
            )

        if (
            self.review_synthesis is None
            and self.review_voice_selection
            is not None
        ):
            raise ValueError(
                "voice selection requires "
                "review synthesis"
            )

        if not isinstance(
            self.voice_setup_workspace,
            CreatorVoiceSetupWorkspace,
        ):
            raise TypeError(
                "voice_setup_workspace must be a "
                "CreatorVoiceSetupWorkspace"
            )

        if not isinstance(
            self.voice_setup_resolution,
            CreatorVoiceSetupResolution,
        ):
            raise TypeError(
                "voice_setup_resolution must be a "
                "CreatorVoiceSetupResolution"
            )

        if not isinstance(
            self.voice_delivery_state,
            CreatorVoiceDeliveryState,
        ):
            raise TypeError(
                "voice_delivery_state must be a "
                "CreatorVoiceDeliveryState"
            )

        if not isinstance(
            self.ready_greeting_state,
            CreatorReadyGreetingState,
        ):
            raise TypeError(
                "ready_greeting_state must be a "
                "CreatorReadyGreetingState"
            )

        restart_safe_ready_greeting = (
            self.ready_greeting_state
        )

        if (
            restart_safe_ready_greeting
            .status
            .value
            == "generating"
        ):
            restart_safe_ready_greeting = (
                CreatorReadyGreetingState
                .interrupted(
                    attempt_number=(
                        restart_safe_ready_greeting
                        .attempt_number
                    ),
                    error_message=(
                        "Ready greeting generation "
                        "was interrupted before completion."
                    ),
                )
            )

        ready_greeting = self.ready_greeting

        if ready_greeting is not None:
            if not isinstance(
                ready_greeting,
                str,
            ):
                raise TypeError(
                    "ready_greeting must be a "
                    "string or None"
                )

            ready_greeting = (
                ready_greeting.strip()
            )

            if not ready_greeting:
                raise ValueError(
                    "ready_greeting cannot be blank"
                )

            object.__setattr__(
                self,
                "ready_greeting",
                ready_greeting,
            )

        if (
            ready_greeting is not None
            and not (
                restart_safe_ready_greeting
                .ready
            )
        ):
            raise ValueError(
                "ready_greeting requires "
                "ready lifecycle state"
            )

        if (
            restart_safe_ready_greeting.ready
            and ready_greeting is None
        ):
            raise ValueError(
                "ready lifecycle state requires "
                "persisted greeting text"
            )

        restart_safe_voice_delivery = (
            mark_voice_delivery_interrupted(
                self.voice_delivery_state
            )
        )

        if (
            restart_safe_voice_delivery.started
            and not (
                self.voice_setup_resolution
                .has_voice
            )
        ):
            raise ValueError(
                "voice delivery requires an "
                "accepted canonical voice"
            )

        session_answers = (
            self.session
            .answer_mapping()
        )

        session_display_name = (
            session_answers.get(
                "display_name"
            )
        )

        if session_display_name is None:
            if display_name is not None:
                raise ValueError(
                    "display_name metadata cannot exist "
                    "before the questionnaire name answer"
                )
        else:
            if not isinstance(
                session_display_name,
                str,
            ):
                raise ValueError(
                    "questionnaire display_name "
                    "answer must be text"
                )

            if (
                display_name
                != session_display_name
            ):
                raise ValueError(
                    "display_name metadata does not "
                    "match questionnaire state"
                )

        if self.review_synthesis is not None:
            if (
                self.session.current_stage_id
                not in {
                    "review",
                    "voice_setup",
                    "creation",
                }
            ):
                raise ValueError(
                    "review synthesis is only valid "
                    "during review, voice setup, or creation"
                )

            if any(
                generation.status
                is not SectionGenerationStatus.READY
                for generation
                in synthesis_state.generations
            ):
                raise ValueError(
                    "review synthesis requires every "
                    "generation to be READY"
                )

            if not self.review_synthesis_edited:
                generated = {
                    generation.output.value: (
                        generation.text
                    )
                    for generation
                    in synthesis_state.generations
                }

                if (
                    self.review_synthesis
                    .to_mapping()
                    != generated
                ):
                    raise ValueError(
                        "unedited review synthesis must "
                        "match generated section results"
                    )

        elif (
            self.session.current_stage_id
            in {
                "review",
                "voice_setup",
                "creation",
            }
        ):
            raise ValueError(
                "review, voice setup, or creation stage "
                "requires review synthesis"
            )

        object.__setattr__(
            self,
            "draft_id",
            draft_id,
        )

        object.__setattr__(
            self,
            "created_at",
            created_at,
        )

        object.__setattr__(
            self,
            "updated_at",
            updated_at,
        )

        object.__setattr__(
            self,
            "display_name",
            display_name,
        )

        object.__setattr__(
            self,
            "revisions",
            tuple(
                sorted(
                    revisions,
                    key=lambda revision: (
                        _STAGE_INDEX[
                            revision.stage_id
                        ]
                    ),
                )
            ),
        )

        object.__setattr__(
            self,
            "synthesis_state",
            synthesis_state,
        )

        object.__setattr__(
            self,
            "voice_delivery_state",
            restart_safe_voice_delivery,
        )

        object.__setattr__(
            self,
            "ready_greeting_state",
            restart_safe_ready_greeting,
        )

    @classmethod
    def capture(
        cls,
        *,
        draft_id,
        created_at,
        updated_at,
        session,
        revisions,
        synthesis_state,
        consecutive_synthesis_failures=0,
        review=None,
        voice_setup_workspace=None,
        voice_setup_resolution=None,
        voice_delivery_state=None,
        ready_greeting_state=None,
        ready_greeting=None,
    ):
        """
        Capture restart-safe state from the current in-memory creator.

        This performs no filesystem work.
        """

        if not isinstance(
            session,
            CreationSession,
        ):
            raise TypeError(
                "session must be a CreationSession"
            )

        if not isinstance(
            revisions,
            Mapping,
        ):
            raise TypeError(
                "revisions must be a mapping"
            )

        if (
            review is not None
            and not isinstance(
                review,
                CompanionCreationReview,
            )
        ):
            raise TypeError(
                "review must be a "
                "CompanionCreationReview or None"
            )

        if voice_setup_workspace is None:
            voice_setup_workspace = (
                CreatorVoiceSetupWorkspace()
            )

        if voice_setup_resolution is None:
            voice_setup_resolution = (
                CreatorVoiceSetupResolution()
            )

        if voice_delivery_state is None:
            voice_delivery_state = (
                CreatorVoiceDeliveryState()
            )

        if ready_greeting_state is None:
            ready_greeting_state = (
                CreatorReadyGreetingState()
            )

        session_state = (
            CreatorDraftSessionState
            .from_snapshot(
                session.snapshot()
            )
        )

        display_name = (
            session_state
            .answer_mapping()
            .get(
                "display_name"
            )
        )

        if (
            review is not None
            and review.display_name
            != display_name
        ):
            raise ValueError(
                "review display name does not "
                "match questionnaire state"
            )

        return cls(
            draft_id=draft_id,
            created_at=created_at,
            updated_at=updated_at,
            display_name=display_name,
            session=session_state,
            revisions=tuple(
                revisions.values()
            ),
            synthesis_state=(
                synthesis_state
            ),
            consecutive_synthesis_failures=(
                consecutive_synthesis_failures
            ),
            review_synthesis=(
                review.synthesis
                if review is not None
                else None
            ),
            review_synthesis_edited=(
                review.synthesis_edited
                if review is not None
                else False
            ),
            review_voice_selection=None,
            voice_setup_workspace=(
                voice_setup_workspace
            ),
            voice_setup_resolution=(
                voice_setup_resolution
            ),
            voice_delivery_state=(
                voice_delivery_state
            ),
            ready_greeting_state=(
                ready_greeting_state
            ),
            ready_greeting=(
                ready_greeting
            ),
        )

    def to_mapping(
        self,
    ):
        return {
            "schema_version": (
                self.schema_version
            ),
            "draft_id": self.draft_id,
            "created_at": (
                _datetime_to_text(
                    self.created_at
                )
            ),
            "updated_at": (
                _datetime_to_text(
                    self.updated_at
                )
            ),
            "display_name": (
                self.display_name
            ),
            "session": (
                self.session
                .to_mapping()
            ),
            "revisions": [
                _revision_to_mapping(
                    revision
                )
                for revision
                in self.revisions
            ],
            "synthesis": (
                _synthesis_to_mapping(
                    self.synthesis_state
                )
            ),
            "consecutive_synthesis_failures": (
                self
                .consecutive_synthesis_failures
            ),
            "review": (
                None
                if self.review_synthesis
                is None
                else {
                    "synthesis": (
                        self
                        .review_synthesis
                        .to_mapping()
                    ),
                    "synthesis_edited": (
                        self
                        .review_synthesis_edited
                    ),
                }
            ),
            "voice_setup": {
                "workspace": (
                    self
                    .voice_setup_workspace
                    .to_mapping()
                ),
                "resolution": (
                    _voice_setup_resolution_to_mapping(
                        self
                        .voice_setup_resolution
                    )
                ),
            },
            "voice_delivery": (
                self
                .voice_delivery_state
                .to_mapping()
            ),
            "ready_greeting_state": (
                self
                .ready_greeting_state
                .to_mapping()
            ),
            "ready_greeting": (
                self.ready_greeting
            ),
        }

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
                "creator draft must be an object"
            )

        if "schema_version" not in value:
            raise ValueError(
                "creator draft is missing field: "
                "schema_version"
            )

        schema_version = value[
            "schema_version"
        ]

        if (
            isinstance(
                schema_version,
                bool,
            )
            or not isinstance(
                schema_version,
                int,
            )
            or schema_version
            not in {
                2,
                CREATOR_DRAFT_SCHEMA_VERSION,
            }
        ):
            raise ValueError(
                "unsupported creator draft "
                "schema_version"
            )

        expected_fields = {
            "schema_version",
            "draft_id",
            "created_at",
            "updated_at",
            "display_name",
            "session",
            "revisions",
            "synthesis",
            "consecutive_synthesis_failures",
            "review",
        }

        if (
            schema_version
            == CREATOR_DRAFT_SCHEMA_VERSION
        ):
            expected_fields.update(
                {
                    "voice_setup",
                    "voice_delivery",
                    "ready_greeting_state",
                    "ready_greeting",
                }
            )

        _require_exact_keys(
            value,
            expected_fields,
            label="creator draft",
        )

        revision_values = value[
            "revisions"
        ]

        if not isinstance(
            revision_values,
            list,
        ):
            raise TypeError(
                "creator draft revisions "
                "must be an array"
            )

        synthesis_state = (
            _synthesis_from_mapping(
                value[
                    "synthesis"
                ]
            )
        )

        review_value = value[
            "review"
        ]

        review_synthesis = None
        review_synthesis_edited = False
        legacy_voice_selection = None

        if review_value is not None:
            expected_review_fields = {
                "synthesis",
                "synthesis_edited",
            }

            if schema_version == 2:
                expected_review_fields.add(
                    "voice_selection"
                )

            _require_exact_keys(
                review_value,
                expected_review_fields,
                label="creator draft review",
            )

            review_synthesis_value = (
                review_value[
                    "synthesis"
                ]
            )

            if (
                isinstance(
                    review_synthesis_value,
                    Mapping,
                )
                and review_synthesis_value.get(
                    "inner_life"
                )
                is None
            ):
                generated_inner_life = (
                    synthesis_state
                    .generation(
                        SynthesisOutput
                        .INNER_LIFE
                    )
                    .text
                )

                if generated_inner_life is None:
                    raise ValueError(
                        "legacy creator draft has no "
                        "generated inner_life text "
                        "to restore"
                    )

                review_synthesis_value = dict(
                    review_synthesis_value
                )

                review_synthesis_value[
                    "inner_life"
                ] = generated_inner_life

            review_synthesis = (
                PersonaSynthesisResult
                .from_mapping(
                    review_synthesis_value
                )
            )

            review_synthesis_edited = (
                review_value[
                    "synthesis_edited"
                ]
            )

            if schema_version == 2:
                legacy_voice_selection = (
                    _voice_selection_from_mapping(
                        review_value[
                            "voice_selection"
                        ]
                    )
                )

        voice_setup_workspace = (
            CreatorVoiceSetupWorkspace()
        )

        voice_setup_resolution = (
            CreatorVoiceSetupResolution()
        )

        voice_delivery_state = (
            CreatorVoiceDeliveryState()
        )

        ready_greeting_state = (
            CreatorReadyGreetingState()
        )

        ready_greeting = None

        if (
            schema_version
            == CREATOR_DRAFT_SCHEMA_VERSION
        ):
            voice_setup_value = value[
                "voice_setup"
            ]

            _require_exact_keys(
                voice_setup_value,
                {
                    "workspace",
                    "resolution",
                },
                label=(
                    "creator voice setup"
                ),
            )

            voice_setup_workspace = (
                CreatorVoiceSetupWorkspace
                .from_mapping(
                    voice_setup_value[
                        "workspace"
                    ]
                )
            )

            voice_setup_resolution = (
                _voice_setup_resolution_from_mapping(
                    voice_setup_value[
                        "resolution"
                    ]
                )
            )

            voice_delivery_state = (
                CreatorVoiceDeliveryState
                .from_mapping(
                    value[
                        "voice_delivery"
                    ]
                )
            )

            ready_greeting_state = (
                CreatorReadyGreetingState
                .from_mapping(
                    value[
                        "ready_greeting_state"
                    ]
                )
            )

            ready_greeting = value[
                "ready_greeting"
            ]

        elif isinstance(
            legacy_voice_selection,
            DeferredVoiceSelection,
        ):
            voice_setup_resolution = (
                CreatorVoiceSetupResolution
                .deferred()
            )

        return cls(
            draft_id=value[
                "draft_id"
            ],
            created_at=(
                _datetime_from_text(
                    value[
                        "created_at"
                    ],
                    label="created_at",
                )
            ),
            updated_at=(
                _datetime_from_text(
                    value[
                        "updated_at"
                    ],
                    label="updated_at",
                )
            ),
            display_name=value[
                "display_name"
            ],
            session=(
                CreatorDraftSessionState
                .from_mapping(
                    value[
                        "session"
                    ]
                )
            ),
            revisions=tuple(
                _revision_from_mapping(
                    revision
                )
                for revision
                in revision_values
            ),
            synthesis_state=(
                synthesis_state
            ),
            consecutive_synthesis_failures=(
                value[
                    "consecutive_synthesis_failures"
                ]
            ),
            review_synthesis=(
                review_synthesis
            ),
            review_synthesis_edited=(
                review_synthesis_edited
            ),
            review_voice_selection=None,
            voice_setup_workspace=(
                voice_setup_workspace
            ),
            voice_setup_resolution=(
                voice_setup_resolution
            ),
            voice_delivery_state=(
                voice_delivery_state
            ),
            ready_greeting_state=(
                ready_greeting_state
            ),
            ready_greeting=(
                ready_greeting
            ),
            schema_version=(
                CREATOR_DRAFT_SCHEMA_VERSION
            ),
        )
