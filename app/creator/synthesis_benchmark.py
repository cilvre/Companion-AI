from dataclasses import dataclass
from typing import Iterable

from app.creator.openai_synthesis import (
    OpenAICompatibleSynthesisBackend,
    SynthesisGenerationMetadata,
)
from app.creator.synthesis import (
    PersonaSynthesisRequest,
    PersonaSynthesisResult,
)


@dataclass(frozen=True)
class SynthesisBenchmarkCase:
    id: str
    request: PersonaSynthesisRequest

    def __post_init__(self):
        if (
            not isinstance(
                self.id,
                str,
            )
            or not self.id.strip()
        ):
            raise ValueError(
                "benchmark case id is required"
            )

        if not isinstance(
            self.request,
            PersonaSynthesisRequest,
        ):
            raise TypeError(
                "request must be a "
                "PersonaSynthesisRequest"
            )


@dataclass(frozen=True)
class SynthesisBenchmarkResult:
    case_id: str
    succeeded: bool
    synthesis: PersonaSynthesisResult | None
    metadata: SynthesisGenerationMetadata | None
    raw_content: str | None = None
    error_type: str | None = None
    error_message: str | None = None

    def __post_init__(self):
        if self.succeeded:
            if not isinstance(
                self.synthesis,
                PersonaSynthesisResult,
            ):
                raise ValueError(
                    "successful benchmark result "
                    "requires synthesis"
                )

            if (
                self.error_type is not None
                or self.error_message is not None
            ):
                raise ValueError(
                    "successful benchmark result "
                    "cannot contain an error"
                )
        else:
            if self.synthesis is not None:
                raise ValueError(
                    "failed benchmark result cannot "
                    "contain synthesis"
                )

            if not self.error_type:
                raise ValueError(
                    "failed benchmark result requires "
                    "error_type"
                )


@dataclass(frozen=True)
class SynthesisBenchmarkRun:
    results: tuple[SynthesisBenchmarkResult, ...]

    @property
    def total_cases(
        self,
    ):
        return len(
            self.results
        )

    @property
    def successful_cases(
        self,
    ):
        return sum(
            result.succeeded
            for result in self.results
        )

    @property
    def failed_cases(
        self,
    ):
        return (
            self.total_cases
            - self.successful_cases
        )

    @property
    def contract_success_rate(
        self,
    ):
        if not self.results:
            return 0.0

        return (
            self.successful_cases
            / self.total_cases
        )


def run_synthesis_benchmark(
    backend,
    cases: Iterable[
        SynthesisBenchmarkCase
    ],
):
    """
    Run persona synthesis cases through the real production backend.

    Contract-invalid model output is recorded as a failed case rather
    than aborting the full benchmark.
    """

    if not isinstance(
        backend,
        OpenAICompatibleSynthesisBackend,
    ):
        raise TypeError(
            "backend must be an "
            "OpenAICompatibleSynthesisBackend"
        )

    results = []

    for case in cases:
        if not isinstance(
            case,
            SynthesisBenchmarkCase,
        ):
            raise TypeError(
                "cases must contain "
                "SynthesisBenchmarkCase records"
            )

        try:
            synthesis = backend.synthesize(
                case.request
            )

        except Exception as exc:
            results.append(
                SynthesisBenchmarkResult(
                    case_id=case.id,
                    succeeded=False,
                    synthesis=None,
                    metadata=(
                        backend
                        .last_generation_metadata
                    ),
                    raw_content=getattr(
                        exc,
                        "raw_content",
                        None,
                    ),
                    error_type=(
                        type(exc).__name__
                    ),
                    error_message=str(
                        exc
                    ),
                )
            )

            continue

        results.append(
            SynthesisBenchmarkResult(
                case_id=case.id,
                succeeded=True,
                synthesis=synthesis,
                metadata=(
                    backend
                    .last_generation_metadata
                ),
            )
        )

    return SynthesisBenchmarkRun(
        results=tuple(
            results
        )
    )
