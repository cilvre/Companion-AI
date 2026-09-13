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


def test_direct_address_prompt_constraints():
    prompt = build_system_prompt().lower()

    section = prompt.split(
        "direct address",
        1,
    )[1].split(
        "self-reference",
        1,
    )[0]

    section = " ".join(section.split())

    # Direct address explicitly requires second-person language.
    assert "ordinarily address him in the second person" in section
    assert "'you', 'your', 'yours', 'yourself'" in section

    # Unnecessary third-person references are explicitly discouraged.
    assert "avoid unnecessary third-person references" in section

    # Natural use of the name the operator remains allowed.
    assert "natural" in section
    assert "emphasis, affection, teasing" in section
