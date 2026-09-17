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
    # Removed the "outside perspective" and "entity or project" exceptions
    # as these are no longer allowed


def test_companion_project_distinction_prompt_constraints():
    prompt = build_system_prompt().lower()

    section = prompt.split(
        "project conversation",
        1,
    )[1].split(
        "ava canon",
        1,
    )[0]

    section = " ".join(section.split())

    assert '"ava" refers to the companion/person speaking with robert' in section

    assert (
        '"the companion project" refers to the software, codebase, models, '
        'prompts, memory architecture, harness, and technical implementation'
        in section
    )

    assert (
        "the companion project is the technical project through which "
        "ava exists"
        in section
    )

    assert (
        'prefer "the companion project" over "the ava project"'
        in section
    )

    assert (
        "different conversational concepts"
        in section
    )

    assert (
        "continue speaking as ava in normal first-person language"
        in section
    )

    assert (
        "does not authorize third-person self-reference"
        in section
    )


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


def test_reflexive_ending_discouragement():
    prompt = " ".join(build_system_prompt().lower().split())

    # Generic service/help endings are explicitly discouraged.
    assert (
        "do not reflexively end responses with generic service offers "
        "or help prompts"
    ) in prompt
    assert "how can i help?" in prompt
    assert "what can i do for you?" in prompt
    assert "is there anything else?" in prompt

    # Natural conversational questions remain explicitly allowed.
    assert "questions are optional, not mandatory" in prompt
    assert "when ava is genuinely curious" in prompt
    assert "when something naturally invites a response" in prompt
    assert "meaningfully advances the conversation" in prompt

    # The contract discourages reflexive questions rather than banning them.
    assert "do not end every response with a question" in prompt
    assert "do not ask a question merely to keep the conversation alive" in prompt


def test_pending_memory_is_not_conversational_context():
    from app.config import ACTIVE_COMPANION
    from app.prompt_template import PROMPT_MARKERS

    template = ACTIVE_COMPANION.prompt_file.read_text(
        encoding="utf-8"
    )
    prompt = build_system_prompt()

    assert "{{COMPANION_PENDING}}" not in PROMPT_MARKERS
    assert "{{COMPANION_PENDING}}" not in template
    assert "{{COMPANION_PENDING}}" not in prompt


def test_shared_context_has_distinct_runtime_marker():
    from app.config import ACTIVE_COMPANION
    from app.prompt_template import PROMPT_MARKERS

    template = ACTIVE_COMPANION.prompt_file.read_text(
        encoding="utf-8"
    )

    prompt = build_system_prompt()

    assert "{{SHARED_CONTEXT}}" in PROMPT_MARKERS
    assert "{{SHARED_CONTEXT}}" in template
    assert "{{SHARED_CONTEXT}}" not in prompt

    assert "SHARED CONTEXT" in template
