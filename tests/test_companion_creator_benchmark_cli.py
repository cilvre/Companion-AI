import json

from app.creator.benchmark_cli import (
    main,
)
from app.creator.synthesis_benchmark_cases import (
    STARTING_CONTEXT_CANARY_ANSWERS,
)


GENERATED_OUTPUTS = (
    "identity",
    "personality",
    "conversation",
    "relationship",
    "inner_life",
    "presentation",
)


def output_from_payload(
    payload,
):
    prompt = payload[
        "messages"
    ][1][
        "content"
    ]

    matches = [
        output
        for output
        in GENERATED_OUTPUTS
        if (
            "field named "
            f"{output!r}"
            in prompt
        )
    ]

    assert len(matches) == 1

    return matches[0]


class FakeResponse:
    def __init__(
        self,
        *,
        content=None,
        model="reported-model",
    ):
        self._content = content
        self._model = model

    def raise_for_status(
        self,
    ):
        pass

    def json(
        self,
    ):
        return {
            "model": self._model,
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": (
                            self._content
                        ),
                    },
                },
            ],
            "usage": {
                "prompt_tokens": 200,
                "completion_tokens": 150,
                "total_tokens": 350,
            },
        }


def successful_response(
    payload,
):
    output = output_from_payload(
        payload
    )

    return FakeResponse(
        content=json.dumps(
            {
                output: (
                    f"{output} benchmark prose"
                ),
            }
        )
    )


def test_cli_writes_reproducible_production_path_report(
    tmp_path,
):
    output = (
        tmp_path
        / "report.json"
    )

    captured = []

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured.append(
            {
                "url": url,
                "payload": json,
                "timeout": timeout,
            }
        )

        return successful_response(
            json
        )

    code = main(
        [
            "--endpoint",
            "http://example.invalid/chat",
            "--model",
            "requested-model",
            "--case",
            "warm_reserved",
            "--output",
            str(output),
        ],
        post=fake_post,
    )

    assert code == 0
    assert output.is_file()

    report = json.loads(
        output.read_text(
            encoding="utf-8"
        )
    )

    assert report[
        "schema_version"
    ] == 3

    assert report[
        "benchmark"
    ] == "isolated_section_synthesis"

    assert report[
        "configuration"
    ][
        "requested_model"
    ] == "requested-model"

    assert report[
        "configuration"
    ][
        "extra_request_fields"
    ] == {
        "chat_template_kwargs": {
            "enable_thinking": False,
        },
        "reasoning_effort": "none",
    }

    assert report[
        "configuration"
    ][
        "case_ids"
    ] == [
        "warm_reserved"
    ]

    assert report[
        "aggregate"
    ][
        "total_cases"
    ] == 1

    assert report[
        "aggregate"
    ][
        "successful_cases"
    ] == 1

    assert report[
        "aggregate"
    ][
        "generated_requests"
    ] == 6

    result = report[
        "results"
    ][0]

    assert result[
        "case_id"
    ] == "warm_reserved"

    assert result[
        "succeeded"
    ] is True

    assert (
        result[
            "questionnaire"
        ][
            "answers"
        ][
            "display_name"
        ]
        == "Mara"
    )

    assert set(
        result[
            "synthesis"
        ]
    ) == {
        "identity",
        "personality",
        "conversation",
        "relationship",
        "inner_life",
        "presentation",
    }

    assert (
        result[
            "synthesis"
        ][
            "inner_life"
        ]
        == "inner_life benchmark prose"
    )

    by_output = {
        item[
            "output"
        ]: item
        for item
        in result[
            "outputs"
        ]
    }

    assert set(
        by_output
    ) == {
        "identity",
        "personality",
        "conversation",
        "relationship",
        "inner_life",
        "presentation",
    }

    assert (
        by_output[
            "identity"
        ][
            "metadata"
        ][
            "reported_model"
        ]
        == "reported-model"
    )

    assert (
        by_output[
            "identity"
        ][
            "metadata"
        ][
            "total_tokens"
        ]
        == 350
    )

    assert (
        by_output[
            "inner_life"
        ][
            "generated"
        ]
        is True
    )

    assert (
        by_output[
            "inner_life"
        ][
            "request"
        ]
        is not None
    )

    assert (
        by_output[
            "inner_life"
        ][
            "text"
        ]
        == "inner_life benchmark prose"
    )

    assert (
        by_output[
            "inner_life"
        ][
            "metadata"
        ]
        is not None
    )

    assert result[
        "error"
    ] is None

    assert len(
        captured
    ) == 6

    for call in captured:
        assert call[
            "payload"
        ][
            "chat_template_kwargs"
        ] == {
            "enable_thinking": False,
        }


def test_each_benchmark_case_has_fresh_isolated_messages(
    tmp_path,
):
    captured_messages = []

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured_messages.append(
            json[
                "messages"
            ]
        )

        return successful_response(
            json
        )

    code = main(
        [
            "--endpoint",
            "http://example.invalid/chat",
            "--model",
            "test-model",
            "--case",
            "warm_reserved",
            "--case",
            "playful_challenger",
            "--output",
            str(
                tmp_path
                / "isolation.json"
            ),
        ],
        post=fake_post,
    )

    assert code == 0

    assert len(
        captured_messages
    ) == 12

    for messages in captured_messages:
        assert len(
            messages
        ) == 2

        assert [
            message["role"]
            for message
            in messages
        ] == [
            "system",
            "user",
        ]

    first = json.dumps(
        captured_messages[
            :6
        ]
    )

    second = json.dumps(
        captured_messages[
            6:
        ]
    )

    assert "Mara" in first
    assert "Tessa" not in first

    assert "Tessa" in second
    assert "Mara" not in second


def test_cli_records_failed_output_and_returns_nonzero(
    tmp_path,
):
    output = (
        tmp_path
        / "failed.json"
    )

    calls = 0

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        nonlocal calls
        calls += 1

        if output_from_payload(json) == "identity":
            return FakeResponse(
                content="not valid json"
            )

        return successful_response(
            json
        )

    code = main(
        [
            "--endpoint",
            "http://example.invalid/chat",
            "--model",
            "test-model",
            "--case",
            "warm_reserved",
            "--output",
            str(output),
        ],
        post=fake_post,
    )

    assert code == 1

    report = json.loads(
        output.read_text(
            encoding="utf-8"
        )
    )

    assert report[
        "aggregate"
    ][
        "failed_cases"
    ] == 1

    result = report[
        "results"
    ][0]

    assert result[
        "succeeded"
    ] is False

    assert result[
        "synthesis"
    ] is None

    identity = next(
        item
        for item
        in result[
            "outputs"
        ]
        if (
            item[
                "output"
            ]
            == "identity"
        )
    )

    assert (
        identity[
            "raw_content"
        ]
        == "not valid json"
    )

    assert (
        identity[
            "error"
        ][
            "type"
        ]
        == "SynthesisContractError"
    )


def test_cli_runs_all_cases_by_default(
    tmp_path,
):
    calls = []

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        calls.append(
            output_from_payload(
                json
            )
        )

        return successful_response(
            json
        )

    output = (
        tmp_path
        / "all.json"
    )

    code = main(
        [
            "--endpoint",
            "http://example.invalid/chat",
            "--model",
            "test-model",
            "--output",
            str(output),
        ],
        post=fake_post,
    )

    assert code == 0

    report = json.loads(
        output.read_text(
            encoding="utf-8"
        )
    )

    assert len(
        calls
    ) == report[
        "aggregate"
    ][
        "generated_requests"
    ]

    assert (
        report[
            "aggregate"
        ][
            "generated_requests"
        ]
        == (
            report[
                "aggregate"
            ][
                "total_cases"
            ]
            * 6
        )
    )

    assert len(
        calls
    ) >= 24


def test_cli_report_preserves_starting_context_canary_inputs(
    tmp_path,
):
    output = (
        tmp_path
        / "starting-context-canaries.json"
    )

    calls = []

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        calls.append(
            json
        )

        return successful_response(
            json
        )

    code = main(
        [
            "--endpoint",
            "http://example.invalid/chat",
            "--model",
            "test-model",
            "--case",
            "starting_context_canaries",
            "--output",
            str(output),
        ],
        post=fake_post,
    )

    assert code == 0

    report = json.loads(
        output.read_text(
            encoding="utf-8"
        )
    )

    assert report[
        "configuration"
    ][
        "case_ids"
    ] == [
        "starting_context_canaries"
    ]

    result = report[
        "results"
    ][0]

    answers = result[
        "questionnaire"
    ][
        "answers"
    ]

    for (
        question_id,
        value,
    ) in STARTING_CONTEXT_CANARY_ANSWERS:
        assert (
            answers[
                question_id
            ]
            == value
        )

    assert len(
        calls
    ) == 6
