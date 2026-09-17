from dataclasses import replace

import pytest

from app.creator.catalog import DEFAULT_CREATOR_QUESTIONNAIRE
from app.creator.flow import QUESTIONNAIRE_STAGE_IDS
from app.creator.mapping import (
    SUPPORTED_BINDING_PATHS,
    QuestionnaireMappingError,
    map_questionnaire_answers,
)
from app.creator.questions import AnswerBinding
from app.creator.section_ownership import (
    BINDING_OWNERS,
    STAGE_BINDING_PATHS,
    SYNTHESIS_INPUT_PATHS,
    SynthesisOutput,
    binding_owner,
    synthesis_outputs_for_path,
    synthesis_outputs_for_stage,
    validate_binding_owner,
)
from app.creator.synthesis import SYNTHESIS_RESULT_FIELDS


def test_production_catalog_has_exactly_one_owner_per_binding():
    assert set(STAGE_BINDING_PATHS) == QUESTIONNAIRE_STAGE_IDS
    assert set(BINDING_OWNERS) == SUPPORTED_BINDING_PATHS
    for question in DEFAULT_CREATOR_QUESTIONNAIRE.questions:
        path = question.binding.path
        owners = [stage for stage, paths in STAGE_BINDING_PATHS.items() if path in paths]
        assert owners == [question.stage_id]
        validate_binding_owner(question.stage_id, path)


@pytest.mark.parametrize("stage,path", [
    ("personality", "persona.conversation.teasing"),
    ("conversation", "persona.relationship.challenge"),
    ("personality", "persona.identity_notes"),
    ("personality", "persona.temperament.presence_traits"),
    ("basics", "persona.temperament.notes"),
])
def test_mapper_rejects_foreign_stage_before_mapping(stage, path):
    questionnaire = DEFAULT_CREATOR_QUESTIONNAIRE
    question = next(q for q in questionnaire.questions if q.stage_id == stage)
    invalid = replace(question, binding=AnswerBinding(path))
    questionnaire = replace(questionnaire, questions=tuple(
        invalid if q.id == question.id else q for q in questionnaire.questions
    ))
    with pytest.raises(QuestionnaireMappingError, match="belongs to stage"):
        map_questionnaire_answers(questionnaire, {})


@pytest.mark.parametrize("stage,outputs", [
    ("basics", {"identity", "personality"}),
    ("personality", {"personality"}),
    ("conversation", {"conversation"}),
    ("relationship", {"relationship"}),
    ("own_life", {"inner_life"}),
    ("voice_presentation", {"presentation"}),
    ("starting_context", set()),
])
def test_stage_dependencies(stage, outputs):
    assert synthesis_outputs_for_stage(stage) == outputs


@pytest.mark.parametrize("path,output", [
    ("identity.display_name", "identity"),
    ("persona.identity_summary", "identity"),
    ("persona.identity_notes", "identity"),
    ("persona.temperament.presence_traits", "personality"),
    ("persona.temperament.notes", "personality"),
    ("persona.conversation.teasing", "conversation"),
    ("persona.relationship.challenge", "relationship"),
    ("persona.inner_life.values", "inner_life"),
    ("presentation.vocal_energy", "presentation"),
])
def test_changed_path_affects_only_its_output(path, output):
    assert synthesis_outputs_for_path(path) == {output}


def test_foundational_fields_have_basics_ownership():
    assert binding_owner("persona.identity_notes") == "basics"
    assert binding_owner("persona.temperament.presence_traits") == "basics"
    assert binding_owner("persona.temperament.traits") == "personality"
    assert binding_owner("persona.temperament.notes") == "personality"


def test_context_has_no_synthesis_dependencies():
    for path in STAGE_BINDING_PATHS["starting_context"]:
        assert synthesis_outputs_for_path(path) == frozenset()
    all_inputs = frozenset().union(*SYNTHESIS_INPUT_PATHS.values())
    assert not all_inputs.intersection(STAGE_BINDING_PATHS["starting_context"])
    assert set(SynthesisOutput) == set(SYNTHESIS_RESULT_FIELDS)
    assert all_inputs <= BINDING_OWNERS.keys()


@pytest.mark.parametrize("path", [
    "persona.custom_notes", "persona.conversation.new_field",
    "context.new_field", "presentation.voice_provider", "presentation.voice_name",
])
def test_undeclared_paths_fail_closed(path):
    with pytest.raises(ValueError, match="Unknown questionnaire binding path"):
        validate_binding_owner("basics", path)
    with pytest.raises(ValueError, match="Unknown questionnaire binding path"):
        synthesis_outputs_for_path(path)


def test_unknown_stage_fails_closed():
    with pytest.raises(ValueError, match="Unknown questionnaire stage"):
        synthesis_outputs_for_stage("future_stage")


def test_contract_is_immutable():
    with pytest.raises(TypeError):
        BINDING_OWNERS["persona.identity_notes"] = "personality"
    with pytest.raises(AttributeError):
        SYNTHESIS_INPUT_PATHS[SynthesisOutput.IDENTITY].add("context.user_facts")
