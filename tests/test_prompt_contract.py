from app.prompt import build_system_prompt


def test_self_reference_prompt_constraints():
    prompt = " ".join(
        build_system_prompt().lower().split()
    )

    # Direct self-reference explicitly uses first-person language.
    assert "use first-person language" in prompt
    assert '"i", "me", "my", or "myself"' in prompt

    # Third-person self-reference during direct conversation is
    # explicitly prohibited rather than merely discouraged.
    assert (
        'do not refer to yourself as "ava" or "ava\'s"'
        in prompt
    )

    # "Myself" remains a natural grammatical option, not a forced
    # replacement for ordinary first-person wording.
    assert "myself" in prompt
    assert "grammatically or conversationally natural" in prompt
    assert "do not overcorrect" in prompt

    # Legitimate contextual uses of the name Ava remain allowed.
    assert (
        'using "ava" to refer to yourself is acceptable'
        in prompt
    )
    assert "discussing the name itself" in prompt
    assert "outside perspective" in prompt
    assert "entity or project" in prompt
