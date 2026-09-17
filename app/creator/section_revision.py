from dataclasses import dataclass
from typing import Mapping

from app.creator.flow import (
    QUESTIONNAIRE_STAGE_IDS,
)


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

    if value not in QUESTIONNAIRE_STAGE_IDS:
        raise ValueError(
            "stage_id must identify a "
            "questionnaire stage"
        )

    return value


def _clean_question_id(
    value,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            "question id must be a string"
        )

    value = value.strip()

    if not value:
        raise ValueError(
            "question id is required"
        )

    return value


def _freeze_answer(
    value,
):
    """
    Preserve the normalized answer types owned by CreationSession.

    Section snapshots do not reinterpret or normalize answers. They only
    make the already-authoritative session values immutable.
    """

    if isinstance(
        value,
        bool,
    ):
        raise TypeError(
            "boolean section answers are not supported"
        )

    if isinstance(
        value,
        (str, int),
    ):
        return value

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
                "tuple section answers must contain strings"
            )

        return tuple(
            value
        )

    raise TypeError(
        "unsupported section answer type"
    )


@dataclass(frozen=True)
class SectionInputSnapshot:
    """
    Immutable authoritative input for one confirmed questionnaire section.

    Only answers belonging to this section should be supplied by the caller.
    Skipped questions are represented separately from answered questions.
    """

    stage_id: str
    answers: tuple[
        tuple[str, object],
        ...,
    ]
    skipped_question_ids: tuple[
        str,
        ...,
    ] = ()

    def __post_init__(
        self,
    ):
        stage_id = _clean_stage_id(
            self.stage_id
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

            question_id = (
                _clean_question_id(
                    item[0]
                )
            )

            cleaned_answers.append(
                (
                    question_id,
                    _freeze_answer(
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
                "section answers contain "
                "duplicate question ids"
            )

        cleaned_skipped = tuple(
            sorted(
                _clean_question_id(
                    question_id
                )
                for question_id
                in self.skipped_question_ids
            )
        )

        if len(
            cleaned_skipped
        ) != len(
            set(
                cleaned_skipped
            )
        ):
            raise ValueError(
                "skipped question ids must be unique"
            )

        overlap = (
            set(
                answer_ids
            )
            & set(
                cleaned_skipped
            )
        )

        if overlap:
            raise ValueError(
                "a section question cannot be both "
                "answered and skipped"
            )

        object.__setattr__(
            self,
            "stage_id",
            stage_id,
        )

        object.__setattr__(
            self,
            "answers",
            tuple(
                sorted(
                    cleaned_answers,
                    key=lambda item: item[0],
                )
            ),
        )

        object.__setattr__(
            self,
            "skipped_question_ids",
            cleaned_skipped,
        )

    @classmethod
    def capture(
        cls,
        stage_id,
        answers,
        skipped_question_ids=(),
    ):
        if not isinstance(
            answers,
            Mapping,
        ):
            raise TypeError(
                "answers must be a mapping"
            )

        return cls(
            stage_id=stage_id,
            answers=tuple(
                answers.items()
            ),
            skipped_question_ids=tuple(
                skipped_question_ids
            ),
        )

    def answer_mapping(
        self,
    ):
        return dict(
            self.answers
        )


@dataclass(frozen=True)
class SectionRevision:
    """
    One confirmed revision of a questionnaire section.

    Revision numbers increase only when the authoritative section input
    actually changes.
    """

    number: int
    snapshot: SectionInputSnapshot

    def __post_init__(
        self,
    ):
        if (
            isinstance(
                self.number,
                bool,
            )
            or not isinstance(
                self.number,
                int,
            )
            or self.number < 1
        ):
            raise ValueError(
                "section revision number must be "
                "a positive integer"
            )

        if not isinstance(
            self.snapshot,
            SectionInputSnapshot,
        ):
            raise TypeError(
                "snapshot must be a "
                "SectionInputSnapshot"
            )

    @property
    def stage_id(
        self,
    ):
        return self.snapshot.stage_id


def confirm_section_revision(
    snapshot,
    previous=None,
):
    """
    Confirm authoritative input for one section.

    Reconfirming identical input preserves the existing revision.
    Changed input creates exactly one new revision.
    """

    if not isinstance(
        snapshot,
        SectionInputSnapshot,
    ):
        raise TypeError(
            "snapshot must be a "
            "SectionInputSnapshot"
        )

    if previous is None:
        return SectionRevision(
            number=1,
            snapshot=snapshot,
        )

    if not isinstance(
        previous,
        SectionRevision,
    ):
        raise TypeError(
            "previous must be a SectionRevision "
            "or None"
        )

    if (
        previous.stage_id
        != snapshot.stage_id
    ):
        raise ValueError(
            "previous revision belongs to "
            "a different section"
        )

    if (
        previous.snapshot
        == snapshot
    ):
        return previous

    return SectionRevision(
        number=previous.number + 1,
        snapshot=snapshot,
    )
