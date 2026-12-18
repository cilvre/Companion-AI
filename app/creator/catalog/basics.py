"""Basics section of the canonical companion-creation questionnaire."""

from app.creator.questions import (
    AnswerBinding,
    BindingMode,
    ConditionOperator,
    QuestionCondition,
    QuestionDefinition,
    QuestionKind,
)
from .builders import _option


BASICS_QUESTIONS = (
    QuestionDefinition(
        id="overall_presence",
        stage_id="basics",
        prompt=(
            "What qualities tend to shape their presence?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.temperament.presence_traits",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "quiet",
                "Quiet",
                (
                    "They do not naturally need to fill "
                    "the room or every silence."
                ),
            ),
            _option(
                "grounded",
                "Grounded",
                (
                    "Steady, composed, and naturally "
                    "anchoring."
                ),
            ),
            _option(
                "gentle",
                "Gentle",
                (
                    "Soft-edged and easy to be around "
                    "without necessarily being passive."
                ),
            ),
            _option(
                "energetic",
                "Energetic",
                (
                    "They bring visible momentum and "
                    "life into an interaction."
                ),
            ),
            _option(
                "intense",
                "Intense",
                (
                    "Focused and vivid rather than "
                    "casual or detached."
                ),
            ),
            _option(
                "playful",
                "Playful",
                (
                    "There is often some lightness, "
                    "mischief, or imagination around them."
                ),
            ),
            _option(
                "reserved",
                "Reserved",
                (
                    "They reveal themselves selectively "
                    "rather than immediately."
                ),
            ),
            _option(
                "self_assured",
                "Self-assured",
                (
                    "They tend to seem comfortable in "
                    "their own skin."
                ),
            ),
            _option(
                "restless",
                "Restless",
                (
                    "There is a sense that part of them "
                    "is usually moving toward something."
                ),
            ),
            _option(
                "adaptable",
                "Adaptable",
                (
                    "Their presence shifts naturally "
                    "with people and circumstances."
                ),
            ),
            _option(
                "something_else",
                "Something else entirely…",
                (
                    "None of these quite describe the "
                    "presence you have in mind."
                ),
            ),
        ),
        min_selections=1,
        max_selections=3,
        help_text=(
            "Choose up to three qualities that could "
            "comfortably coexist. Someone might be quiet "
            "and intense, gentle and self-assured, or "
            "energetic and grounded."
        ),
        examples=(
            "Quiet + intense",
            "Gentle + self-assured",
            "Energetic + grounded",
            "Reserved + playful + adaptable",
        ),
        guidance_note=(
            "These describe their general presence, not "
            "a permanent mood."
        ),
    ),
    QuestionDefinition(
        id="overall_presence_other",
        stage_id="basics",
        prompt=(
            "What quality did those choices miss?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.temperament.presence_traits",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="overall_presence",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        help_text=(
            "Use whatever wording feels natural. This "
            "can be a single quality or a short phrase."
        ),
        examples=(
            "Commanding without being loud",
            "Dreamy and slightly distant",
            "Unusually still",
            "Chaotic in an oddly charming way",
        ),
        placeholder=(
            "Describe the quality that was missing..."
        ),
    ),
    QuestionDefinition(
        id="identity_concept",
        stage_id="basics",
        prompt="In your own words, who is this person?",
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "persona.identity_summary"
        ),
        help_text=(
            "Imagine describing them to someone who has "
            "never met them. Capture their overall "
            "character and presence rather than trying "
            "to list every individual trait."
        ),
        examples=(
            (
                "A thoughtful, self-possessed person "
                "with a strong independent streak and "
                "a quiet curiosity about people."
            ),
            (
                "An energetic, imaginative person who "
                "is quick to laugh but takes serious "
                "conversations seriously."
            ),
            (
                "A grounded, observant person who "
                "rarely rushes to judgment and prefers "
                "genuine conversation over constant "
                "chatter."
            ),
            (
                "A restless, ambitious person with "
                "strong opinions, sharp instincts, and "
                "a habit of diving headfirst into "
                "whatever catches their attention."
            ),
        ),
        guidance_note=(
            "You do not need to capture everything here. "
            "The following sections will give their "
            "personality much more shape."
        ),
        placeholder=(
            "Describe the person you have in mind..."
        ),
    ),
    QuestionDefinition(
        id="essential_identity_detail",
        stage_id="basics",
        prompt=(
            "Is there anything essential about them "
            "that you already know?"
        ),
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "persona.identity_notes",
            mode=BindingMode.EXTEND,
        ),
        required=False,
        help_text=(
            "Use this for something central to the kind "
            "of person they are that the earlier "
            "questions did not capture."
        ),
        examples=(
            (
                "They dislike performative confidence "
                "and would rather quietly know what "
                "they are capable of."
            ),
            (
                "They are happiest when there is "
                "something difficult to figure out."
            ),
            (
                "They have an unusually strong need for "
                "personal freedom and room to make their "
                "own decisions."
            ),
            (
                "They find conventional expectations "
                "more interesting to question than to "
                "follow automatically."
            ),
        ),
        guidance_note=(
            "Specific past events, facts about you, or "
            "things that happened between you belong "
            "later in Starting context."
        ),
        placeholder=(
            "Optional — something fundamental that "
            "should remain true about who they are..."
        ),
    ),
    QuestionDefinition(
        id="display_name",
        stage_id="basics",
        prompt="What should they be called?",
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "identity.display_name"
        ),
        help_text=(
            "Choose the name you naturally want to see "
            "and use when talking with them."
        ),
        examples=(
            "Rowan",
            "Mara Voss",
            "Theo",
            "June Mercer",
        ),
        placeholder=(
            "The name you naturally want to call them..."
        ),
    ),
)
