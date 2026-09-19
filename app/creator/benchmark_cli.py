import argparse
from dataclasses import asdict
import json
from pathlib import Path

from app.creator.openai_synthesis import (
    DEFAULT_CREATOR_SYNTHESIS_EXTRA_REQUEST_FIELDS,
    DEFAULT_SYNTHESIS_MAX_TOKENS,
    DEFAULT_SYNTHESIS_TEMPERATURE,
    DEFAULT_SYNTHESIS_TIMEOUT_SECONDS,
    OpenAICompatibleSynthesisBackend,
)
from app.creator.synthesis_benchmark import (
    run_synthesis_benchmark,
)
from app.creator.synthesis_benchmark_cases import (
    select_synthesis_benchmark_cases,
    synthesis_benchmark_case_ids,
)


REPORT_SCHEMA_VERSION = 3


def _metadata_mapping(
    metadata,
):
    if metadata is None:
        return None

    return asdict(
        metadata
    )


def _output_mapping(
    output,
):
    return {
        "output": output.output.value,
        "generated": output.generated,
        "request": (
            output.request.to_payload()
            if output.request is not None
            else None
        ),
        "succeeded": output.succeeded,
        "text": output.text,
        "metadata": (
            _metadata_mapping(
                output.metadata
            )
        ),
        "raw_content": (
            output.raw_content
        ),
        "error": (
            None
            if output.succeeded
            else {
                "type": (
                    output.error_type
                ),
                "message": (
                    output.error_message
                ),
            }
        ),
    }


def build_benchmark_report(
    backend,
    cases,
):
    cases = tuple(
        cases
    )

    run = run_synthesis_benchmark(
        backend,
        cases,
    )

    results = []

    generation_seconds = []

    case_seconds = []

    for case, result in zip(
        cases,
        run.results,
        strict=True,
    ):
        case_seconds.append(
            result.elapsed_seconds
        )

        for output in result.outputs:
            if (
                output.metadata
                is not None
            ):
                generation_seconds.append(
                    output
                    .metadata
                    .elapsed_seconds
                )

        results.append(
            {
                "case_id": (
                    result.case_id
                ),
                "questionnaire": {
                    "answers": (
                        case.answer_mapping()
                    ),
                    "skipped_question_ids": (
                        list(
                            case
                            .skipped_question_ids
                        )
                    ),
                },
                "succeeded": (
                    result.succeeded
                ),
                "elapsed_seconds": (
                    result.elapsed_seconds
                ),
                "outputs": [
                    _output_mapping(
                        output
                    )
                    for output
                    in result.outputs
                ],
                "synthesis": (
                    result
                    .synthesis
                    .to_mapping()
                    if result.synthesis
                    is not None
                    else None
                ),
                "error": (
                    None
                    if result.succeeded
                    else {
                        "type": (
                            result
                            .error_type
                        ),
                        "message": (
                            result
                            .error_message
                        ),
                    }
                ),
            }
        )

    generation_seconds_sum = sum(
        generation_seconds
    )

    average_generation_seconds = (
        generation_seconds_sum
        / len(
            generation_seconds
        )
        if generation_seconds
        else None
    )

    case_seconds_sum = sum(
        case_seconds
    )

    average_case_seconds = (
        case_seconds_sum
        / len(
            case_seconds
        )
        if case_seconds
        else None
    )

    return {
        "schema_version": (
            REPORT_SCHEMA_VERSION
        ),
        "benchmark": (
            "isolated_section_synthesis"
        ),
        "configuration": {
            "endpoint_url": (
                backend.endpoint_url
            ),
            "requested_model": (
                backend.model
            ),
            "temperature": (
                backend.temperature
            ),
            "max_tokens": (
                backend.max_tokens
            ),
            "timeout_seconds": (
                backend.timeout_seconds
            ),
            "extra_request_fields": (
                backend.extra_request_fields
            ),
            "case_ids": [
                case.id
                for case
                in cases
            ],
        },
        "aggregate": {
            "total_cases": (
                run.total_cases
            ),
            "successful_cases": (
                run.successful_cases
            ),
            "failed_cases": (
                run.failed_cases
            ),
            "contract_success_rate": (
                run.contract_success_rate
            ),
            "generated_requests": (
                run.generated_requests
            ),
            "successful_outputs": (
                run.successful_outputs
            ),
            "failed_outputs": (
                run.failed_outputs
            ),
            "generation_seconds_sum": (
                generation_seconds_sum
            ),
            "average_generation_seconds": (
                average_generation_seconds
            ),
            "case_seconds_sum": (
                case_seconds_sum
            ),
            "average_case_seconds": (
                average_case_seconds
            ),
        },
        "results": results,
    }


def _build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Run the Companion AI production-isolated "
            "creator synthesis benchmark against an "
            "OpenAI-compatible chat-completions endpoint."
        )
    )

    parser.add_argument(
        "--endpoint",
        required=True,
        help=(
            "OpenAI-compatible chat-completions URL."
        ),
    )

    parser.add_argument(
        "--model",
        required=True,
        help=(
            "Model identifier sent to the endpoint."
        ),
    )

    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help=(
            "Path for the JSON benchmark report."
        ),
    )

    parser.add_argument(
        "--case",
        action="append",
        choices=(
            synthesis_benchmark_case_ids()
        ),
        dest="case_ids",
        help=(
            "Run only this benchmark case. "
            "May be supplied more than once."
        ),
    )

    parser.add_argument(
        "--temperature",
        type=float,
        default=(
            DEFAULT_SYNTHESIS_TEMPERATURE
        ),
    )

    parser.add_argument(
        "--max-tokens",
        type=int,
        default=(
            DEFAULT_SYNTHESIS_MAX_TOKENS
        ),
    )

    parser.add_argument(
        "--timeout",
        type=float,
        default=(
            DEFAULT_SYNTHESIS_TIMEOUT_SECONDS
        ),
        dest="timeout_seconds",
    )

    return parser


def main(
    argv=None,
    *,
    post=None,
):
    parser = _build_parser()

    args = parser.parse_args(
        argv
    )

    try:
        cases = (
            select_synthesis_benchmark_cases(
                args.case_ids
            )
        )

        backend = (
            OpenAICompatibleSynthesisBackend(
                args.endpoint,
                args.model,
                temperature=(
                    args.temperature
                ),
                max_tokens=(
                    args.max_tokens
                ),
                timeout_seconds=(
                    args.timeout_seconds
                ),
                extra_request_fields=(
                    DEFAULT_CREATOR_SYNTHESIS_EXTRA_REQUEST_FIELDS
                ),
                post=post,
            )
        )

    except (
        TypeError,
        ValueError,
    ) as exc:
        parser.error(
            str(
                exc
            )
        )

    report = build_benchmark_report(
        backend,
        cases,
    )

    args.output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with args.output.open(
        "w",
        encoding="utf-8",
    ) as handle:
        json.dump(
            report,
            handle,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )

        handle.write(
            "\n"
        )

    aggregate = report[
        "aggregate"
    ]

    print(
        "Isolated synthesis benchmark:"
        f" {aggregate['successful_cases']}"
        f"/{aggregate['total_cases']}"
        " cases passed the production "
        "synthesis contract."
    )

    print(
        f"Report: {args.output}"
    )

    return (
        0
        if aggregate[
            "failed_cases"
        ]
        == 0
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(
        main()
    )
