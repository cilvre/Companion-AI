"""
Canonical companion-creation questionnaire.

Questions describe a person rather than exposing internal assistant
configuration concepts.

Guidance content is presentation-agnostic:
- help_text gives a conversational nudge,
- examples show contrasting possibilities,
- guidance_note preserves important boundaries,
- placeholder guides freeform answers.

The browser creator decides how those elements are presented.
"""

from .basics import BASICS_QUESTIONS
from .personality import PERSONALITY_QUESTIONS
from .conversation import CONVERSATION_QUESTIONS
from .relationship import RELATIONSHIP_QUESTIONS
from .own_life import OWN_LIFE_QUESTIONS
from .voice_presentation import VOICE_PRESENTATION_QUESTIONS
from .starting_context import STARTING_CONTEXT_QUESTIONS
from app.creator.questions import QuestionnaireDefinition

DEFAULT_CREATOR_QUESTIONNAIRE = QuestionnaireDefinition(
    BASICS_QUESTIONS
    + PERSONALITY_QUESTIONS
    + CONVERSATION_QUESTIONS
    + RELATIONSHIP_QUESTIONS
    + OWN_LIFE_QUESTIONS
    + VOICE_PRESENTATION_QUESTIONS
    + STARTING_CONTEXT_QUESTIONS
)

__all__ = (
    "BASICS_QUESTIONS",
    "CONVERSATION_QUESTIONS",
    "DEFAULT_CREATOR_QUESTIONNAIRE",
    "OWN_LIFE_QUESTIONS",
    "PERSONALITY_QUESTIONS",
    "RELATIONSHIP_QUESTIONS",
    "STARTING_CONTEXT_QUESTIONS",
    "VOICE_PRESENTATION_QUESTIONS",
)
