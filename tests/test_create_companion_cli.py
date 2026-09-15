from unittest.mock import patch

import create_companion as cli


def test_cancel_writes_nothing(
    capsys,
):
    answers = (
        cli.CompanionQuestionnaireAnswers(
            id="rowan",
            display_name="Rowan",
            identity_summary=(
                "A thoughtful companion."
            ),
        )
    )

    with patch.object(
        cli,
        "collect_answers",
        return_value=answers,
    ):
        with patch.object(
            cli,
            "ask_yes_no",
            return_value=False,
        ):
            with patch.object(
                cli,
                "create_companion",
            ) as create:
                result = cli.main()

    assert result == 0
    create.assert_not_called()

    output = capsys.readouterr().out

    assert (
        "Nothing was written."
        in output
    )


def test_confirm_invokes_creation_pipeline(
    tmp_path,
):
    answers = (
        cli.CompanionQuestionnaireAnswers(
            id="rowan",
            display_name="Rowan",
            identity_summary=(
                "A thoughtful companion."
            ),
        )
    )

    profile = type(
        "Profile",
        (),
        {
            "id": "rowan",
            "definition_dir": (
                tmp_path
                / "definitions"
                / "rowan"
            ),
            "data_dir": (
                tmp_path
                / "data"
                / "companions"
                / "rowan"
            ),
        },
    )()

    with patch.object(
        cli,
        "collect_answers",
        return_value=answers,
    ):
        with patch.object(
            cli,
            "ask_yes_no",
            return_value=True,
        ):
            with patch.object(
                cli,
                "questionnaire_to_seed",
            ) as to_seed:
                seed = object()
                to_seed.return_value = seed

                with patch.object(
                    cli,
                    "create_companion",
                    return_value=profile,
                ) as create:
                    result = cli.main()

    assert result == 0

    to_seed.assert_called_once_with(
        answers
    )

    create.assert_called_once_with(
        seed
    )


def test_collision_returns_failure(
    capsys,
):
    answers = (
        cli.CompanionQuestionnaireAnswers(
            id="ava",
            display_name="Ava",
            identity_summary=(
                "Existing companion."
            ),
        )
    )

    with patch.object(
        cli,
        "collect_answers",
        return_value=answers,
    ):
        with patch.object(
            cli,
            "ask_yes_no",
            return_value=True,
        ):
            with patch.object(
                cli,
                "create_companion",
                side_effect=(
                    cli.CompanionCreationConflict(
                        "already exists"
                    )
                ),
            ):
                result = cli.main()

    assert result == 1

    output = capsys.readouterr().out

    assert "Creation failed" in output
    assert "already exists" in output


def test_yes_no_defaults_to_no():
    with patch(
        "builtins.input",
        return_value="",
    ):
        assert (
            cli.ask_yes_no(
                "Create?"
            )
            is False
        )


def test_yes_no_accepts_yes():
    with patch(
        "builtins.input",
        return_value="yes",
    ):
        assert (
            cli.ask_yes_no(
                "Create?"
            )
            is True
        )
