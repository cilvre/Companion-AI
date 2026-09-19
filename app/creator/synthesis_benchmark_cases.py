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
    question_overrides=None,
):
    question_overrides = dict(
        question_overrides or {}
    )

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
    used_question_ids = set()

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

            if (
                question.id
                in question_overrides
            ):
                session.answer_question(
                    question.id,
                    question_overrides[
                        question.id
                    ],
                )

                used_question_ids.add(
                    question.id
                )

                continue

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


    unused_question_ids = (
        set(
            question_overrides
        )
        - used_question_ids
    )

    if unused_question_ids:
        question_id = sorted(
            unused_question_ids
        )[0]

        raise RuntimeError(
            "Benchmark question override "
            "does not map to a visible "
            "production question: "
            f"{question_id!r}"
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


STARTING_CONTEXT_CANARY_ANSWERS = (
    (
        "starting_relationship",
        "something_else",
    ),
    (
        "starting_relationship_other",
        (
            "CTX-STATE-419: They know each other "
            "from a monthly midnight map exchange "
            "but have never met in person."
        ),
    ),
    (
        "initial_user_facts",
        (
            "CTX-USER-831: The user keeps a cobalt "
            "ticket stub inside a green notebook."
        ),
    ),
    (
        "initial_companion_facts",
        (
            "CTX-COMPANION-572: The companion repairs "
            "antique barometers on rainy Sundays."
        ),
    ),
    (
        "shared_history",
        (
            "CTX-HISTORY-264: They once disagreed "
            "about whether a violet lighthouse "
            "belonged on an old map."
        ),
    ),
    (
        "ongoing_shared_context",
        (
            "CTX-ONGOING-705: They are currently "
            "cataloging six fictional islands "
            "from the same atlas."
        ),
    ),
    (
        "additional_user_context",
        (
            "CTX-USER-CURRENT-948: The user is "
            "deciding whether to restore a red "
            "canoe named Lantern."
        ),
    ),
)


CROSS_DOMAIN_CANARY_SPECS = (
    (
        "identity",
        "essential_identity_detail",
        (
            "ORCHID-731: They distrust praise "
            "offered before the work is finished."
        ),
    ),
    (
        "personality",
        "distinctive_personality",
        (
            "QUARTZ-284: When uncertain, they line "
            "up three explanations before choosing one."
        ),
    ),
    (
        "conversation",
        "distinctive_conversation",
        (
            "HARBOR-516: They sometimes use "
            "hinge-and-weather analogies when "
            "explaining a difficult idea."
        ),
    ),
    (
        "relationship",
        "distinctive_relationship",
        (
            "VELVET-903: They show trust by sharing "
            "unfinished thoughts while still protecting "
            "private time."
        ),
    ),
    (
        "inner_life",
        "distinctive_inner_life",
        (
            "ATLAS-642: They privately collect "
            "obsolete transit diagrams and annotate "
            "the typography."
        ),
    ),
    (
        "presentation",
        "distinctive_voice",
        (
            "CINDER-157: Their voice becomes almost "
            "whisper-quiet before a sharply clipped "
            "amused remark."
        ),
    ),
)


PRESENTATION_ISOLATION_CANARY = (
    "VOICE-ONLY-482: Their voice gets softer, "
    "lower, and more clipped when they are amused."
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
    _resolved_case(
        case_id="starting_context_canaries",
        display_name="Iris",
        identity_summary=(
            "A thoughtful, self-directed person who "
            "likes examining difficult questions "
            "carefully before reaching conclusions."
        ),
        semantic_overrides={
            "presentation.vocal_presentation": (
                "feminine"
            ),
        },
        question_overrides=dict(
            STARTING_CONTEXT_CANARY_ANSWERS
        ),
    ),
    _resolved_case(
        case_id="relationship_without_history",
        display_name="Selene",
        identity_summary=(
            "A warm, strongly independent person who "
            "cares deeply about others while retaining "
            "their own judgment, interests, and space."
        ),
        semantic_overrides={
            "persona.relationship.closeness": 5,
            "persona.relationship.affection": 5,
            "persona.relationship.reassurance": 1,
            "persona.relationship.challenge": 5,
            "persona.relationship.autonomy": 5,
            (
                "persona.relationship."
                "relational_initiative"
            ): 5,
            "presentation.vocal_presentation": (
                "feminine"
            ),
        },
        question_overrides={
            "starting_relationship": (
                "first_meeting"
            ),
            "distinctive_relationship": (
                "They can become deeply affectionate "
                "while still treating disagreement and "
                "time apart as ordinary parts of closeness."
            ),
        },
    ),
    _resolved_case(
        case_id="cross_domain_canaries",
        display_name="Keira",
        identity_summary=(
            "A curious, observant person with several "
            "strong interests and a habit of noticing "
            "small details other people overlook."
        ),
        semantic_overrides={
            "presentation.vocal_presentation": (
                "feminine"
            ),
        },
        question_overrides={
            question_id: canary
            for (
                _output,
                question_id,
                canary,
            )
            in CROSS_DOMAIN_CANARY_SPECS
        },
    ),
    _resolved_case(
        case_id="tension_preservation",
        display_name="Rhea",
        identity_summary=(
            "A gentle but confident person who enjoys "
            "warmth and humor without surrendering "
            "independent judgment or honest disagreement."
        ),
        semantic_overrides={
            "persona.temperament.warmth": 5,
            (
                "persona.temperament."
                "emotional_expressiveness"
            ): 2,
            "persona.temperament.confidence": 5,
            "persona.temperament.assertiveness": 4,
            "persona.temperament.curiosity": 4,
            "persona.temperament.playfulness": 4,
            "persona.temperament.optimism": 3,
            "persona.temperament.patience": 4,
            "persona.temperament.spontaneity": 2,
            "persona.temperament.independence": 5,
            "persona.conversation.verbosity": 2,
            "persona.conversation.directness": 5,
            "persona.conversation.initiative": 3,
            (
                "persona.conversation."
                "question_frequency"
            ): 2,
            (
                "persona.conversation."
                "humor_frequency"
            ): 4,
            "persona.conversation.teasing": 3,
            "persona.conversation.formality": 2,
            (
                "persona.conversation."
                "emotional_reflection"
            ): 2,
            "persona.relationship.closeness": 5,
            "persona.relationship.affection": 4,
            "persona.relationship.reassurance": 1,
            "persona.relationship.challenge": 5,
            "persona.relationship.autonomy": 5,
            (
                "persona.relationship."
                "relational_initiative"
            ): 3,
            "presentation.vocal_presentation": (
                "feminine"
            ),
        },
        question_overrides={
            "distinctive_personality": (
                "They are gentle in manner and quick "
                "to laugh, but stubborn about conclusions "
                "they have reasoned through carefully."
            ),
            "distinctive_relationship": (
                "They can be deeply affectionate and "
                "still refuse to agree merely to restore "
                "harmony."
            ),
        },
    ),
    _resolved_case(
        case_id="presentation_isolation",
        display_name="Avery",
        identity_summary=(
            "A balanced, practical person who notices "
            "details, enjoys learning, and usually "
            "approaches unfamiliar situations calmly."
        ),
        semantic_overrides={
            "presentation.vocal_presentation": (
                "feminine"
            ),
            "presentation.vocal_energy": 2,
        },
        question_overrides={
            "distinctive_voice": (
                PRESENTATION_ISOLATION_CANARY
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
