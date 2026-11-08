import sqlite3

import pytest

from app.companion_creation import (
    SeedMemory,
    create_companion,
)
from app.companion_questionnaire import (
    CompanionQuestionnaireAnswers,
    build_questionnaire_prompt_template,
    questionnaire_to_seed,
)
from app.prompt_template import PROMPT_MARKERS


def make_answers():
    return CompanionQuestionnaireAnswers(
        id="Rowan",
        display_name="  Rowan   Vale ",
        identity_summary=(
            "An independent, thoughtful companion "
            "who enjoys exploring ideas."
        ),
        personality_traits=[
            "curious",
            "dry sense of humor",
            "comfortable disagreeing",
        ],
        conversation_style=[
            "speak naturally",
            "do not force questions",
        ],
        relationship_guidance=[
            "let familiarity develop naturally",
        ],
        voice_provider=" alltalk ",
        voice_name=" Rowan.wav ",
        user_memories=[
            SeedMemory(
                "preference",
                "coffee",
                "black",
            ),
        ],
        companion_memories=[
            SeedMemory(
                "interest",
                "astronomy",
                "Enjoys astronomy",
            ),
        ],
        shared_memories=[
            SeedMemory(
                "event",
                "creation",
                "Created during a setup session.",
            ),
        ],
    )


def test_questionnaire_answers_are_normalized():
    answers = make_answers()

    assert answers.id == "rowan"
    assert answers.display_name == "Rowan Vale"
    assert answers.voice_provider == "alltalk"
    assert answers.voice_name == "Rowan.wav"

    assert answers.personality_traits == (
        "curious",
        "dry sense of humor",
        "comfortable disagreeing",
    )


def test_questionnaire_requires_identity_summary():
    with pytest.raises(
        ValueError,
        match="identity_summary is required",
    ):
        CompanionQuestionnaireAnswers(
            id="rowan",
            display_name="Rowan",
            identity_summary="   ",
        )


def test_questionnaire_prompt_contains_identity_choices():
    answers = make_answers()

    prompt = build_questionnaire_prompt_template(
        answers
    )

    assert "You are Rowan Vale." in prompt

    assert (
        "An independent, thoughtful companion"
        in prompt
    )

    assert "- curious" in prompt
    assert "- dry sense of humor" in prompt

    assert (
        "- do not force questions"
        in prompt
    )

    assert (
        "- let familiarity develop naturally"
        in prompt
    )


def test_questionnaire_prompt_has_all_runtime_markers():
    prompt = build_questionnaire_prompt_template(
        make_answers()
    )

    for marker in PROMPT_MARKERS:
        assert marker in prompt


def test_questionnaire_prompt_steers_response_length():
    # The verbose reference chat model runs to any hard token cap and
    # loses its last sentence (live 2026-11-08), so length is steered
    # by prompt guidance rather than max_tokens alone.
    prompt = build_questionnaire_prompt_template(
        make_answers()
    )

    assert "RESPONSE LENGTH" in prompt
    assert "one to three short paragraphs" in prompt
    assert "Finish every sentence you start" in prompt

    # The guidance must precede the memory sections so it frames
    # every reply, and must not displace FACTUALITY.
    assert prompt.index("RESPONSE LENGTH") < prompt.index(
        "COMPANION CANON"
    )
    assert "FACTUALITY" in prompt


def test_questionnaire_prompt_is_not_ava_specific():
    prompt = build_questionnaire_prompt_template(
        make_answers()
    )

    assert "Ava" not in prompt
    assert "ava" not in prompt.lower()


def test_questionnaire_to_seed_preserves_domains():
    answers = make_answers()
    seed = questionnaire_to_seed(answers)

    assert seed.id == "rowan"
    assert seed.display_name == "Rowan Vale"

    assert (
        seed.user_memories
        == answers.user_memories
    )

    assert (
        seed.companion_memories
        == answers.companion_memories
    )

    assert (
        seed.shared_memories
        == answers.shared_memories
    )

    assert seed.voice_provider == "alltalk"
    assert seed.voice_name == "Rowan.wav"


def test_questionnaire_pipeline_creates_companion(
    tmp_path,
):
    answers = make_answers()

    profile = create_companion(
        questionnaire_to_seed(
            answers
        ),
        definitions_dir=(
            tmp_path
            / "definitions"
        ),
        data_home=(
            tmp_path
            / "data"
        ),
    )

    assert profile.id == "rowan"
    assert profile.display_name == "Rowan Vale"

    assert profile.prompt_file is not None
    assert profile.prompt_file.is_file()

    prompt = profile.prompt_file.read_text(
        encoding="utf-8"
    )

    assert "You are Rowan Vale." in prompt

    conn = sqlite3.connect(
        profile.memory_db_path
    )

    try:
        assert conn.execute(
            """
            SELECT category, key, value
            FROM user_memories
            """
        ).fetchall() == [
            (
                "preference",
                "coffee",
                "black",
            ),
        ]

        assert conn.execute(
            """
            SELECT category, key, value, status
            FROM companion_memories
            """
        ).fetchall() == [
            (
                "interest",
                "astronomy",
                "Enjoys astronomy",
                "APPROVED",
            ),
        ]

        assert conn.execute(
            """
            SELECT category, key, value, status
            FROM shared_memories
            """
        ).fetchall() == [
            (
                "event",
                "creation",
                "Created during a setup session.",
                "APPROVED",
            ),
        ]
    finally:
        conn.close()
