from dataclasses import dataclass
import math


@dataclass(frozen=True)
class CreationStage:
    """
    One major stage in creating a companion.

    weight contributes to overall creation progress. The weights do not
    need to total 100; progress calculation normalizes them.

    completion_only stages contribute none of their weight until the
    stage has actually completed. The final persistence step uses this
    so creation never reaches 100% before create_companion() succeeds.
    """

    id: str
    title: str
    weight: float
    completion_only: bool = False

    def __post_init__(self):
        stage_id = self.id.strip()
        title = self.title.strip()

        if not stage_id:
            raise ValueError(
                "Creation stage id is required"
            )

        if not title:
            raise ValueError(
                "Creation stage title is required"
            )

        if (
            isinstance(self.weight, bool)
            or not isinstance(
                self.weight,
                (int, float),
            )
            or not math.isfinite(self.weight)
            or self.weight <= 0
        ):
            raise ValueError(
                "Creation stage weight must be "
                "a positive finite number"
            )

        object.__setattr__(
            self,
            "id",
            stage_id,
        )

        object.__setattr__(
            self,
            "title",
            title,
        )

        object.__setattr__(
            self,
            "weight",
            float(self.weight),
        )


@dataclass(frozen=True)
class CreationProgress:
    """
    Progress presented by the companion creator.

    section_fraction drives the current-section progress bar.
    overall_fraction drives the full-creation progress bar.

    Both values are normalized from 0.0 through 1.0.
    """

    stage_id: str
    stage_title: str
    stage_number: int
    stage_count: int
    section_fraction: float
    overall_fraction: float

    @property
    def section_percent(self) -> int:
        return round(
            self.section_fraction * 100
        )

    @property
    def overall_percent(self) -> int:
        return round(
            self.overall_fraction * 100
        )


DEFAULT_CREATION_STAGES = (
    CreationStage(
        "basics",
        "The basics",
        6,
    ),
    CreationStage(
        "personality",
        "Personality",
        14,
    ),
    CreationStage(
        "conversation",
        "How they talk",
        10,
    ),
    CreationStage(
        "relationship",
        "How they relate to you",
        12,
    ),
    CreationStage(
        "own_life",
        "Their own life",
        10,
    ),
    CreationStage(
        "voice_presentation",
        "Voice and presentation",
        8,
    ),
    CreationStage(
        "naming",
        "What to call them",
        2,
    ),
    CreationStage(
        "starting_context",
        "Starting context",
        13,
    ),
    CreationStage(
        "persona_synthesis",
        "Building the persona",
        8,
    ),
    CreationStage(
        "review",
        "Review the person",
        10,
    ),
    CreationStage(
        "voice_setup",
        "Choose their voice",
        5,
    ),
    CreationStage(
        "creation",
        "Create companion",
        2,
        completion_only=True,
    ),
)


QUESTIONNAIRE_STAGE_IDS = frozenset(
    {
        "basics",
        "personality",
        "conversation",
        "relationship",
        "own_life",
        "voice_presentation",
        "naming",
        "starting_context",
    }
)


def _stage_map(stages):
    by_id = {}

    for stage in stages:
        if not isinstance(
            stage,
            CreationStage,
        ):
            raise TypeError(
                "stages must contain "
                "CreationStage records"
            )

        if stage.id in by_id:
            raise ValueError(
                "Duplicate creation stage id: "
                f"{stage.id!r}"
            )

        by_id[stage.id] = stage

    if not by_id:
        raise ValueError(
            "At least one creation stage is required"
        )

    return by_id


def calculate_creation_progress(
    stages,
    *,
    current_stage_id,
    completed_stage_ids=(),
    section_completed=0,
    section_total=1,
    overall_floor=0.0,
) -> CreationProgress:
    """
    Calculate both creator progress indicators.

    completed_stage_ids records stages the user has already completed.
    This remains true when navigating Back through a completed section.

    overall_floor is a session-level high-water mark. A future creation
    session object will preserve it so conditional questions, editing,
    or backward navigation cannot make overall progress visibly jump
    backwards.
    """

    stages = tuple(stages)
    by_id = _stage_map(
        stages
    )

    if current_stage_id not in by_id:
        raise ValueError(
            "Unknown current creation stage: "
            f"{current_stage_id!r}"
        )

    completed = set(
        completed_stage_ids
    )

    unknown_completed = (
        completed
        - set(by_id)
    )

    if unknown_completed:
        unknown = sorted(
            unknown_completed
        )[0]

        raise ValueError(
            "Unknown completed creation stage: "
            f"{unknown!r}"
        )

    if (
        isinstance(section_total, bool)
        or not isinstance(
            section_total,
            (int, float),
        )
        or not math.isfinite(section_total)
        or section_total <= 0
    ):
        raise ValueError(
            "section_total must be a positive "
            "finite number"
        )

    if (
        isinstance(section_completed, bool)
        or not isinstance(
            section_completed,
            (int, float),
        )
        or not math.isfinite(section_completed)
        or section_completed < 0
        or section_completed > section_total
    ):
        raise ValueError(
            "section_completed must be between "
            "zero and section_total"
        )

    if (
        isinstance(overall_floor, bool)
        or not isinstance(
            overall_floor,
            (int, float),
        )
        or not math.isfinite(overall_floor)
        or not 0 <= overall_floor <= 1
    ):
        raise ValueError(
            "overall_floor must be between "
            "0.0 and 1.0"
        )

    current = by_id[
        current_stage_id
    ]

    if current.id in completed:
        section_fraction = 1.0

    elif current.completion_only:
        # A completion-only stage stays visibly incomplete until its
        # authoritative operation has succeeded.
        section_fraction = 0.0

    else:
        section_fraction = (
            float(section_completed)
            / float(section_total)
        )

    total_weight = sum(
        stage.weight
        for stage in stages
    )

    earned_weight = sum(
        stage.weight
        for stage in stages
        if stage.id in completed
    )

    if (
        current.id not in completed
        and not current.completion_only
    ):
        earned_weight += (
            current.weight
            * section_fraction
        )

    calculated_overall = (
        earned_weight
        / total_weight
    )

    overall_fraction = max(
        calculated_overall,
        float(overall_floor),
    )

    overall_fraction = min(
        overall_fraction,
        1.0,
    )

    stage_index = next(
        index
        for index, stage in enumerate(
            stages
        )
        if stage.id == current.id
    )

    return CreationProgress(
        stage_id=current.id,
        stage_title=current.title,
        stage_number=stage_index + 1,
        stage_count=len(stages),
        section_fraction=section_fraction,
        overall_fraction=overall_fraction,
    )
