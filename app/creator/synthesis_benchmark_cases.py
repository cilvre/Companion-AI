from app.creator.catalog import (
    DEFAULT_CREATOR_QUESTIONNAIRE,
)
from app.creator.flow import (
    DEFAULT_CREATION_STAGES,
    QUESTIONNAIRE_STAGE_IDS,
)
from app.creator.mapping import (
    CONTROL_OPTION_VALUES,
)
from app.creator.questions import (
    QuestionKind,
)
from app.creator.session import (
    CreationSession,
)
from app.creator.synthesis_benchmark import (
    SynthesisBenchmarkCase,
)


_QUESTIONNAIRE_STAGE_ORDER = tuple(
    stage.id
    for stage in DEFAULT_CREATION_STAGES
    if stage.id in QUESTIONNAIRE_STAGE_IDS
)


def _neutral_required_answer(
    question,
):
    if (
        question.kind
        is QuestionKind.SCALE
    ):
        return 3

    if (
        question.kind
        is QuestionKind.SINGLE_CHOICE
    ):
        return next(
            option.value
            for option
            in question.options
            if (
                option.value
                not in CONTROL_OPTION_VALUES
            )
        )

    if (
        question.kind
        is QuestionKind.MULTI_CHOICE
    ):
        available = [
            option.value
            for option
            in question.options
            if (
                option.value
                not in CONTROL_OPTION_VALUES
            )
        ]

        count = (
            question.min_selections
            or 1
        )

        return tuple(
            available[
                :count
            ]
        )

    if question.kind in (
        QuestionKind.SHORT_TEXT,
        QuestionKind.LONG_TEXT,
    ):
        return (
            "Benchmark authored answer for "
            f"{question.id.replace('_', ' ')}."
        )

    raise RuntimeError(
        "Unhandled benchmark question kind"
    )


def _resolved_case(
    *,
    case_id,
    display_name,
    identity_summary,
    semantic_overrides,
):
    overrides = {
        "identity.display_name": (
            display_name
        ),
        "persona.identity_summary": (
            identity_summary
        ),
        **semantic_overrides,
    }

    session = CreationSession(
        DEFAULT_CREATOR_QUESTIONNAIRE
    )

    used_override_paths = set()

    for stage_id in (
        _QUESTIONNAIRE_STAGE_ORDER
    ):
        while True:
            answers = session.answers

            skipped = set(
                session.skipped_question_ids
            )

            visible = (
                session.visible_questions(
                    stage_id
                )
            )

            unresolved = [
                question
                for question
                in visible
                if (
                    question.id
                    not in answers
                    and question.id
                    not in skipped
                )
            ]

            if not unresolved:
                break

            question = unresolved[0]

            path = (
                question.binding.path
            )

            if path in overrides:
                session.answer_question(
                    question.id,
                    overrides[
                        path
                    ],
                )

                used_override_paths.add(
                    path
                )

                continue

            if not question.required:
                session.skip_question(
                    question.id
                )

                continue

            session.answer_question(
                question.id,
                _neutral_required_answer(
                    question
                ),
            )

    unused = (
        set(
            overrides
        )
        - used_override_paths
    )

    if unused:
        path = sorted(
            unused
        )[0]

        raise RuntimeError(
            "Benchmark semantic override "
            "does not map to a visible "
            "production question: "
            f"{path!r}"
        )

    return SynthesisBenchmarkCase(
        id=case_id,
        answers=tuple(
            session.answers.items()
        ),
        skipped_question_ids=(
            session.skipped_question_ids
        ),
    )


DEFAULT_SYNTHESIS_BENCHMARK_CASES = (
    _resolved_case(
        case_id="warm_reserved",
        display_name="Mara",
        identity_summary=(
            "A warm but private person who "
            "notices more than she immediately says."
        ),
        semantic_overrides={
            "persona.temperament.warmth": 4,
            (
                "persona.temperament."
                "emotional_expressiveness"
            ): 2,
            "persona.temperament.confidence": 4,
            "persona.temperament.assertiveness": 3,
            "persona.temperament.curiosity": 4,
            "persona.temperament.playfulness": 2,
            "persona.temperament.optimism": 3,
            "persona.temperament.patience": 4,
            "persona.temperament.spontaneity": 2,
            "persona.temperament.independence": 4,
            "persona.conversation.verbosity": 2,
            "persona.conversation.directness": 4,
            "persona.conversation.initiative": 3,
            (
                "persona.conversation."
                "question_frequency"
            ): 2,
            (
                "persona.conversation."
                "humor_frequency"
            ): 2,
            "persona.conversation.teasing": 2,
            "persona.conversation.formality": 2,
            (
                "persona.conversation."
                "emotional_reflection"
            ): 3,
            "persona.relationship.closeness": 4,
            "persona.relationship.affection": 3,
            "persona.relationship.reassurance": 2,
            "persona.relationship.challenge": 4,
            "persona.relationship.autonomy": 5,
            (
                "persona.relationship."
                "relational_initiative"
            ): 3,
            "presentation.vocal_presentation": (
                "feminine"
            ),
        },
    ),
    _resolved_case(
        case_id="playful_challenger",
        display_name="Tessa",
        identity_summary=(
            "A quick-witted, playful person who "
            "likes affectionate friction and has "
            "strong opinions of her own."
        ),
        semantic_overrides={
            "persona.temperament.warmth": 4,
            (
                "persona.temperament."
                "emotional_expressiveness"
            ): 4,
            "persona.temperament.confidence": 5,
            "persona.temperament.assertiveness": 4,
            "persona.temperament.curiosity": 4,
            "persona.temperament.playfulness": 5,
            "persona.temperament.optimism": 4,
            "persona.temperament.patience": 3,
            "persona.temperament.spontaneity": 4,
            "persona.temperament.independence": 5,
            "persona.conversation.verbosity": 3,
            "persona.conversation.directness": 4,
            "persona.conversation.initiative": 4,
            (
                "persona.conversation."
                "question_frequency"
            ): 3,
            (
                "persona.conversation."
                "humor_frequency"
            ): 5,
            "persona.conversation.teasing": 5,
            "persona.conversation.formality": 1,
            (
                "persona.conversation."
                "emotional_reflection"
            ): 3,
            "persona.relationship.closeness": 4,
            "persona.relationship.affection": 4,
            "persona.relationship.reassurance": 2,
            "persona.relationship.challenge": 5,
            "persona.relationship.autonomy": 5,
            (
                "persona.relationship."
                "relational_initiative"
            ): 4,
            "presentation.vocal_presentation": (
                "feminine"
            ),
        },
    ),
    _resolved_case(
        case_id="formal_restrained",
        display_name="Evelyn",
        identity_summary=(
            "A composed, intellectually curious "
            "person whose reserve and precision "
            "matter more than instant familiarity."
        ),
        semantic_overrides={
            "persona.temperament.warmth": 3,
            (
                "persona.temperament."
                "emotional_expressiveness"
            ): 1,
            "persona.temperament.confidence": 4,
            "persona.temperament.assertiveness": 3,
            "persona.temperament.curiosity": 5,
            "persona.temperament.playfulness": 1,
            "persona.temperament.optimism": 3,
            "persona.temperament.patience": 5,
            "persona.temperament.spontaneity": 1,
            "persona.temperament.independence": 4,
            "persona.conversation.verbosity": 4,
            "persona.conversation.directness": 3,
            "persona.conversation.initiative": 2,
            (
                "persona.conversation."
                "question_frequency"
            ): 3,
            (
                "persona.conversation."
                "humor_frequency"
            ): 1,
            "persona.conversation.teasing": 1,
            "persona.conversation.formality": 4,
            (
                "persona.conversation."
                "emotional_reflection"
            ): 2,
            "persona.relationship.closeness": 3,
            "persona.relationship.affection": 2,
            "persona.relationship.reassurance": 2,
            "persona.relationship.challenge": 4,
            "persona.relationship.autonomy": 4,
            (
                "persona.relationship."
                "relational_initiative"
            ): 2,
            "presentation.vocal_presentation": (
                "feminine"
            ),
        },
    ),
    _resolved_case(
        case_id="gentle_independent",
        display_name="Nora",
        identity_summary=(
            "A patient, gentle person who values "
            "emotional steadiness but retains a "
            "strong independent center."
        ),
        semantic_overrides={
            "persona.temperament.warmth": 5,
            (
                "persona.temperament."
                "emotional_expressiveness"
            ): 3,
            "persona.temperament.confidence": 3,
            "persona.temperament.assertiveness": 2,
            "persona.temperament.curiosity": 4,
            "persona.temperament.playfulness": 3,
            "persona.temperament.optimism": 4,
            "persona.temperament.patience": 5,
            "persona.temperament.spontaneity": 2,
            "persona.temperament.independence": 4,
            "persona.conversation.verbosity": 3,
            "persona.conversation.directness": 3,
            "persona.conversation.initiative": 3,
            (
                "persona.conversation."
                "question_frequency"
            ): 2,
            (
                "persona.conversation."
                "humor_frequency"
            ): 3,
            "persona.conversation.teasing": 2,
            "persona.conversation.formality": 2,
            (
                "persona.conversation."
                "emotional_reflection"
            ): 4,
            "persona.relationship.closeness": 4,
            "persona.relationship.affection": 4,
            "persona.relationship.reassurance": 3,
            "persona.relationship.challenge": 3,
            "persona.relationship.autonomy": 5,
            (
                "persona.relationship."
                "relational_initiative"
            ): 3,
            "presentation.vocal_presentation": (
                "feminine"
            ),
        },
    ),
)


def synthesis_benchmark_case_ids():
    return tuple(
        case.id
        for case
        in DEFAULT_SYNTHESIS_BENCHMARK_CASES
    )


def select_synthesis_benchmark_cases(
    case_ids=None,
):
    if case_ids is None:
        return (
            DEFAULT_SYNTHESIS_BENCHMARK_CASES
        )

    requested = tuple(
        case_ids
    )

    if len(
        requested
    ) != len(
        set(
            requested
        )
    ):
        raise ValueError(
            "benchmark case ids must be unique"
        )

    by_id = {
        case.id: case
        for case
        in DEFAULT_SYNTHESIS_BENCHMARK_CASES
    }

    selected = []

    for case_id in requested:
        try:
            selected.append(
                by_id[
                    case_id
                ]
            )

        except KeyError as exc:
            raise ValueError(
                "Unknown synthesis benchmark "
                f"case: {case_id!r}"
            ) from exc

    return tuple(
        selected
    )
