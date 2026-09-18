from collections.abc import Mapping
from dataclasses import dataclass

from app.creator.output_provenance import (
    derive_output_provenance,
)
from app.creator.questions import (
    QuestionnaireDefinition,
)
from app.creator.section_generation import (
    SectionGeneration,
    SectionGenerationAttempt,
    SectionGenerationStatus,
    begin_section_generation,
    complete_section_generation,
    fail_section_generation,
)
from app.creator.section_ownership import (
    SYNTHESIS_INPUT_PATHS,
    SynthesisOutput,
    binding_owner,
    synthesis_outputs_for_stage,
)
from app.creator.section_revision import (
    SectionRevision,
)
from app.creator.synthesis import (
    PersonaSynthesisResult,
    SectionSynthesisBackend,
    SectionSynthesisRequest,
    SectionSynthesisResult,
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


def _require_questionnaire(
    questionnaire,
):
    if not isinstance(
        questionnaire,
        QuestionnaireDefinition,
    ):
        raise TypeError(
            "questionnaire must be a "
            "QuestionnaireDefinition"
        )


def _validated_revisions(
    revisions,
):
    if not isinstance(
        revisions,
        Mapping,
    ):
        raise TypeError(
            "revisions must be a mapping"
        )

    cleaned = {}

    for stage_id, revision in revisions.items():
        if not isinstance(
            stage_id,
            str,
        ):
            raise TypeError(
                "revision stage ids must be strings"
            )

        synthesis_outputs_for_stage(
            stage_id
        )

        if not isinstance(
            revision,
            SectionRevision,
        ):
            raise TypeError(
                "revisions must contain "
                "SectionRevision values"
            )

        if revision.stage_id != stage_id:
            raise ValueError(
                f"Revision mapped under {stage_id!r} "
                "belongs to stage "
                f"{revision.stage_id!r}"
            )

        cleaned[
            stage_id
        ] = revision

    return cleaned


def _required_stage_ids(
    output,
):
    return frozenset(
        binding_owner(
            path
        )
        for path
        in SYNTHESIS_INPUT_PATHS[
            output
        ]
    )


def _revision_subset(
    output,
    revisions,
    *,
    require_complete,
):
    required = _required_stage_ids(
        output
    )

    missing = (
        required
        - set(
            revisions
        )
    )

    if missing:
        if not require_complete:
            return None

        raise ValueError(
            "Required synthesis source revisions "
            "are not confirmed: "
            + ", ".join(
                repr(
                    stage_id
                )
                for stage_id
                in sorted(
                    missing
                )
            )
        )

    return {
        stage_id: revisions[
            stage_id
        ]
        for stage_id
        in required
    }


def _error_message(
    error,
):
    if isinstance(
        error,
        Exception,
    ):
        message = str(
            error
        ).strip()

        return (
            message
            or error.__class__.__name__
        )

    if not isinstance(
        error,
        str,
    ):
        raise TypeError(
            "error must be an Exception "
            "or string"
        )

    message = error.strip()

    if not message:
        raise ValueError(
            "error message cannot be blank"
        )

    return message


@dataclass(
    frozen=True,
)
class SectionSynthesisState:
    """
    Synthesized-artifact state, deliberately separate from CreationSession.
    """

    generations: tuple[
        SectionGeneration,
        ...,
    ]

    __hash__ = None

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.generations,
            tuple,
        ):
            raise TypeError(
                "generations must be an "
                "immutable tuple"
            )

        generations = []

        for generation in self.generations:
            if not isinstance(
                generation,
                SectionGeneration,
            ):
                raise TypeError(
                    "generations must contain "
                    "SectionGeneration values"
                )

            generations.append(
                generation
            )

        outputs = [
            generation.output
            for generation
            in generations
        ]

        if len(
            outputs
        ) != len(
            set(
                outputs
            )
        ):
            raise ValueError(
                "synthesis state contains "
                "duplicate outputs"
            )

        expected = set(
            SynthesisOutput
        )

        if set(
            outputs
        ) != expected:
            raise ValueError(
                "synthesis state must contain "
                "every synthesis output exactly once"
            )

        object.__setattr__(
            self,
            "generations",
            tuple(
                sorted(
                    generations,
                    key=lambda generation: (
                        generation.output.value
                    ),
                )
            ),
        )

    @classmethod
    def empty(
        cls,
    ):
        return cls(
            generations=tuple(
                SectionGeneration.absent(
                    output
                )
                for output
                in SynthesisOutput
            ),
        )

    def generation(
        self,
        output,
    ):
        output = _clean_output(
            output
        )

        for generation in self.generations:
            if generation.output is output:
                return generation

        raise RuntimeError(
            "synthesis state is missing output"
        )

    def replace(
        self,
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

        return SectionSynthesisState(
            generations=tuple(
                generation
                if existing.output
                is generation.output
                else existing
                for existing
                in self.generations
            ),
        )


@dataclass(
    frozen=True,
)
class SectionSynthesisTask:
    """
    One isolated model request paired with its immutable generation attempt.
    """

    request: SectionSynthesisRequest
    attempt: SectionGenerationAttempt

    __hash__ = None

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.request,
            SectionSynthesisRequest,
        ):
            raise TypeError(
                "request must be a "
                "SectionSynthesisRequest"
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
            self.request.output
            is not self.attempt.output
            or self.request.provenance
            != self.attempt.provenance
        ):
            raise ValueError(
                "request and generation attempt "
                "do not match"
            )

    @property
    def output(
        self,
    ):
        return self.request.output


@dataclass(
    frozen=True,
)
class SectionSynthesisPlan:
    """
    Artifact state after planning plus only the new model work to execute.
    """

    state: SectionSynthesisState
    tasks: tuple[
        SectionSynthesisTask,
        ...,
    ] = ()

    __hash__ = None

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.state,
            SectionSynthesisState,
        ):
            raise TypeError(
                "state must be a "
                "SectionSynthesisState"
            )

        if not isinstance(
            self.tasks,
            tuple,
        ):
            raise TypeError(
                "tasks must be an immutable tuple"
            )

        outputs = []

        for task in self.tasks:
            if not isinstance(
                task,
                SectionSynthesisTask,
            ):
                raise TypeError(
                    "tasks must contain "
                    "SectionSynthesisTask values"
                )

            generation = (
                self.state.generation(
                    task.output
                )
            )

            if (
                generation.status
                is not SectionGenerationStatus
                .SYNTHESIZING
                or generation.attempt_number
                != task.attempt.attempt_number
                or generation.provenance
                != task.attempt.provenance
            ):
                raise ValueError(
                    "planned task does not match "
                    "synthesis state"
                )

            outputs.append(
                task.output
            )

        if len(
            outputs
        ) != len(
            set(
                outputs
            )
        ):
            raise ValueError(
                "plan contains duplicate "
                "synthesis tasks"
            )


def _inputs_match(
    generation,
    provenance,
):
    return (
        generation.provenance is not None
        and generation.provenance.same_inputs(
            provenance
        )
    )


def _start_output(
    state,
    generation,
    provenance,
):
    started = begin_section_generation(
        generation,
        provenance,
    )

    if (
        provenance.output
        is SynthesisOutput.INNER_LIFE
        and provenance.is_empty
    ):
        ready = complete_section_generation(
            started.generation,
            started.attempt,
            provenance,
            None,
        )

        return (
            state.replace(
                ready
            ),
            None,
        )

    task = SectionSynthesisTask(
        request=SectionSynthesisRequest(
            provenance
        ),
        attempt=started.attempt,
    )

    return (
        state.replace(
            started.generation
        ),
        task,
    )


def plan_confirmed_section(
    questionnaire,
    revision,
    revisions,
    state,
):
    """
    Plan only synthesis outputs possibly affected by one confirmed section.

    Outputs whose complete source revisions are not yet available remain
    untouched. READY semantic matches, active equivalent attempts, and
    equivalent FAILED attempts do not generate duplicate work.
    """

    _require_questionnaire(
        questionnaire
    )

    if not isinstance(
        revision,
        SectionRevision,
    ):
        raise TypeError(
            "revision must be a SectionRevision"
        )

    if not isinstance(
        state,
        SectionSynthesisState,
    ):
        raise TypeError(
            "state must be a "
            "SectionSynthesisState"
        )

    revisions = _validated_revisions(
        revisions
    )

    if (
        revision.stage_id
        not in revisions
        or revisions[
            revision.stage_id
        ]
        != revision
    ):
        raise ValueError(
            "confirmed revision must be the "
            "current revision for its stage"
        )

    next_state = state
    tasks = []

    outputs = sorted(
        synthesis_outputs_for_stage(
            revision.stage_id
        ),
        key=lambda output: (
            output.value
        ),
    )

    for output in outputs:
        source_revisions = (
            _revision_subset(
                output,
                revisions,
                require_complete=False,
            )
        )

        if source_revisions is None:
            continue

        provenance = (
            derive_output_provenance(
                questionnaire,
                output,
                source_revisions,
            )
        )

        generation = (
            next_state.generation(
                output
            )
        )

        if (
            generation.status
            is SectionGenerationStatus.READY
            and generation.is_current(
                provenance
            )
        ):
            continue

        if (
            generation.status
            in (
                SectionGenerationStatus
                .SYNTHESIZING,
                SectionGenerationStatus
                .FAILED,
            )
            and _inputs_match(
                generation,
                provenance,
            )
        ):
            continue

        next_state, task = _start_output(
            next_state,
            generation,
            provenance,
        )

        if task is not None:
            tasks.append(
                task
            )

    return SectionSynthesisPlan(
        state=next_state,
        tasks=tuple(
            tasks
        ),
    )


def retry_synthesis_output(
    questionnaire,
    output,
    revisions,
    state,
):
    """
    Retry one FAILED or restart-safe STALE output against current inputs.
    """

    _require_questionnaire(
        questionnaire
    )

    if not isinstance(
        state,
        SectionSynthesisState,
    ):
        raise TypeError(
            "state must be a "
            "SectionSynthesisState"
        )

    output = _clean_output(
        output
    )

    revisions = _validated_revisions(
        revisions
    )

    generation = state.generation(
        output
    )

    if (
        generation.status
        not in (
            SectionGenerationStatus.FAILED,
            SectionGenerationStatus.STALE,
        )
    ):
        raise ValueError(
            "only a failed or stale synthesis "
            "output can be retried"
        )

    source_revisions = _revision_subset(
        output,
        revisions,
        require_complete=True,
    )

    provenance = derive_output_provenance(
        questionnaire,
        output,
        source_revisions,
    )

    if not _inputs_match(
        generation,
        provenance,
    ):
        raise ValueError(
            "synthesis generation inputs are "
            "no longer current"
        )

    next_state, task = _start_output(
        state,
        generation,
        provenance,
    )

    return SectionSynthesisPlan(
        state=next_state,
        tasks=(
            ()
            if task is None
            else (
                task,
            )
        ),
    )


def retry_failed_output(
    questionnaire,
    output,
    revisions,
    state,
):
    """
    Compatibility contract for callers that require a FAILED generation.
    """

    _require_questionnaire(
        questionnaire
    )

    if not isinstance(
        state,
        SectionSynthesisState,
    ):
        raise TypeError(
            "state must be a "
            "SectionSynthesisState"
        )

    output = _clean_output(
        output
    )

    generation = state.generation(
        output
    )

    if (
        generation.status
        is not SectionGenerationStatus.FAILED
    ):
        raise ValueError(
            "only a failed synthesis output "
            "can be retried"
        )

    return retry_synthesis_output(
        questionnaire,
        output,
        revisions,
        state,
    )


def execute_section_synthesis_task(
    backend,
    task,
):
    """
    Execute one planned task.

    Backend exceptions deliberately propagate so callers retain diagnostics
    such as preserved raw assistant content before recording FAILED state.
    """

    if not isinstance(
        backend,
        SectionSynthesisBackend,
    ):
        raise TypeError(
            "backend must implement "
            "SectionSynthesisBackend"
        )

    if not isinstance(
        task,
        SectionSynthesisTask,
    ):
        raise TypeError(
            "task must be a "
            "SectionSynthesisTask"
        )

    result = backend.synthesize_section(
        task.request
    )

    if not isinstance(
        result,
        SectionSynthesisResult,
    ):
        raise TypeError(
            "section synthesis backend must "
            "return SectionSynthesisResult"
        )

    if result.output is not task.output:
        raise ValueError(
            "section synthesis result belongs "
            "to a different output"
        )

    return result


def _current_provenance(
    questionnaire,
    output,
    revisions,
):
    revisions = _validated_revisions(
        revisions
    )

    source_revisions = _revision_subset(
        output,
        revisions,
        require_complete=True,
    )

    return derive_output_provenance(
        questionnaire,
        output,
        source_revisions,
    )


def complete_section_synthesis_task(
    questionnaire,
    revisions,
    state,
    task,
    result,
):
    """
    Settle a successful task only if its attempt and inputs are still current.
    """

    _require_questionnaire(
        questionnaire
    )

    if not isinstance(
        state,
        SectionSynthesisState,
    ):
        raise TypeError(
            "state must be a "
            "SectionSynthesisState"
        )

    if not isinstance(
        task,
        SectionSynthesisTask,
    ):
        raise TypeError(
            "task must be a "
            "SectionSynthesisTask"
        )

    if not isinstance(
        result,
        SectionSynthesisResult,
    ):
        raise TypeError(
            "result must be a "
            "SectionSynthesisResult"
        )

    if result.output is not task.output:
        raise ValueError(
            "result belongs to a "
            "different synthesis output"
        )

    current = _current_provenance(
        questionnaire,
        task.output,
        revisions,
    )

    generation = state.generation(
        task.output
    )

    ready = complete_section_generation(
        generation,
        task.attempt,
        current,
        result.text,
    )

    return state.replace(
        ready
    )


def fail_section_synthesis_task(
    questionnaire,
    revisions,
    state,
    task,
    error,
):
    """
    Record failure only if the failed attempt and its inputs are still current.
    """

    _require_questionnaire(
        questionnaire
    )

    if not isinstance(
        state,
        SectionSynthesisState,
    ):
        raise TypeError(
            "state must be a "
            "SectionSynthesisState"
        )

    if not isinstance(
        task,
        SectionSynthesisTask,
    ):
        raise TypeError(
            "task must be a "
            "SectionSynthesisTask"
        )

    current = _current_provenance(
        questionnaire,
        task.output,
        revisions,
    )

    generation = state.generation(
        task.output
    )

    failed = fail_section_generation(
        generation,
        task.attempt,
        current,
        _error_message(
            error
        ),
    )

    return state.replace(
        failed
    )

def assemble_persona_synthesis_result(
    questionnaire,
    revisions,
    state,
):
    """
    Deterministically assemble six current isolated outputs.

    No model call or final synthesis merge occurs here. Every output must
    already be READY and semantically current against the confirmed source
    revisions.
    """

    _require_questionnaire(
        questionnaire
    )

    if not isinstance(
        state,
        SectionSynthesisState,
    ):
        raise TypeError(
            "state must be a "
            "SectionSynthesisState"
        )

    revisions = _validated_revisions(
        revisions
    )

    values = {}

    for output in SynthesisOutput:
        generation = state.generation(
            output
        )

        if (
            generation.status
            is not SectionGenerationStatus.READY
        ):
            raise ValueError(
                "Synthesis output "
                f"{output.value!r} is not ready: "
                f"{generation.status.value!r}"
            )

        source_revisions = _revision_subset(
            output,
            revisions,
            require_complete=True,
        )

        current_provenance = (
            derive_output_provenance(
                questionnaire,
                output,
                source_revisions,
            )
        )

        if not generation.is_current(
            current_provenance
        ):
            raise ValueError(
                "Synthesis output "
                f"{output.value!r} is not current"
            )

        values[
            output.value
        ] = generation.text

    return PersonaSynthesisResult.from_mapping(
        values
    )
