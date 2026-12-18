"""Guard: the catalog package facade keeps its public surface.

Increment 1 of the large-file decomposition split turned
app/creator/catalog.py into a package whose __init__ re-exports
the same 8 public names every importer relies on. This test pins
that surface so a future edit cannot silently drop or rename one.
"""

from app.creator import catalog
from app.creator.questions import QuestionnaireDefinition

EXPECTED_PUBLIC_NAMES = {
    "BASICS_QUESTIONS",
    "CONVERSATION_QUESTIONS",
    "DEFAULT_CREATOR_QUESTIONNAIRE",
    "OWN_LIFE_QUESTIONS",
    "PERSONALITY_QUESTIONS",
    "RELATIONSHIP_QUESTIONS",
    "STARTING_CONTEXT_QUESTIONS",
    "VOICE_PRESENTATION_QUESTIONS",
}

SECTION_TUPLES = EXPECTED_PUBLIC_NAMES - {"DEFAULT_CREATOR_QUESTIONNAIRE"}


def test_facade_exports_exactly_the_public_names():
    assert set(catalog.__all__) == EXPECTED_PUBLIC_NAMES


def test_every_exported_name_resolves():
    for name in catalog.__all__:
        assert hasattr(catalog, name), name


def test_sections_are_nonempty_tuples_and_questionnaire_matches():
    total = 0
    for name in SECTION_TUPLES:
        section = getattr(catalog, name)
        assert isinstance(section, tuple), name
        assert section, name
        total += len(section)
    questionnaire = catalog.DEFAULT_CREATOR_QUESTIONNAIRE
    assert isinstance(questionnaire, QuestionnaireDefinition)
    assert len(questionnaire.questions) == total


def test_personality_order_guard_still_applies():
    # The personality module validates its order tuple at import
    # time (RuntimeError on duplicate/mismatched ids). The facade
    # must expose the ORDERED result, not the raw definitions.
    from app.creator.catalog.personality import (
        _PERSONALITY_QUESTION_ORDER,
        _PERSONALITY_QUESTIONS_RAW,
    )

    assert [q.id for q in catalog.PERSONALITY_QUESTIONS] == list(
        _PERSONALITY_QUESTION_ORDER
    )
    assert len(_PERSONALITY_QUESTIONS_RAW) == len(
        catalog.PERSONALITY_QUESTIONS
    )
