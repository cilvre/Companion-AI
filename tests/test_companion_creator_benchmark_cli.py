import json

from app.creator.benchmark_cli import (
    main,
)


def synthesis_json():
    return json.dumps(
        {
            "identity": (
                "A distinct person."
            ),
            "personality": (
                "Their personality preserves the "
                "configured tensions."
            ),
            "conversation": (
                "Their conversational behavior "
                "follows the structured design."
            ),
            "relationship": (
                "Their relationship style does not "
                "invent shared history."
            ),
            "inner_life": (
                "They have their own values and "
                "motivations."
            ),
            "presentation": (
                "Their presentation follows the "
                "specified vocal qualities."
            ),
        }
    )


class FakeResponse:
    def __init__(
        self,
        *,
        content=None,
        model="reported-model",
    ):
        self._content = (
            synthesis_json()
            if content is None
            else content
        )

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


def test_cli_writes_reproducible_json_report(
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

        return FakeResponse()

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
    ] == 1

    assert report[
        "benchmark"
    ] == "persona_synthesis"

    assert report[
        "configuration"
    ][
        "requested_model"
    ] == "requested-model"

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

    result = report[
        "results"
    ][0]

    assert result[
        "case_id"
    ] == "warm_reserved"

    assert result[
        "succeeded"
    ] is True

    assert result[
        "metadata"
    ][
        "reported_model"
    ] == "reported-model"

    assert result[
        "metadata"
    ][
        "total_tokens"
    ] == 350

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

    assert result[
        "error"
    ] is None

    assert len(
        captured
    ) == 1


def test_each_benchmark_case_has_fresh_messages(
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

        return FakeResponse()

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
    ) == 2

    for messages in captured_messages:
        assert len(
            messages
        ) == 2

        assert [
            message["role"]
            for message in messages
        ] == [
            "system",
            "user",
        ]

    first = json.dumps(
        captured_messages[0]
    )

    second = json.dumps(
        captured_messages[1]
    )

    assert "Mara" in first
    assert "Tessa" not in first

    assert "Tessa" in second
    assert "Mara" not in second


def test_cli_records_failed_case_and_returns_nonzero(
    tmp_path,
):
    output = (
        tmp_path
        / "failed.json"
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
        post=lambda *args, **kwargs: (
            FakeResponse(
                content="not valid json"
            )
        ),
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

    assert result[
        "raw_content"
    ] == "not valid json"

    assert result[
        "error"
    ][
        "type"
    ] in {
        "ValueError",
        "SynthesisContractError",
    }


def test_cli_runs_all_cases_by_default(
    tmp_path,
):
    calls = []

    def fake_post(
        *args,
        **kwargs,
    ):
        calls.append(
            1
        )

        return FakeResponse()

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
        "total_cases"
    ]

    assert len(
        calls
    ) >= 4
