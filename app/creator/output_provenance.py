from dataclasses import dataclass

from app.creator.persona import (
    PersonaLevel,
)
from app.creator.section_ownership import (
    SYNTHESIS_INPUT_PATHS,
    SynthesisOutput,
    binding_owner,
    synthesis_outputs_for_stage,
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


def _validate_semantic_value(
    value,
):
    if isinstance(
        value,
        bool,
    ):
        raise TypeError(
            "semantic binding value cannot "
            "be boolean"
        )

    if isinstance(
        value,
        PersonaLevel,
    ):
        return

    if value is None:
        return

    if isinstance(
        value,
        str,
    ):
        if not value.strip():
            raise ValueError(
                "semantic string value "
                "cannot be blank"
            )

        return

    if isinstance(
        value,
        tuple,
    ):
        if not all(
            isinstance(
                item,
                str,
            )
            and item.strip()
            for item in value
        ):
            raise TypeError(
                "semantic tuple values must "
                "contain nonblank strings"
            )

        return

    raise TypeError(
        "unsupported semantic binding value"
    )


@dataclass(
    frozen=True,
)
class SemanticBinding:
    """
    One final semantic value supplied to synthesis.

    Values here are already past questionnaire-token interpretation.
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

        # Fail closed on unknown paths.
        binding_owner(
            path
        )

        _validate_semantic_value(
            self.value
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
            for binding in cleaned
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
            for source in sources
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

        actual_stages = set(
            stage_ids
        )

        if actual_stages != expected_stages:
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
