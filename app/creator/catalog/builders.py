"""Shared option and scale builders for the questionnaire sections."""

from app.creator.questions import (
    AnswerBinding,
    QuestionDefinition,
    QuestionKind,
    QuestionOption,
)


def _option(
    value,
    label,
    description=None,
):
    return QuestionOption(
        value=value,
        label=label,
        description=description,
    )


def _scale(
    *,
    question_id,
    prompt,
    binding_path,
    min_label,
    max_label,
    help_text,
    examples=(),
    stage_id="personality",
):
    return QuestionDefinition(
        id=question_id,
        stage_id=stage_id,
        prompt=prompt,
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            binding_path
        ),
        scale_min_label=min_label,
        scale_max_label=max_label,
        help_text=help_text,
        examples=examples,
    )
