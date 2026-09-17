from dataclasses import dataclass
from enum import Enum
import re
import unicodedata

from app.creator.flow import (
    QUESTIONNAIRE_STAGE_IDS,
)


_IDENTIFIER = re.compile(
    r"^[a-z][a-z0-9_]*$"
)

_BINDING_PATH = re.compile(
    r"^[a-z][a-z0-9_]*"
    r"(?:\.[a-z][a-z0-9_]*)+$"
)


def _clean_required(
    value,
    field_name,
):
    if not isinstance(value, str):
        raise TypeError(
            f"{field_name} must be a string"
        )

    cleaned = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    if not cleaned:
        raise ValueError(
            f"{field_name} is required"
        )

    return cleaned


def _clean_optional(
    value,
):
    if value is None:
        return None

    if not isinstance(value, str):
        raise TypeError(
            "Optional text must be a string or None"
        )

    cleaned = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    return cleaned or None


class QuestionKind(str, Enum):
    SINGLE_CHOICE = "single_choice"
    MULTI_CHOICE = "multi_choice"
    SCALE = "scale"
    SHORT_TEXT = "short_text"
    LONG_TEXT = "long_text"


class BindingMode(str, Enum):
    REPLACE = "replace"
    EXTEND = "extend"


class ConditionOperator(str, Enum):
    EQUALS = "equals"
    NOT_EQUALS = "not_equals"
    INCLUDES = "includes"


@dataclass(frozen=True)
class QuestionOption:
    value: str
    label: str
    description: str | None = None

    def __post_init__(self):
        value = _clean_required(
            self.value,
            "option value",
        )

        label = _clean_required(
            self.label,
            "option label",
        )

        if not _IDENTIFIER.fullmatch(
            value
        ):
            raise ValueError(
                "Question option value must be "
                "a stable lowercase identifier"
            )

        object.__setattr__(
            self,
            "value",
            value,
        )

        object.__setattr__(
            self,
            "label",
            label,
        )

        object.__setattr__(
            self,
            "description",
            _clean_optional(
                self.description
            ),
        )


@dataclass(frozen=True)
class AnswerBinding:
    """
    Destination for one questionnaire answer.

    Semantic validation against PersonaBlueprint and the other creation
    models belongs to the later answer-mapping layer.
    """

    path: str
    mode: BindingMode | str = (
        BindingMode.REPLACE
    )

    def __post_init__(self):
        path = _clean_required(
            self.path,
            "binding path",
        )

        if not _BINDING_PATH.fullmatch(
            path
        ):
            raise ValueError(
                "Invalid answer binding path: "
                f"{path!r}"
            )

        try:
            mode = BindingMode(
                self.mode
            )
        except ValueError as exc:
            raise ValueError(
                "Unsupported answer binding mode: "
                f"{self.mode!r}"
            ) from exc

        object.__setattr__(
            self,
            "path",
            path,
        )

        object.__setattr__(
            self,
            "mode",
            mode,
        )


@dataclass(frozen=True)
class QuestionCondition:
    question_id: str
    operator: ConditionOperator | str
    value: str | int

    def __post_init__(self):
        question_id = _clean_required(
            self.question_id,
            "condition question_id",
        )

        if not _IDENTIFIER.fullmatch(
            question_id
        ):
            raise ValueError(
                "Invalid condition question_id: "
                f"{question_id!r}"
            )

        try:
            operator = ConditionOperator(
                self.operator
            )
        except ValueError as exc:
            raise ValueError(
                "Unsupported condition operator: "
                f"{self.operator!r}"
            ) from exc

        if (
            isinstance(self.value, bool)
            or not isinstance(
                self.value,
                (str, int),
            )
        ):
            raise TypeError(
                "Condition value must be a string "
                "or integer"
            )

        object.__setattr__(
            self,
            "question_id",
            question_id,
        )

        object.__setattr__(
            self,
            "operator",
            operator,
        )


@dataclass(frozen=True)
class QuestionDefinition:
    id: str
    stage_id: str
    prompt: str
    kind: QuestionKind | str
    binding: AnswerBinding

    required: bool = True
    help_text: str | None = None
    examples: tuple[str, ...] = ()
    guidance_note: str | None = None
    placeholder: str | None = None

    options: tuple[QuestionOption, ...] = ()
    min_selections: int | None = None
    max_selections: int | None = None

    condition: QuestionCondition | None = None

    scale_min_label: str | None = None
    scale_max_label: str | None = None

    def __post_init__(self):
        question_id = _clean_required(
            self.id,
            "question id",
        )

        stage_id = _clean_required(
            self.stage_id,
            "stage_id",
        )

        prompt = _clean_required(
            self.prompt,
            "question prompt",
        )

        if not _IDENTIFIER.fullmatch(
            question_id
        ):
            raise ValueError(
                "Question id must be a stable "
                "lowercase identifier"
            )

        if stage_id not in QUESTIONNAIRE_STAGE_IDS:
            raise ValueError(
                "Question stage is not a "
                "questionnaire stage: "
                f"{stage_id!r}"
            )

        try:
            kind = QuestionKind(
                self.kind
            )
        except ValueError as exc:
            raise ValueError(
                "Unsupported question kind: "
                f"{self.kind!r}"
            ) from exc

        if not isinstance(
            self.binding,
            AnswerBinding,
        ):
            raise TypeError(
                "binding must be an AnswerBinding"
            )

        if not isinstance(
            self.required,
            bool,
        ):
            raise TypeError(
                "required must be boolean"
            )

        examples = tuple(
            self.examples
        )

        if not all(
            isinstance(
                example,
                str,
            )
            for example in examples
        ):
            raise TypeError(
                "examples must contain strings"
            )

        cleaned_examples = []

        for example in examples:
            cleaned = " ".join(
                unicodedata.normalize(
                    "NFKC",
                    example,
                ).split()
            )

            if not cleaned:
                raise ValueError(
                    "examples cannot contain "
                    "blank entries"
                )

            cleaned_examples.append(
                cleaned
            )

        options = tuple(
            self.options
        )

        if not all(
            isinstance(
                option,
                QuestionOption,
            )
            for option in options
        ):
            raise TypeError(
                "options must contain "
                "QuestionOption records"
            )

        option_values = [
            option.value
            for option in options
        ]

        if len(option_values) != len(
            set(option_values)
        ):
            raise ValueError(
                "Question option values must "
                "be unique"
            )

        if kind in (
            QuestionKind.SINGLE_CHOICE,
            QuestionKind.MULTI_CHOICE,
        ):
            if len(options) < 2:
                raise ValueError(
                    "Choice questions require "
                    "at least two options"
                )
        elif options:
            raise ValueError(
                "Only choice questions may "
                "define options"
            )

        min_selections = self.min_selections
        max_selections = self.max_selections

        if kind is not QuestionKind.MULTI_CHOICE:
            if (
                min_selections is not None
                or max_selections is not None
            ):
                raise ValueError(
                    "Selection bounds may only be "
                    "used with multi-choice questions"
                )
        else:
            for name, value in (
                ("min_selections", min_selections),
                ("max_selections", max_selections),
            ):
                if value is None:
                    continue

                if (
                    isinstance(value, bool)
                    or not isinstance(value, int)
                ):
                    raise TypeError(
                        f"{name} must be an integer or None"
                    )

                if value < 1:
                    raise ValueError(
                        f"{name} must be at least 1"
                    )

                if value > len(options):
                    raise ValueError(
                        f"{name} cannot exceed the "
                        "number of available options"
                    )

            if (
                min_selections is not None
                and max_selections is not None
                and min_selections > max_selections
            ):
                raise ValueError(
                    "min_selections cannot exceed "
                    "max_selections"
                )

        if (
            kind is QuestionKind.SCALE
            and self.binding.mode
            is BindingMode.EXTEND
        ):
            raise ValueError(
                "Scale questions cannot extend "
                "a collection binding"
            )

        condition = self.condition

        if (
            condition is not None
            and not isinstance(
                condition,
                QuestionCondition,
            )
        ):
            raise TypeError(
                "condition must be a "
                "QuestionCondition or None"
            )

        if (
            condition is not None
            and condition.question_id
            == question_id
        ):
            raise ValueError(
                "A question cannot depend "
                "on itself"
            )

        min_label = _clean_optional(
            self.scale_min_label
        )

        max_label = _clean_optional(
            self.scale_max_label
        )

        if kind is QuestionKind.SCALE:
            if bool(min_label) != bool(max_label):
                raise ValueError(
                    "Scale endpoint labels must "
                    "either both be set or both "
                    "be omitted"
                )
        elif (
            min_label is not None
            or max_label is not None
        ):
            raise ValueError(
                "Scale labels may only be used "
                "with scale questions"
            )

        object.__setattr__(
            self,
            "id",
            question_id,
        )

        object.__setattr__(
            self,
            "stage_id",
            stage_id,
        )

        object.__setattr__(
            self,
            "prompt",
            prompt,
        )

        object.__setattr__(
            self,
            "kind",
            kind,
        )

        object.__setattr__(
            self,
            "help_text",
            _clean_optional(
                self.help_text
            ),
        )

        object.__setattr__(
            self,
            "examples",
            tuple(
                cleaned_examples
            ),
        )

        object.__setattr__(
            self,
            "guidance_note",
            _clean_optional(
                self.guidance_note
            ),
        )

        object.__setattr__(
            self,
            "placeholder",
            _clean_optional(
                self.placeholder
            ),
        )

        object.__setattr__(
            self,
            "options",
            options,
        )

        object.__setattr__(
            self,
            "scale_min_label",
            min_label,
        )

        object.__setattr__(
            self,
            "scale_max_label",
            max_label,
        )


def condition_matches(
    condition,
    answers,
):
    if not isinstance(
        condition,
        QuestionCondition,
    ):
        raise TypeError(
            "condition must be a QuestionCondition"
        )

    if condition.question_id not in answers:
        return False

    actual = answers[
        condition.question_id
    ]

    if (
        condition.operator
        is ConditionOperator.EQUALS
    ):
        return actual == condition.value

    if (
        condition.operator
        is ConditionOperator.NOT_EQUALS
    ):
        return actual != condition.value

    if (
        condition.operator
        is ConditionOperator.INCLUDES
    ):
        if isinstance(
            actual,
            (tuple, list, set, frozenset),
        ):
            return condition.value in actual

        return False

    raise RuntimeError(
        "Unhandled condition operator"
    )


def question_is_visible(
    question,
    answers,
):
    if not isinstance(
        question,
        QuestionDefinition,
    ):
        raise TypeError(
            "question must be a QuestionDefinition"
        )

    if question.condition is None:
        return True

    return condition_matches(
        question.condition,
        answers,
    )


@dataclass(frozen=True)
class QuestionnaireDefinition:
    """
    Ordered declarative questionnaire.

    Conditional dependencies may only reference earlier questions.
    This keeps navigation deterministic and prevents dependency cycles.
    """

    questions: tuple[QuestionDefinition, ...]

    def __post_init__(self):
        questions = tuple(
            self.questions
        )

        if not all(
            isinstance(
                question,
                QuestionDefinition,
            )
            for question in questions
        ):
            raise TypeError(
                "questions must contain "
                "QuestionDefinition records"
            )

        seen = set()

        for question in questions:
            if question.id in seen:
                raise ValueError(
                    "Duplicate question id: "
                    f"{question.id!r}"
                )

            if question.condition is not None:
                dependency = (
                    question.condition.question_id
                )

                if dependency not in seen:
                    raise ValueError(
                        "Conditional question "
                        f"{question.id!r} must depend "
                        "on an earlier question"
                    )

            seen.add(
                question.id
            )

        object.__setattr__(
            self,
            "questions",
            questions,
        )

    def question(
        self,
        question_id,
    ):
        for question in self.questions:
            if question.id == question_id:
                return question

        raise KeyError(
            question_id
        )

    def questions_for_stage(
        self,
        stage_id,
    ):
        return tuple(
            question
            for question in self.questions
            if question.stage_id == stage_id
        )

    def visible_questions(
        self,
        stage_id,
        answers,
    ):
        return tuple(
            question
            for question in self.questions
            if (
                question.stage_id == stage_id
                and question_is_visible(
                    question,
                    answers,
                )
            )
        )
