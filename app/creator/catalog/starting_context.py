"""Starting-context section of the canonical companion-creation questionnaire."""

from app.creator.questions import (
    AnswerBinding,
    BindingMode,
    ConditionOperator,
    QuestionCondition,
    QuestionDefinition,
    QuestionKind,
)
from .builders import _option


STARTING_CONTEXT_QUESTIONS = (
    QuestionDefinition(
        id="starting_relationship",
        stage_id="starting_context",
        prompt=(
            "When the first conversation begins, how "
            "well should the two of you already know "
            "one another?"
        ),
        kind=QuestionKind.SINGLE_CHOICE,
        binding=AnswerBinding(
            "context.relationship_state"
        ),
        options=(
            _option(
                "first_meeting",
                "This is the first meeting",
                (
                    "There is no established shared "
                    "history between you yet."
                ),
            ),
            _option(
                "newly_acquainted",
                "You've only recently met",
                (
                    "There is some familiarity, but the "
                    "relationship is still new."
                ),
            ),
            _option(
                "familiar",
                "You already know each other fairly well",
                (
                    "There is established familiarity "
                    "and some shared history."
                ),
            ),
            _option(
                "close",
                "You already have a close bond",
                (
                    "Trust and meaningful shared history "
                    "are already established."
                ),
            ),
            _option(
                "something_else",
                "Something else entirely…",
                (
                    "The relationship should begin from "
                    "a different established state."
                ),
            ),
        ),
        help_text=(
            "This sets the relationship's starting point, "
            "not where it is supposed to end up. A first "
            "meeting can grow into closeness, and an "
            "established relationship can continue changing."
        ),
        guidance_note=(
            "Earlier Relationship questions described "
            "how this person tends to form closeness. "
            "This question describes what has actually "
            "been established when the runtime begins."
        ),
    ),
    QuestionDefinition(
        id="starting_relationship_other",
        stage_id="starting_context",
        prompt=(
            "How would you describe the relationship's "
            "starting point?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "context.relationship_state"
        ),
        condition=QuestionCondition(
            question_id="starting_relationship",
            operator=ConditionOperator.EQUALS,
            value="something_else",
        ),
        examples=(
            "We've known each other for years but only recently became close",
            "We used to know each other well and are reconnecting",
            "We know each other professionally but not personally",
        ),
        placeholder=(
            "Describe what is already true about the relationship..."
        ),
    ),
    QuestionDefinition(
        id="initial_user_facts",
        stage_id="starting_context",
        prompt=(
            "What should they already know about you?"
        ),
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "context.user_facts",
            mode=BindingMode.EXTEND,
        ),
        required=False,
        help_text=(
            "Use this for concrete facts or preferences "
            "you want them to begin knowing about you. "
            "You do not need to provide a biography; "
            "include only things that would actually be "
            "useful or meaningful from the start."
        ),
        examples=(
            (
                "I work nights, so my schedule is usually "
                "later than most people's."
            ),
            (
                "My sister's name is Dana and we talk "
                "pretty often."
            ),
            (
                "When I'm troubleshooting something, I "
                "usually prefer direct answers before "
                "long explanations."
            ),
            (
                "I'm learning guitar and I'm still very "
                "much a beginner."
            ),
        ),
        guidance_note=(
            "These will be treated as established facts "
            "about you because you supplied them here. "
            "They should not be inferred from your "
            "personality choices or invented later."
        ),
        placeholder=(
            "Optional — facts, preferences, routines, "
            "people, or current priorities they should "
            "already know about you..."
        ),
    ),
    QuestionDefinition(
        id="initial_companion_facts",
        stage_id="starting_context",
        prompt=(
            "Is there anything concrete about their own "
            "life or history that should already be true?"
        ),
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "context.companion_facts",
            mode=BindingMode.EXTEND,
        ),
        required=False,
        help_text=(
            "This is where concrete biography or established "
            "facts about their life belong. Earlier sections "
            "described temperament, values, interests, and "
            "preferences; this field can establish actual "
            "events or circumstances."
        ),
        examples=(
            (
                "They grew up near the coast and still "
                "feel unusually at home around the ocean."
            ),
            (
                "They studied architecture for several "
                "years before deciding it wasn't the life "
                "they wanted."
            ),
            (
                "They own an old mechanical camera that "
                "has a lot of sentimental value to them."
            ),
            (
                "They have never traveled outside their "
                "home country."
            ),
        ),
        guidance_note=(
            "Anything entered here becomes deliberate "
            "companion canon. Leaving it blank is better "
            "than inventing biography merely to fill the field."
        ),
        placeholder=(
            "Optional — established biography, history, "
            "circumstances, or other concrete facts about them..."
        ),
    ),
    QuestionDefinition(
        id="shared_history",
        stage_id="starting_context",
        prompt=(
            "What has already happened between the two "
            "of you that should be remembered?"
        ),
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "context.shared_history",
            mode=BindingMode.EXTEND,
        ),
        required=False,
        condition=QuestionCondition(
            question_id="starting_relationship",
            operator=ConditionOperator.NOT_EQUALS,
            value="first_meeting",
        ),
        help_text=(
            "Use this for events or conversations that "
            "you explicitly want treated as shared history. "
            "A few meaningful details are usually more "
            "useful than trying to manufacture an entire past."
        ),
        examples=(
            (
                "We originally met while talking about "
                "old science-fiction novels and ended up "
                "arguing about one for most of the evening."
            ),
            (
                "We've already talked several times about "
                "whether I should change careers."
            ),
            (
                "They helped me work through a difficult "
                "computer problem last week, and we both "
                "ended up laughing at how simple the cause was."
            ),
        ),
        guidance_note=(
            "Only describe things you intentionally want "
            "the system to treat as having happened. "
            "Do not add history merely because the chosen "
            "relationship state implies familiarity."
        ),
        placeholder=(
            "Optional — specific events, conversations, "
            "or moments that are already part of your shared history..."
        ),
    ),
    QuestionDefinition(
        id="ongoing_shared_context",
        stage_id="starting_context",
        prompt=(
            "Is anything already ongoing between you "
            "when the companion begins?"
        ),
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "context.shared_context",
            mode=BindingMode.EXTEND,
        ),
        required=False,
        condition=QuestionCondition(
            question_id="starting_relationship",
            operator=ConditionOperator.NOT_EQUALS,
            value="first_meeting",
        ),
        help_text=(
            "Think about unfinished conversations, shared "
            "projects, plans, recurring activities, or "
            "other things that are currently in progress."
        ),
        examples=(
            (
                "We're halfway through reading the same "
                "book and occasionally compare notes."
            ),
            (
                "We're planning a weekend trip but haven't "
                "decided where to go yet."
            ),
            (
                "They know I'm preparing for an interview "
                "next month and have been helping me practice."
            ),
            (
                "We've been slowly working through a list "
                "of classic films neither of us had seen."
            ),
        ),
        guidance_note=(
            "This should describe something genuinely "
            "ongoing at the starting point, rather than "
            "a behavior you want the companion to perform forever."
        ),
        placeholder=(
            "Optional — a project, plan, conversation, "
            "routine, or unresolved thread already in progress..."
        ),
    ),
    QuestionDefinition(
        id="additional_user_context",
        stage_id="starting_context",
        prompt=(
            "Is there anything else about your current "
            "life that would help them begin with the "
            "right context?"
        ),
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "context.user_facts",
            mode=BindingMode.EXTEND,
        ),
        required=False,
        help_text=(
            "This is useful for current circumstances that "
            "do not fit neatly into a short profile but "
            "would matter in conversations from the beginning."
        ),
        examples=(
            (
                "I'm currently deciding whether to move "
                "to another city, but I haven't made up "
                "my mind."
            ),
            (
                "Work has been unusually busy this month, "
                "so I may be more tired than usual."
            ),
            (
                "I'm trying to get back into reading "
                "regularly after not doing much of it "
                "for several years."
            ),
        ),
        guidance_note=(
            "Keep this factual. Instructions about how "
            "the companion should behave belong in the "
            "earlier personality, conversation, and "
            "relationship sections."
        ),
        placeholder=(
            "Optional — current circumstances or context "
            "that would be useful for them to already understand..."
        ),
    ),
)
