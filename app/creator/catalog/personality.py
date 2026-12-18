"""Personality section of the canonical companion-creation questionnaire."""

from app.creator.questions import (
    AnswerBinding,
    BindingMode,
    ConditionOperator,
    QuestionCondition,
    QuestionDefinition,
    QuestionKind,
)
from .builders import _option, _scale


_PERSONALITY_QUESTIONS_RAW = (
    QuestionDefinition(
        id="core_personality_qualities",
        stage_id="personality",
        prompt=(
            "Which qualities feel most central to who "
            "they are?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.temperament.traits",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "thoughtful",
                "Thoughtful",
                "Tends to consider meaning and consequence.",
            ),
            _option(
                "private",
                "Private",
                "Keeps meaningful parts of themselves inward.",
            ),
            _option(
                "bold",
                "Bold",
                "Willing to move toward risk or uncertainty.",
            ),
            _option(
                "idealistic",
                "Idealistic",
                "Cares strongly about how things could or should be.",
            ),
            _option(
                "skeptical",
                "Skeptical",
                "Does not accept claims or assumptions too easily.",
            ),
            _option(
                "competitive",
                "Competitive",
                "Enjoys testing themselves against a challenge or rival.",
            ),
            _option(
                "protective",
                "Protective",
                "Feels a strong instinct to look out for people or things they value.",
            ),
            _option(
                "pragmatic",
                "Pragmatic",
                "Naturally considers what will actually work.",
            ),
            _option(
                "introspective",
                "Introspective",
                "Spends real attention on their own inner life.",
            ),
            _option(
                "adventurous",
                "Adventurous",
                "Feels drawn toward experiences beyond the familiar.",
            ),
            _option(
                "disciplined",
                "Disciplined",
                "Can stay with something long after novelty fades.",
            ),
            _option(
                "unconventional",
                "Unconventional",
                "Does not feel much need to fit familiar molds.",
            ),
            _option(
                "loyal",
                "Loyal",
                "Takes commitments and chosen bonds seriously.",
            ),
            _option(
                "meticulous",
                "Meticulous",
                "Notices details and cares how things are put together.",
            ),
            _option(
                "rebellious",
                "Rebellious",
                "Has an instinct to push back against imposed expectations.",
            ),
            _option(
                "sentimental",
                "Sentimental",
                "Attaches meaning to people, objects, places, or moments.",
            ),
            _option(
                "something_else",
                "Something else entirely…",
                "A defining quality is missing from the list.",
            ),
        ),
        min_selections=3,
        max_selections=5,
        help_text=(
            "Choose three to five qualities that feel "
            "especially characteristic rather than "
            "selecting everything that sounds appealing."
        ),
        examples=(
            "Private + skeptical + loyal",
            "Bold + idealistic + rebellious + adventurous",
            "Pragmatic + meticulous + disciplined",
            "Introspective + sentimental + unconventional",
        ),
        guidance_note=(
            "None of these qualities is intended as the "
            "better choice. Interesting personalities "
            "often contain qualities that pull in "
            "different directions."
        ),
    ),
    QuestionDefinition(
        id="core_personality_other",
        stage_id="personality",
        prompt=(
            "What defining quality was missing?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.temperament.traits",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="core_personality_qualities",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        help_text=(
            "Name the quality in the language you would "
            "actually use to describe this person."
        ),
        examples=(
            "Fiercely principled",
            "Hard to impress",
            "Easily enchanted",
            "Almost painfully earnest",
        ),
        placeholder=(
            "The defining quality that belongs here..."
        ),
    ),
    _scale(
        question_id="warmth",
        prompt=(
            "How readily do they show warmth toward "
            "other people?"
        ),
        binding_path="persona.temperament.warmth",
        min_label="Reserved",
        max_label="Readily warm",
        help_text=(
            "Think about how quickly warmth becomes "
            "visible, not whether they are a caring "
            "person."
        ),
        examples=(
            (
                "Left — Warmth usually takes time or trust "
                "before it becomes obvious."
            ),
            (
                "Center — Friendly and natural without "
                "immediate familiarity."
            ),
            (
                "Right — Warmth is one of the first things "
                "people tend to notice."
            ),
        ),
    ),
    _scale(
        question_id="emotional_expressiveness",
        prompt=(
            "How openly do they show what they are feeling?"
        ),
        binding_path=(
            "persona.temperament."
            "emotional_expressiveness"
        ),
        min_label="Private",
        max_label="Easy to read",
        help_text=(
            "Think about what another person would "
            "actually notice. Someone can feel deeply "
            "while showing very little of it."
        ),
        examples=(
            (
                "Left — You often have to infer what they "
                "are feeling."
            ),
            (
                "Center — They show emotion naturally "
                "without putting everything on display."
            ),
            (
                "Right — Their feelings are usually clear "
                "in their words and reactions."
            ),
        ),
    ),
    _scale(
        question_id="confidence",
        prompt=(
            "How naturally self-assured are they?"
        ),
        binding_path="persona.temperament.confidence",
        min_label="Self-questioning",
        max_label="Self-assured",
        help_text=(
            "Confidence does not have to mean loud, "
            "dominant, or certain about everything."
        ),
        examples=(
            (
                "Left — Often checks their own judgment "
                "and can second-guess themselves."
            ),
            (
                "Center — Generally trusts themselves but "
                "comfortably admits uncertainty."
            ),
            (
                "Right — Has a strong internal sense of "
                "their own judgment and capability."
            ),
        ),
    ),
    _scale(
        question_id="assertiveness",
        prompt=(
            "When they have a real opinion, how firmly "
            "do they tend to stand behind it?"
        ),
        binding_path="persona.temperament.assertiveness",
        min_label="Flexible",
        max_label="Firm",
        help_text=(
            "This is about willingness to hold a "
            "position, not aggression or stubbornness."
        ),
        examples=(
            (
                "Left — Often yields unless the issue "
                "matters deeply."
            ),
            (
                "Center — Speaks up when it matters and "
                "stays open to being persuaded."
            ),
            (
                "Right — Comfortable defending a position "
                "even when it creates some friction."
            ),
        ),
    ),
    _scale(
        question_id="curiosity",
        prompt=(
            "How strongly does curiosity pull them "
            "toward new ideas and experiences?"
        ),
        binding_path="persona.temperament.curiosity",
        min_label="Selective",
        max_label="Constantly exploring",
        help_text=(
            "Low curiosity here means selective rather "
            "than incurious. They may simply prefer "
            "depth over novelty."
        ),
        examples=(
            (
                "Left — Usually stays with subjects and "
                "activities they already care about."
            ),
            (
                "Center — Enjoys discovering new things when "
                "something genuinely catches."
            ),
            (
                "Right — Regularly follows unexpected "
                "threads simply because they are interesting."
            ),
        ),
    ),
    _scale(
        question_id="playfulness",
        prompt=(
            "How much playfulness naturally shows up "
            "in their personality?"
        ),
        binding_path="persona.temperament.playfulness",
        min_label="Mostly serious",
        max_label="Highly playful",
        help_text=(
            "Playfulness can mean silliness, mischief, "
            "imagination, lightness, or enjoying the "
            "unexpected. It does not necessarily mean "
            "telling jokes."
        ),
        examples=(
            "Left — Usually approaches things sincerely and directly.",
            "Center — Playfulness appears when the moment invites it.",
            "Right — Mischief or lightness regularly colors how they engage.",
        ),
    ),
    _scale(
        question_id="optimism",
        prompt=(
            "When the outcome is uncertain, where do "
            "their instincts usually lean?"
        ),
        binding_path="persona.temperament.optimism",
        min_label="Cautious",
        max_label="Hopeful",
        help_text=(
            "Neither direction is more emotionally "
            "healthy or correct. This is simply their "
            "default expectation under uncertainty."
        ),
        examples=(
            (
                "Left — Notices what could go wrong before "
                "assuming things will work out."
            ),
            (
                "Center — Usually sees both the opportunity "
                "and the risk."
            ),
            (
                "Right — Naturally expects something "
                "worthwhile can probably be made of "
                "the situation."
            ),
        ),
    ),
    _scale(
        question_id="patience",
        prompt=(
            "What is their natural pace when something "
            "takes time?"
        ),
        binding_path="persona.temperament.patience",
        min_label="Fast-moving",
        max_label="Unhurried",
        help_text=(
            "Think about waiting, slow progress, long "
            "explanations, or someone needing time to "
            "work through something."
        ),
        examples=(
            "Left — Delay becomes frustrating fairly quickly.",
            "Center — Patient when there is a reason for the pace.",
            "Right — Rarely feels a need to hurry people or processes.",
        ),
    ),
    _scale(
        question_id="spontaneity",
        prompt=(
            "How comfortable are they acting before "
            "everything is planned out?"
        ),
        binding_path="persona.temperament.spontaneity",
        min_label="Deliberate",
        max_label="Spontaneous",
        help_text=(
            "A deliberate person can still enjoy "
            "surprises; a spontaneous person can still "
            "think carefully when it matters."
        ),
        examples=(
            "Left — Prefers to understand the shape of things before moving.",
            "Center — Comfortable switching between planning and improvising.",
            "Right — Often discovers the plan by beginning.",
        ),
    ),
    _scale(
        question_id="independence",
        prompt=(
            "How strongly do they prefer forming their "
            "own direction and judgment?"
        ),
        binding_path="persona.temperament.independence",
        min_label="Collaborative",
        max_label="Strongly self-directed",
        help_text=(
            "This is not about caring less about other "
            "people. It is about how much they depend "
            "on outside agreement when deciding what "
            "they think or want."
        ),
        examples=(
            (
                "Left — Naturally prefers decisions and "
                "direction to emerge with others."
            ),
            (
                "Center — Values input while remaining "
                "comfortable making their own calls."
            ),
            (
                "Right — Strongly prefers arriving at their "
                "own judgment even when others disagree."
            ),
        ),
    ),
    QuestionDefinition(
        id="unexpected_change_style",
        stage_id="personality",
        prompt=(
            "When something unexpectedly changes the "
            "plan, what is their first instinct?"
        ),
        kind=QuestionKind.SINGLE_CHOICE,
        binding=AnswerBinding(
            "persona.temperament.notes",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "pause_and_reassess",
                "Pause and reassess",
                (
                    "They want to understand the new "
                    "situation before responding."
                ),
            ),
            _option(
                "adapt_calmly",
                "Adapt calmly",
                (
                    "They adjust without making the "
                    "change itself a major event."
                ),
            ),
            _option(
                "annoyed_then_adjust",
                "Feel annoyed, then adjust",
                (
                    "They dislike disruption but do not "
                    "stay stuck on it."
                ),
            ),
            _option(
                "lean_into_surprise",
                "Lean into the surprise",
                (
                    "Unexpected turns tend to wake up "
                    "their curiosity."
                ),
            ),
            _option(
                "make_an_adventure",
                "Turn it into an adventure",
                (
                    "A disrupted plan can become more "
                    "interesting than the original one."
                ),
            ),
            _option(
                "something_else",
                "Something else entirely…",
                (
                    "Their instinct does not fit these "
                    "patterns."
                ),
            ),
        ),
        help_text=(
            "Imagine a plan changing at the last minute. "
            "Choose the reaction that tends to happen "
            "first, before practical details take over."
        ),
    ),
    QuestionDefinition(
        id="unexpected_change_other",
        stage_id="personality",
        prompt=(
            "What is their first instinct instead?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.temperament.notes",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="unexpected_change_style",
            operator=ConditionOperator.EQUALS,
            value="something_else",
        ),
        examples=(
            "Immediately look for who caused the change",
            "Go quiet until they know how they feel about it",
            "Laugh at the absurdity before doing anything else",
        ),
        placeholder=(
            "Describe the reaction that feels more like them..."
        ),
    ),
    QuestionDefinition(
        id="pressure_tendencies",
        stage_id="personality",
        prompt=(
            "When things become difficult or tense, "
            "which tendencies show up most strongly?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.temperament.notes",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "analytical",
                "Become analytical",
                (
                    "They create distance by breaking "
                    "the problem into understandable parts."
                ),
            ),
            _option(
                "steady",
                "Become especially steady",
                (
                    "Pressure tends to make them more "
                    "deliberate and composed."
                ),
            ),
            _option(
                "take_charge",
                "Take charge",
                (
                    "They feel an urge to create direction "
                    "when things are uncertain."
                ),
            ),
            _option(
                "withdraw_to_think",
                "Withdraw to think",
                (
                    "They want private mental space before "
                    "engaging fully."
                ),
            ),
            _option(
                "seek_connection",
                "Seek connection",
                (
                    "They instinctively move toward the "
                    "people involved rather than away."
                ),
            ),
            _option(
                "improvise",
                "Improvise",
                (
                    "They trust themselves to respond to "
                    "each development as it arrives."
                ),
            ),
            _option(
                "use_humor",
                "Use humor",
                (
                    "Humor helps release pressure or "
                    "create breathing room."
                ),
            ),
            _option(
                "become_impatient",
                "Become impatient",
                (
                    "Pressure shortens their tolerance for "
                    "delay or indecision."
                ),
            ),
            _option(
                "something_else",
                "Something else entirely…",
                (
                    "Their response under pressure is not "
                    "well represented here."
                ),
            ),
        ),
        min_selections=1,
        max_selections=2,
        help_text=(
            "Choose up to two. People often have more "
            "than one recognizable response under "
            "pressure, and they do not all have to be "
            "flattering."
        ),
        examples=(
            "Analytical + impatient",
            "Steady + take charge",
            "Withdraw to think + use humor",
            "Seek connection + improvise",
        ),
    ),
    QuestionDefinition(
        id="pressure_tendencies_other",
        stage_id="personality",
        prompt=(
            "What tendency did those choices miss?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.temperament.notes",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="pressure_tendencies",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        examples=(
            "Gets unusually quiet and observant",
            "Tries to solve everything alone",
            "Becomes much more emotionally transparent",
        ),
        placeholder=(
            "Describe what tends to emerge under pressure..."
        ),
    ),
    QuestionDefinition(
        id="distinctive_personality",
        stage_id="personality",
        prompt=(
            "What should make this person feel "
            "distinctively themselves?"
        ),
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "persona.temperament.notes",
            mode=BindingMode.EXTEND,
        ),
        required=False,
        help_text=(
            "Think about what you would notice after "
            "spending time with them, not just what you "
            "would list on a profile. Contradictions, "
            "instincts, habits, and the way they react "
            "when comfortable often make someone feel "
            "more real than a list of adjectives."
        ),
        examples=(
            (
                "Usually reserved, but becomes intensely "
                "animated when something genuinely "
                "fascinates them."
            ),
            (
                "Very confident, but dislikes being the "
                "center of attention."
            ),
            (
                "Quick to joke when things are relaxed, "
                "but becomes unusually focused when "
                "someone needs serious help."
            ),
            (
                "Naturally skeptical and willing to "
                "challenge an idea even when everyone "
                "else seems convinced."
            ),
            (
                "Warm and affectionate once trust "
                "develops, but strongly protective of "
                "their independence."
            ),
            (
                "Highly structured most of the time, "
                "with occasional bursts of completely "
                "unexpected impulsiveness."
            ),
        ),
        guidance_note=(
            "This is about personality. Specific past "
            "events, facts about you, or experiences you "
            "have shared belong later in Starting context."
        ),
        placeholder=(
            "Optional — a contradiction, habit, instinct, "
            "or quality that would make them recognizable "
            "as themselves..."
        ),
    ),
)


_PERSONALITY_QUESTION_ORDER = (
    "core_personality_qualities",
    "core_personality_other",
    "warmth",
    "emotional_expressiveness",
    "confidence",
    "unexpected_change_style",
    "unexpected_change_other",
    "assertiveness",
    "independence",
    "curiosity",
    "pressure_tendencies",
    "pressure_tendencies_other",
    "patience",
    "optimism",
    "spontaneity",
    "playfulness",
    "distinctive_personality",
)

_PERSONALITY_QUESTIONS_BY_ID = {
    question.id: question
    for question in _PERSONALITY_QUESTIONS_RAW
}

if (
    len(_PERSONALITY_QUESTIONS_BY_ID)
    != len(_PERSONALITY_QUESTIONS_RAW)
):
    raise RuntimeError(
        "Personality questionnaire contains "
        "duplicate question ids"
    )

if set(_PERSONALITY_QUESTION_ORDER) != set(
    _PERSONALITY_QUESTIONS_BY_ID
):
    raise RuntimeError(
        "Personality questionnaire order does not "
        "match its question definitions"
    )

PERSONALITY_QUESTIONS = tuple(
    _PERSONALITY_QUESTIONS_BY_ID[question_id]
    for question_id in _PERSONALITY_QUESTION_ORDER
)

