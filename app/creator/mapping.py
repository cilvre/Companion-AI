from collections.abc import Mapping

from app.creator.draft import (
    CompanionCreationDraft,
    PresentationBlueprint,
    StartingContextBlueprint,
)
from app.creator.persona import (
    ConversationProfile,
    InnerLifeProfile,
    PersonaBlueprint,
    PersonaLevel,
    RelationshipProfile,
    TemperamentProfile,
)
from app.creator.questions import (
    BindingMode,
    QuestionnaireDefinition,
    QuestionKind,
    question_is_visible,
)
from app.creator.section_ownership import validate_binding_owner
from app.creator.session import (
    CreationSession,
    validate_question_answer,
)


CONTROL_OPTION_VALUES = frozenset(
    {
        "something_else",
        "none_fit",
    }
)


_LEVEL_PATHS = frozenset(
    {
        "persona.temperament.warmth",
        "persona.temperament.emotional_expressiveness",
        "persona.temperament.confidence",
        "persona.temperament.assertiveness",
        "persona.temperament.curiosity",
        "persona.temperament.playfulness",
        "persona.temperament.optimism",
        "persona.temperament.patience",
        "persona.temperament.spontaneity",
        "persona.temperament.independence",
        "persona.conversation.verbosity",
        "persona.conversation.directness",
        "persona.conversation.initiative",
        "persona.conversation.question_frequency",
        "persona.conversation.humor_frequency",
        "persona.conversation.teasing",
        "persona.conversation.formality",
        "persona.conversation.emotional_reflection",
        "persona.relationship.closeness",
        "persona.relationship.affection",
        "persona.relationship.reassurance",
        "persona.relationship.challenge",
        "persona.relationship.autonomy",
        "persona.relationship.relational_initiative",
        "presentation.vocal_energy",
    }
)


_SCALAR_TEXT_PATHS = frozenset(
    {
        "identity.display_name",
        "persona.identity_summary",
        "presentation.vocal_presentation",
        "presentation.speaking_pace",
        "presentation.accent_notes",
        "context.relationship_state",
    }
)


_COLLECTION_PATHS = frozenset(
    {
        "persona.temperament.presence_traits",
        "persona.temperament.traits",
        "persona.temperament.notes",
        "persona.conversation.style_notes",
        "persona.conversation.language_preferences",
        "persona.relationship.guidance",
        "persona.relationship.boundaries",
        "persona.inner_life.values",
        "persona.inner_life.motivations",
        "persona.inner_life.interest_themes",
        "persona.inner_life.preferences",
        "persona.inner_life.quirks",
        "persona.inner_life.notes",
        "persona.identity_notes",
        "presentation.voice_qualities",
        "presentation.notes",
        "context.user_facts",
        "context.companion_facts",
        "context.shared_history",
        "context.shared_context",
    }
)


SUPPORTED_BINDING_PATHS = frozenset(
    _LEVEL_PATHS
    | _SCALAR_TEXT_PATHS
    | _COLLECTION_PATHS
)


class QuestionnaireMappingError(ValueError):
    pass


def validate_semantic_binding_value(
    path,
    value,
):
    """
    Validate one final mapped binding value by its declared path type.

    This validates the semantic representation consumed after questionnaire
    token interpretation; it does not validate raw questionnaire answers.
    """

    if path not in SUPPORTED_BINDING_PATHS:
        raise QuestionnaireMappingError(
            "Unsupported questionnaire binding path: "
            f"{path!r}"
        )

    if path in _LEVEL_PATHS:
        if not isinstance(
            value,
            PersonaLevel,
        ):
            raise TypeError(
                f"{path!r} requires a PersonaLevel"
            )

        return

    if path in _SCALAR_TEXT_PATHS:
        if (
            path
            == "presentation.accent_notes"
            and value is None
        ):
            return

        if (
            not isinstance(
                value,
                str,
            )
            or not value.strip()
        ):
            raise TypeError(
                f"{path!r} requires nonblank text"
            )

        return

    if path in _COLLECTION_PATHS:
        if not isinstance(
            value,
            tuple,
        ):
            raise TypeError(
                f"{path!r} requires an immutable "
                "tuple of strings"
            )

        if not all(
            isinstance(
                item,
                str,
            )
            and item.strip()
            for item
            in value
        ):
            raise TypeError(
                f"{path!r} must contain only "
                "nonblank strings"
            )

        return

    raise QuestionnaireMappingError(
        "Unhandled semantic binding path: "
        f"{path!r}"
    )


def _option_label(
    question,
    value,
):
    for option in question.options:
        if option.value == value:
            return option.label

    raise QuestionnaireMappingError(
        "Question answer references an unknown "
        f"option for {question.id!r}: {value!r}"
    )


def _validate_binding_paths(
    questionnaire,
):
    for question in questionnaire.questions:
        path = question.binding.path

        if path not in SUPPORTED_BINDING_PATHS:
            raise QuestionnaireMappingError(
                "Unsupported questionnaire binding path: "
                f"{path!r}"
            )

        try:
            validate_binding_owner(question.stage_id, path)
        except ValueError as exc:
            raise QuestionnaireMappingError(str(exc)) from exc


def _normalize_question_subset(
    questionnaire,
    questions,
    answers,
    skipped_question_ids,
    *,
    required_stage_id=None,
):
    """
    Validate and normalize a resolved ordered subset of questionnaire questions.

    Conditions are evaluated from normalized answer tokens exactly as they are
    for the full questionnaire. When required_stage_id is supplied, condition
    dependencies must remain inside that stage so partial-stage evaluation
    cannot silently depend on missing external state.
    """

    if not isinstance(
        questionnaire,
        QuestionnaireDefinition,
    ):
        raise TypeError(
            "questionnaire must be a QuestionnaireDefinition"
        )

    questions = tuple(
        questions
    )

    if not isinstance(
        answers,
        Mapping,
    ):
        raise TypeError(
            "answers must be a mapping"
        )

    answers = dict(
        answers
    )

    skipped = set(
        skipped_question_ids
    )

    question_ids = {
        question.id
        for question
        in questions
    }

    unknown_answers = (
        set(
            answers
        )
        - question_ids
    )

    if unknown_answers:
        question_id = sorted(
            unknown_answers
        )[0]

        raise QuestionnaireMappingError(
            "Unknown questionnaire answer id "
            "for this question set: "
            f"{question_id!r}"
        )

    unknown_skips = (
        skipped
        - question_ids
    )

    if unknown_skips:
        question_id = sorted(
            unknown_skips
        )[0]

        raise QuestionnaireMappingError(
            "Unknown skipped question id "
            "for this question set: "
            f"{question_id!r}"
        )

    conflicts = (
        set(
            answers
        )
        & skipped
    )

    if conflicts:
        question_id = sorted(
            conflicts
        )[0]

        raise QuestionnaireMappingError(
            "Question cannot be both answered "
            "and skipped: "
            f"{question_id!r}"
        )

    normalized = {}

    for question in questions:
        if required_stage_id is not None:
            if (
                question.stage_id
                != required_stage_id
            ):
                raise QuestionnaireMappingError(
                    "Stage mapping received a question "
                    "from another stage: "
                    f"{question.id!r}"
                )

            if question.condition is not None:
                controller = (
                    questionnaire.question(
                        question.condition.question_id
                    )
                )

                if (
                    controller.stage_id
                    != required_stage_id
                ):
                    raise QuestionnaireMappingError(
                        "Conditional question "
                        f"{question.id!r} depends on "
                        "a question from another stage"
                    )

        visible = question_is_visible(
            question,
            normalized,
        )

        has_answer = (
            question.id
            in answers
        )

        is_skipped = (
            question.id
            in skipped
        )

        if not visible:
            if has_answer:
                raise QuestionnaireMappingError(
                    "Hidden question has a stale answer: "
                    f"{question.id!r}"
                )

            if is_skipped:
                raise QuestionnaireMappingError(
                    "Hidden question has stale skip state: "
                    f"{question.id!r}"
                )

            continue

        if has_answer:
            normalized[
                question.id
            ] = validate_question_answer(
                question,
                answers[
                    question.id
                ],
            )

            continue

        if is_skipped:
            if question.required:
                raise QuestionnaireMappingError(
                    "Required question cannot be skipped: "
                    f"{question.id!r}"
                )

            continue

        raise QuestionnaireMappingError(
            "Visible question is unresolved: "
            f"{question.id!r}"
        )

    return normalized


def _normalize_resolved_answers(
    questionnaire,
    answers,
    skipped_question_ids,
):
    return _normalize_question_subset(
        questionnaire,
        questionnaire.questions,
        answers,
        skipped_question_ids,
    )


def _map_answer_value(
    question,
    value,
):
    if question.kind is QuestionKind.SCALE:
        try:
            return PersonaLevel(
                value
            )
        except ValueError as exc:
            raise QuestionnaireMappingError(
                "Scale answer could not be converted "
                f"to PersonaLevel for {question.id!r}"
            ) from exc

    if (
        question.kind
        is QuestionKind.SINGLE_CHOICE
    ):
        if value in CONTROL_OPTION_VALUES:
            return None

        return _option_label(
            question,
            value,
        )

    if (
        question.kind
        is QuestionKind.MULTI_CHOICE
    ):
        return tuple(
            _option_label(
                question,
                selected,
            )
            for selected in value
            if selected
            not in CONTROL_OPTION_VALUES
        )

    if question.kind in (
        QuestionKind.SHORT_TEXT,
        QuestionKind.LONG_TEXT,
    ):
        return value

    raise QuestionnaireMappingError(
        "Unhandled question kind: "
        f"{question.kind!r}"
    )


def _append_unique(
    existing,
    incoming,
):
    result = list(
        existing
    )

    seen = set(
        result
    )

    for value in incoming:
        if value in seen:
            continue

        seen.add(
            value
        )

        result.append(
            value
        )

    return tuple(
        result
    )


def _apply_binding(
    mapped,
    question,
    value,
):
    path = question.binding.path
    mode = question.binding.mode

    if path in _LEVEL_PATHS:
        if mode is not BindingMode.REPLACE:
            raise QuestionnaireMappingError(
                "Level binding must use replace mode: "
                f"{path!r}"
            )

        if not isinstance(
            value,
            PersonaLevel,
        ):
            raise QuestionnaireMappingError(
                "Level binding did not receive "
                f"a PersonaLevel: {path!r}"
            )

        mapped[path] = value
        return

    if path in _SCALAR_TEXT_PATHS:
        if mode is not BindingMode.REPLACE:
            raise QuestionnaireMappingError(
                "Scalar binding must use replace mode: "
                f"{path!r}"
            )

        # A control choice such as "something_else" contributes no
        # semantic value. Its conditional freeform follow-up replaces
        # the same binding later in questionnaire order.
        if value is None:
            return

        if not isinstance(
            value,
            str,
        ):
            raise QuestionnaireMappingError(
                "Scalar binding did not receive text: "
                f"{path!r}"
            )

        mapped[path] = value
        return

    if path in _COLLECTION_PATHS:
        if value is None:
            return

        if isinstance(
            value,
            str,
        ):
            incoming = (
                value,
            )
        elif isinstance(
            value,
            tuple,
        ):
            incoming = value
        else:
            raise QuestionnaireMappingError(
                "Collection binding received "
                f"unsupported value for {path!r}"
            )

        if not all(
            isinstance(
                item,
                str,
            )
            for item in incoming
        ):
            raise QuestionnaireMappingError(
                "Collection binding must contain text: "
                f"{path!r}"
            )

        if mode is BindingMode.REPLACE:
            mapped[path] = tuple(
                incoming
            )
            return

        if mode is BindingMode.EXTEND:
            mapped[path] = _append_unique(
                mapped.get(
                    path,
                    (),
                ),
                incoming,
            )
            return

        raise QuestionnaireMappingError(
            "Unsupported binding mode: "
            f"{mode!r}"
        )

    raise QuestionnaireMappingError(
        "Unsupported questionnaire binding path: "
        f"{path!r}"
    )


def _map_normalized_answers(
    questions,
    normalized,
):
    mapped = {}

    for question in questions:
        if question.id not in normalized:
            continue

        semantic_value = _map_answer_value(
            question,
            normalized[
                question.id
            ],
        )

        _apply_binding(
            mapped,
            question,
            semantic_value,
        )

    return mapped


def map_questionnaire_stage_answers(
    questionnaire,
    stage_id,
    answers,
    *,
    skipped_question_ids=(),
):
    """
    Map one fully resolved questionnaire stage into semantic binding values.

    The returned mapping contains only paths owned by that stage. Conditions
    must depend only on earlier questions in the same stage.
    """

    if not isinstance(
        questionnaire,
        QuestionnaireDefinition,
    ):
        raise TypeError(
            "questionnaire must be a QuestionnaireDefinition"
        )

    if not isinstance(
        stage_id,
        str,
    ):
        raise TypeError(
            "stage_id must be a string"
        )

    _validate_binding_paths(
        questionnaire
    )

    questions = (
        questionnaire.questions_for_stage(
            stage_id
        )
    )

    if not questions:
        raise QuestionnaireMappingError(
            "Questionnaire contains no questions "
            f"for stage {stage_id!r}"
        )

    normalized = (
        _normalize_question_subset(
            questionnaire,
            questions,
            answers,
            skipped_question_ids,
            required_stage_id=stage_id,
        )
    )

    return _map_normalized_answers(
        questions,
        normalized,
    )


def _require(
    mapped,
    path,
):
    if path not in mapped:
        raise QuestionnaireMappingError(
            "Mapped questionnaire is missing "
            f"required binding: {path!r}"
        )

    return mapped[
        path
    ]


def map_questionnaire_answers(
    questionnaire,
    answers,
    *,
    skipped_question_ids=(),
):
    """
    Convert a fully resolved questionnaire into a typed creation draft.

    This function is deterministic. It performs no LLM synthesis,
    persistence, memory writes, file handling, or speech-backend work.
    """

    _validate_binding_paths(
        questionnaire
    )

    normalized = _normalize_resolved_answers(
        questionnaire,
        answers,
        skipped_question_ids,
    )

    mapped = _map_normalized_answers(
        questionnaire.questions,
        normalized,
    )

    temperament = TemperamentProfile(
        warmth=_require(
            mapped,
            "persona.temperament.warmth",
        ),
        emotional_expressiveness=_require(
            mapped,
            (
                "persona.temperament."
                "emotional_expressiveness"
            ),
        ),
        confidence=_require(
            mapped,
            "persona.temperament.confidence",
        ),
        assertiveness=_require(
            mapped,
            "persona.temperament.assertiveness",
        ),
        curiosity=_require(
            mapped,
            "persona.temperament.curiosity",
        ),
        playfulness=_require(
            mapped,
            "persona.temperament.playfulness",
        ),
        optimism=_require(
            mapped,
            "persona.temperament.optimism",
        ),
        patience=_require(
            mapped,
            "persona.temperament.patience",
        ),
        spontaneity=_require(
            mapped,
            "persona.temperament.spontaneity",
        ),
        independence=_require(
            mapped,
            "persona.temperament.independence",
        ),
        presence_traits=mapped.get(
            "persona.temperament.presence_traits",
            (),
        ),
        traits=mapped.get(
            "persona.temperament.traits",
            (),
        ),
        notes=mapped.get(
            "persona.temperament.notes",
            (),
        ),
    )

    conversation = ConversationProfile(
        verbosity=_require(
            mapped,
            "persona.conversation.verbosity",
        ),
        directness=_require(
            mapped,
            "persona.conversation.directness",
        ),
        initiative=_require(
            mapped,
            "persona.conversation.initiative",
        ),
        question_frequency=_require(
            mapped,
            "persona.conversation.question_frequency",
        ),
        humor_frequency=_require(
            mapped,
            "persona.conversation.humor_frequency",
        ),
        teasing=_require(
            mapped,
            "persona.conversation.teasing",
        ),
        formality=_require(
            mapped,
            "persona.conversation.formality",
        ),
        emotional_reflection=_require(
            mapped,
            (
                "persona.conversation."
                "emotional_reflection"
            ),
        ),
        style_notes=mapped.get(
            "persona.conversation.style_notes",
            (),
        ),
        language_preferences=mapped.get(
            "persona.conversation.language_preferences",
            (),
        ),
    )

    relationship = RelationshipProfile(
        closeness=_require(
            mapped,
            "persona.relationship.closeness",
        ),
        affection=_require(
            mapped,
            "persona.relationship.affection",
        ),
        reassurance=_require(
            mapped,
            "persona.relationship.reassurance",
        ),
        challenge=_require(
            mapped,
            "persona.relationship.challenge",
        ),
        autonomy=_require(
            mapped,
            "persona.relationship.autonomy",
        ),
        relational_initiative=_require(
            mapped,
            (
                "persona.relationship."
                "relational_initiative"
            ),
        ),
        guidance=mapped.get(
            "persona.relationship.guidance",
            (),
        ),
        boundaries=mapped.get(
            "persona.relationship.boundaries",
            (),
        ),
    )

    inner_life = InnerLifeProfile(
        values=mapped.get(
            "persona.inner_life.values",
            (),
        ),
        motivations=mapped.get(
            "persona.inner_life.motivations",
            (),
        ),
        interest_themes=mapped.get(
            "persona.inner_life.interest_themes",
            (),
        ),
        preferences=mapped.get(
            "persona.inner_life.preferences",
            (),
        ),
        quirks=mapped.get(
            "persona.inner_life.quirks",
            (),
        ),
        notes=mapped.get(
            "persona.inner_life.notes",
            (),
        ),
    )

    persona = PersonaBlueprint(
        identity_summary=_require(
            mapped,
            "persona.identity_summary",
        ),
        temperament=temperament,
        conversation=conversation,
        relationship=relationship,
        inner_life=inner_life,
        identity_notes=mapped.get(
            "persona.identity_notes",
            (),
        ),
    )

    presentation = PresentationBlueprint(
        vocal_presentation=_require(
            mapped,
            "presentation.vocal_presentation",
        ),
        voice_qualities=_require(
            mapped,
            "presentation.voice_qualities",
        ),
        vocal_energy=_require(
            mapped,
            "presentation.vocal_energy",
        ),
        speaking_pace=_require(
            mapped,
            "presentation.speaking_pace",
        ),
        accent_notes=mapped.get(
            "presentation.accent_notes"
        ),
        notes=mapped.get(
            "presentation.notes",
            (),
        ),
    )

    context = StartingContextBlueprint(
        relationship_state=_require(
            mapped,
            "context.relationship_state",
        ),
        user_facts=mapped.get(
            "context.user_facts",
            (),
        ),
        companion_facts=mapped.get(
            "context.companion_facts",
            (),
        ),
        shared_history=mapped.get(
            "context.shared_history",
            (),
        ),
        shared_context=mapped.get(
            "context.shared_context",
            (),
        ),
    )

    return CompanionCreationDraft(
        display_name=_require(
            mapped,
            "identity.display_name",
        ),
        persona=persona,
        presentation=presentation,
        context=context,
    )


def map_creation_session(
    session,
):
    if not isinstance(
        session,
        CreationSession,
    ):
        raise TypeError(
            "session must be a CreationSession"
        )

    return map_questionnaire_answers(
        session.questionnaire,
        session.answers,
        skipped_question_ids=(
            session.skipped_question_ids
        ),
    )
