from collections.abc import Mapping
from dataclasses import dataclass

from app.creator.draft import (
    PresentationBlueprint,
)
from app.creator.mapping import (
    QuestionnaireMappingError,
    map_questionnaire_stage_answers,
    validate_semantic_binding_value,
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
    QuestionnaireDefinition,
)
from app.creator.section_ownership import (
    SYNTHESIS_INPUT_PATHS,
    SynthesisOutput,
    binding_owner,
    synthesis_outputs_for_path,
    synthesis_outputs_for_stage,
)
from app.creator.section_revision import (
    SectionRevision,
)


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


def _clean_revision_number(
    value,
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
        or value < 1
    ):
        raise ValueError(
            "revision_number must be "
            "a positive integer"
        )

    return value


@dataclass(
    frozen=True,
)
class SemanticBinding:
    """
    One final semantic value supplied to synthesis.

    Values here are already past questionnaire-token interpretation and
    canonical domain-model normalization.
    """

    path: str
    value: (
        str
        | PersonaLevel
        | tuple[str, ...]
        | None
    )

    __hash__ = None

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.path,
            str,
        ):
            raise TypeError(
                "binding path must be a string"
            )

        path = self.path.strip()

        if not path:
            raise ValueError(
                "binding path is required"
            )

        binding_owner(
            path
        )

        validate_semantic_binding_value(
            path,
            self.value,
        )

        object.__setattr__(
            self,
            "path",
            path,
        )


@dataclass(
    frozen=True,
)
class StageInputProjection:
    """
    Semantic contribution from one confirmed questionnaire-stage revision.
    """

    stage_id: str
    revision_number: int
    bindings: tuple[
        SemanticBinding,
        ...,
    ]

    __hash__ = None

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.stage_id,
            str,
        ):
            raise TypeError(
                "stage_id must be a string"
            )

        stage_id = (
            self.stage_id.strip()
        )

        synthesis_outputs_for_stage(
            stage_id
        )

        revision_number = (
            _clean_revision_number(
                self.revision_number
            )
        )

        if not isinstance(
            self.bindings,
            tuple,
        ):
            raise TypeError(
                "bindings must be an "
                "immutable tuple"
            )

        cleaned = []

        for binding in self.bindings:
            if not isinstance(
                binding,
                SemanticBinding,
            ):
                raise TypeError(
                    "bindings must contain "
                    "SemanticBinding values"
                )

            owner = binding_owner(
                binding.path
            )

            if owner != stage_id:
                raise ValueError(
                    f"Binding path {binding.path!r} "
                    f"belongs to stage {owner!r}, "
                    f"not {stage_id!r}"
                )

            cleaned.append(
                binding
            )

        paths = [
            binding.path
            for binding
            in cleaned
        ]

        if len(
            paths
        ) != len(
            set(
                paths
            )
        ):
            raise ValueError(
                "stage projection contains "
                "duplicate binding paths"
            )

        object.__setattr__(
            self,
            "stage_id",
            stage_id,
        )

        object.__setattr__(
            self,
            "revision_number",
            revision_number,
        )

        object.__setattr__(
            self,
            "bindings",
            tuple(
                sorted(
                    cleaned,
                    key=lambda binding: (
                        binding.path
                    ),
                )
            ),
        )

    def semantic_signature(
        self,
    ):
        return (
            self.stage_id,
            tuple(
                (
                    binding.path,
                    binding.value,
                )
                for binding
                in self.bindings
            ),
        )


@dataclass(
    frozen=True,
)
class OutputProvenance:
    """
    Exact semantic inputs that authorized one synthesis output.

    Revision numbers remain available for audit, while same_inputs()
    deliberately ignores them when deciding whether generated content
    is still semantically current.
    """

    output: SynthesisOutput
    sources: tuple[
        StageInputProjection,
        ...,
    ]

    __hash__ = None

    def __post_init__(
        self,
    ):
        output = _clean_output(
            self.output
        )

        if not isinstance(
            self.sources,
            tuple,
        ):
            raise TypeError(
                "sources must be an "
                "immutable tuple"
            )

        sources = []

        for source in self.sources:
            if not isinstance(
                source,
                StageInputProjection,
            ):
                raise TypeError(
                    "sources must contain "
                    "StageInputProjection values"
                )

            sources.append(
                source
            )

        stage_ids = [
            source.stage_id
            for source
            in sources
        ]

        if len(
            stage_ids
        ) != len(
            set(
                stage_ids
            )
        ):
            raise ValueError(
                "output provenance contains "
                "duplicate source stages"
            )

        expected_paths = (
            SYNTHESIS_INPUT_PATHS[
                output
            ]
        )

        expected_stages = {
            binding_owner(
                path
            )
            for path
            in expected_paths
        }

        if set(
            stage_ids
        ) != expected_stages:
            raise ValueError(
                "output provenance does not "
                "contain the required source stages"
            )

        actual_paths = []

        for source in sources:
            for binding in source.bindings:
                if (
                    binding.path
                    not in expected_paths
                ):
                    raise ValueError(
                        f"Binding path "
                        f"{binding.path!r} is not "
                        f"authorized for synthesis "
                        f"output {output.value!r}"
                    )

                actual_paths.append(
                    binding.path
                )

        if len(
            actual_paths
        ) != len(
            set(
                actual_paths
            )
        ):
            raise ValueError(
                "output provenance contains "
                "duplicate binding paths"
            )

        actual_path_set = set(
            actual_paths
        )

        if actual_path_set != set(
            expected_paths
        ):
            missing = sorted(
                set(
                    expected_paths
                )
                - actual_path_set
            )

            raise ValueError(
                "output provenance is missing "
                "required synthesis inputs: "
                + ", ".join(
                    repr(
                        path
                    )
                    for path
                    in missing
                )
            )

        object.__setattr__(
            self,
            "output",
            output,
        )

        object.__setattr__(
            self,
            "sources",
            tuple(
                sorted(
                    sources,
                    key=lambda source: (
                        source.stage_id
                    ),
                )
            ),
        )

    def semantic_signature(
        self,
    ):
        return (
            self.output,
            tuple(
                source.semantic_signature()
                for source
                in self.sources
            ),
        )

    def same_inputs(
        self,
        other,
    ):
        if not isinstance(
            other,
            OutputProvenance,
        ):
            raise TypeError(
                "other must be an "
                "OutputProvenance"
            )

        return (
            self.semantic_signature()
            == other.semantic_signature()
        )

    @property
    def is_empty(
        self,
    ):
        return all(
            binding.value
            in (
                None,
                (),
            )
            for source
            in self.sources
            for binding
            in source.bindings
        )


def _require_mapped(
    mapped,
    path,
):
    if path not in mapped:
        raise QuestionnaireMappingError(
            "Mapped questionnaire stage is "
            "missing required synthesis input: "
            f"{path!r}"
        )

    return mapped[
        path
    ]


def _canonical_output_bindings(
    output,
    mapped,
):
    """
    Normalize mapped values through the same typed domain models that the
    whole-questionnaire mapper ultimately constructs.
    """

    if output is SynthesisOutput.IDENTITY:
        persona = PersonaBlueprint(
            identity_summary=_require_mapped(
                mapped,
                "persona.identity_summary",
            ),
            identity_notes=mapped.get(
                "persona.identity_notes",
                (),
            ),
        )

        return {
            "identity.display_name": (
                _require_mapped(
                    mapped,
                    "identity.display_name",
                )
            ),
            "persona.identity_summary": (
                persona.identity_summary
            ),
            "persona.identity_notes": (
                persona.identity_notes
            ),
        }

    if output is SynthesisOutput.PERSONALITY:
        temperament = TemperamentProfile(
            warmth=_require_mapped(
                mapped,
                "persona.temperament.warmth",
            ),
            emotional_expressiveness=(
                _require_mapped(
                    mapped,
                    (
                        "persona.temperament."
                        "emotional_expressiveness"
                    ),
                )
            ),
            confidence=_require_mapped(
                mapped,
                "persona.temperament.confidence",
            ),
            assertiveness=_require_mapped(
                mapped,
                "persona.temperament.assertiveness",
            ),
            curiosity=_require_mapped(
                mapped,
                "persona.temperament.curiosity",
            ),
            playfulness=_require_mapped(
                mapped,
                "persona.temperament.playfulness",
            ),
            optimism=_require_mapped(
                mapped,
                "persona.temperament.optimism",
            ),
            patience=_require_mapped(
                mapped,
                "persona.temperament.patience",
            ),
            spontaneity=_require_mapped(
                mapped,
                "persona.temperament.spontaneity",
            ),
            independence=_require_mapped(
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

        return {
            (
                "persona.temperament."
                "presence_traits"
            ): temperament.presence_traits,
            (
                "persona.temperament.traits"
            ): temperament.traits,
            (
                "persona.temperament.notes"
            ): temperament.notes,
            (
                "persona.temperament.warmth"
            ): temperament.warmth,
            (
                "persona.temperament."
                "emotional_expressiveness"
            ): temperament.emotional_expressiveness,
            (
                "persona.temperament.confidence"
            ): temperament.confidence,
            (
                "persona.temperament.assertiveness"
            ): temperament.assertiveness,
            (
                "persona.temperament.curiosity"
            ): temperament.curiosity,
            (
                "persona.temperament.playfulness"
            ): temperament.playfulness,
            (
                "persona.temperament.optimism"
            ): temperament.optimism,
            (
                "persona.temperament.patience"
            ): temperament.patience,
            (
                "persona.temperament.spontaneity"
            ): temperament.spontaneity,
            (
                "persona.temperament.independence"
            ): temperament.independence,
        }

    if output is SynthesisOutput.CONVERSATION:
        conversation = ConversationProfile(
            verbosity=_require_mapped(
                mapped,
                "persona.conversation.verbosity",
            ),
            directness=_require_mapped(
                mapped,
                "persona.conversation.directness",
            ),
            initiative=_require_mapped(
                mapped,
                "persona.conversation.initiative",
            ),
            question_frequency=_require_mapped(
                mapped,
                (
                    "persona.conversation."
                    "question_frequency"
                ),
            ),
            humor_frequency=_require_mapped(
                mapped,
                "persona.conversation.humor_frequency",
            ),
            teasing=_require_mapped(
                mapped,
                "persona.conversation.teasing",
            ),
            formality=_require_mapped(
                mapped,
                "persona.conversation.formality",
            ),
            emotional_reflection=_require_mapped(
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
                (
                    "persona.conversation."
                    "language_preferences"
                ),
                (),
            ),
        )

        return {
            path: getattr(
                conversation,
                path.rsplit(
                    ".",
                    1,
                )[1],
            )
            for path
            in SYNTHESIS_INPUT_PATHS[
                output
            ]
        }

    if output is SynthesisOutput.RELATIONSHIP:
        relationship = RelationshipProfile(
            closeness=_require_mapped(
                mapped,
                "persona.relationship.closeness",
            ),
            affection=_require_mapped(
                mapped,
                "persona.relationship.affection",
            ),
            reassurance=_require_mapped(
                mapped,
                "persona.relationship.reassurance",
            ),
            challenge=_require_mapped(
                mapped,
                "persona.relationship.challenge",
            ),
            autonomy=_require_mapped(
                mapped,
                "persona.relationship.autonomy",
            ),
            relational_initiative=_require_mapped(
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

        return {
            path: getattr(
                relationship,
                path.rsplit(
                    ".",
                    1,
                )[1],
            )
            for path
            in SYNTHESIS_INPUT_PATHS[
                output
            ]
        }

    if output is SynthesisOutput.INNER_LIFE:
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

        return {
            path: getattr(
                inner_life,
                path.rsplit(
                    ".",
                    1,
                )[1],
            )
            for path
            in SYNTHESIS_INPUT_PATHS[
                output
            ]
        }

    if output is SynthesisOutput.PRESENTATION:
        presentation = PresentationBlueprint(
            vocal_presentation=_require_mapped(
                mapped,
                "presentation.vocal_presentation",
            ),
            voice_qualities=_require_mapped(
                mapped,
                "presentation.voice_qualities",
            ),
            vocal_energy=_require_mapped(
                mapped,
                "presentation.vocal_energy",
            ),
            speaking_pace=_require_mapped(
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

        return {
            path: getattr(
                presentation,
                path.rsplit(
                    ".",
                    1,
                )[1],
            )
            for path
            in SYNTHESIS_INPUT_PATHS[
                output
            ]
        }

    raise RuntimeError(
        "Unhandled synthesis output"
    )


def _validate_output_condition_dependencies(
    questionnaire,
    output,
):
    expected_paths = (
        SYNTHESIS_INPUT_PATHS[
            output
        ]
    )

    for question in questionnaire.questions:
        if (
            question.binding.path
            not in expected_paths
            or question.condition is None
        ):
            continue

        controller = questionnaire.question(
            question.condition.question_id
        )

        if (
            controller.stage_id
            != question.stage_id
        ):
            raise QuestionnaireMappingError(
                "Synthesis input condition crosses "
                "questionnaire stages: "
                f"{question.id!r}"
            )

        controller_outputs = (
            synthesis_outputs_for_path(
                controller.binding.path
            )
        )

        if output not in controller_outputs:
            raise QuestionnaireMappingError(
                "Synthesis input condition depends "
                "on a question from a different "
                "synthesis output: "
                f"{question.id!r}"
            )


def derive_output_provenance(
    questionnaire,
    output,
    revisions,
):
    """
    Derive exact canonical synthesis inputs from confirmed section revisions.

    Only bindings authorized for the requested synthesis output are retained.
    Revision numbers remain provenance metadata; semantic values determine
    freshness.
    """

    if not isinstance(
        questionnaire,
        QuestionnaireDefinition,
    ):
        raise TypeError(
            "questionnaire must be a QuestionnaireDefinition"
        )

    output = _clean_output(
        output
    )

    if not isinstance(
        revisions,
        Mapping,
    ):
        raise TypeError(
            "revisions must be a mapping "
            "of stage_id to SectionRevision"
        )

    expected_paths = (
        SYNTHESIS_INPUT_PATHS[
            output
        ]
    )

    expected_stages = {
        binding_owner(
            path
        )
        for path
        in expected_paths
    }

    if set(
        revisions
    ) != expected_stages:
        missing = sorted(
            expected_stages
            - set(
                revisions
            )
        )

        unexpected = sorted(
            set(
                revisions
            )
            - expected_stages
        )

        details = []

        if missing:
            details.append(
                "missing "
                + ", ".join(
                    repr(
                        stage
                    )
                    for stage
                    in missing
                )
            )

        if unexpected:
            details.append(
                "unexpected "
                + ", ".join(
                    repr(
                        stage
                    )
                    for stage
                    in unexpected
                )
            )

        raise ValueError(
            "revisions do not match required "
            "source stages: "
            + "; ".join(
                details
            )
        )

    _validate_output_condition_dependencies(
        questionnaire,
        output,
    )

    mapped = {}
    checked_revisions = {}

    for stage_id in sorted(
        expected_stages
    ):
        revision = revisions[
            stage_id
        ]

        if not isinstance(
            revision,
            SectionRevision,
        ):
            raise TypeError(
                "revisions must contain "
                "SectionRevision values"
            )

        if (
            revision.stage_id
            != stage_id
        ):
            raise ValueError(
                f"Revision mapped under {stage_id!r} "
                "belongs to stage "
                f"{revision.stage_id!r}"
            )

        stage_mapped = (
            map_questionnaire_stage_answers(
                questionnaire,
                stage_id,
                revision.snapshot.answer_mapping(),
                skipped_question_ids=(
                    revision.snapshot
                    .skipped_question_ids
                ),
            )
        )

        overlap = (
            set(
                mapped
            )
            & set(
                stage_mapped
            )
        )

        if overlap:
            raise QuestionnaireMappingError(
                "Stage mappings produced duplicate "
                "binding ownership: "
                + ", ".join(
                    repr(
                        path
                    )
                    for path
                    in sorted(
                        overlap
                    )
                )
            )

        mapped.update(
            stage_mapped
        )

        checked_revisions[
            stage_id
        ] = revision

    canonical = (
        _canonical_output_bindings(
            output,
            mapped,
        )
    )

    if set(
        canonical
    ) != set(
        expected_paths
    ):
        raise RuntimeError(
            "Canonical synthesis projection "
            "does not match ownership contract"
        )

    sources = []

    for stage_id in sorted(
        expected_stages
    ):
        revision = (
            checked_revisions[
                stage_id
            ]
        )

        stage_paths = sorted(
            path
            for path
            in expected_paths
            if binding_owner(
                path
            )
            == stage_id
        )

        sources.append(
            StageInputProjection(
                stage_id=stage_id,
                revision_number=(
                    revision.number
                ),
                bindings=tuple(
                    SemanticBinding(
                        path=path,
                        value=canonical[
                            path
                        ],
                    )
                    for path
                    in stage_paths
                ),
            )
        )

    return OutputProvenance(
        output=output,
        sources=tuple(
            sources
        ),
    )
