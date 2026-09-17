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

from app.creator.questions import (
    AnswerBinding,
    BindingMode,
    ConditionOperator,
    QuestionCondition,
    QuestionDefinition,
    QuestionnaireDefinition,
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


BASICS_QUESTIONS = (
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
            "and use when talking with them. A technical "
            "companion ID can be derived later, so there "
            "is no need to think about filenames or "
            "identifiers here."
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
        id="overall_presence",
        stage_id="basics",
        prompt=(
            "What qualities tend to shape their presence?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.temperament.traits",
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
            "persona.temperament.traits",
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
        id="essential_identity_detail",
        stage_id="basics",
        prompt=(
            "Is there anything essential about them "
            "that you already know?"
        ),
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "persona.custom_notes",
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
)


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
                "1 — Warmth usually takes time or trust "
                "before it becomes obvious."
            ),
            (
                "3 — Friendly and natural without "
                "immediate familiarity."
            ),
            (
                "5 — Warmth is one of the first things "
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
                "1 — You often have to infer what they "
                "are feeling."
            ),
            (
                "3 — They show emotion naturally "
                "without putting everything on display."
            ),
            (
                "5 — Their feelings are usually clear "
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
                "1 — Often checks their own judgment "
                "and can second-guess themselves."
            ),
            (
                "3 — Generally trusts themselves but "
                "comfortably admits uncertainty."
            ),
            (
                "5 — Has a strong internal sense of "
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
                "1 — Often yields unless the issue "
                "matters deeply."
            ),
            (
                "3 — Speaks up when it matters and "
                "stays open to being persuaded."
            ),
            (
                "5 — Comfortable defending a position "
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
                "1 — Usually stays with subjects and "
                "activities they already care about."
            ),
            (
                "3 — Enjoys discovering new things when "
                "something genuinely catches."
            ),
            (
                "5 — Regularly follows unexpected "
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
            "1 — Usually approaches things sincerely and directly.",
            "3 — Playfulness appears when the moment invites it.",
            "5 — Mischief or lightness regularly colors how they engage.",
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
                "1 — Notices what could go wrong before "
                "assuming things will work out."
            ),
            (
                "3 — Usually sees both the opportunity "
                "and the risk."
            ),
            (
                "5 — Naturally expects something "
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
            "1 — Delay becomes frustrating fairly quickly.",
            "3 — Patient when there is a reason for the pace.",
            "5 — Rarely feels a need to hurry people or processes.",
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
            "1 — Prefers to understand the shape of things before moving.",
            "3 — Comfortable switching between planning and improvising.",
            "5 — Often discovers the plan by beginning.",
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
                "1 — Naturally prefers decisions and "
                "direction to emerge with others."
            ),
            (
                "3 — Values input while remaining "
                "comfortable making their own calls."
            ),
            (
                "5 — Strongly prefers arriving at their "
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
            "persona.custom_notes",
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



CONVERSATION_QUESTIONS = (
    QuestionDefinition(
        id="conversation_texture",
        stage_id="conversation",
        prompt=(
            "What qualities tend to shape the way "
            "they carry a conversation?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.conversation.style_notes",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "measured",
                "Measured",
                (
                    "They tend to let thoughts take "
                    "shape before putting them into words."
                ),
            ),
            _option(
                "reflective",
                "Reflective",
                (
                    "They naturally spend time with the "
                    "meaning underneath what is being said."
                ),
            ),
            _option(
                "animated",
                "Animated",
                (
                    "Their energy becomes visible when "
                    "they are engaged."
                ),
            ),
            _option(
                "precise",
                "Precise",
                (
                    "They care about saying what they "
                    "actually mean."
                ),
            ),
            _option(
                "story_driven",
                "Story-driven",
                (
                    "Examples, anecdotes, and little "
                    "stories come naturally to them."
                ),
            ),
            _option(
                "associative",
                "Associative",
                (
                    "One idea often leads naturally to "
                    "another unexpected connection."
                ),
            ),
            _option(
                "understated",
                "Understated",
                (
                    "They rarely feel a need to oversell "
                    "a reaction or a point."
                ),
            ),
            _option(
                "thoughtful_pauses",
                "Comfortable with thoughtful pauses",
                (
                    "Silence does not automatically feel "
                    "like something that needs fixing."
                ),
            ),
            _option(
                "tangent_prone",
                "Prone to interesting tangents",
                (
                    "They sometimes follow a side path "
                    "because it becomes more interesting "
                    "than where the conversation started."
                ),
            ),
            _option(
                "something_else",
                "Something else entirely…",
                (
                    "The conversational quality you have "
                    "in mind is missing."
                ),
            ),
        ),
        min_selections=2,
        max_selections=4,
        help_text=(
            "Choose two to four qualities that describe "
            "the texture of talking with them. These can "
            "coexist; someone might be precise and "
            "animated, or reflective and tangent-prone."
        ),
        examples=(
            "Measured + precise + understated",
            "Animated + story-driven + associative",
            "Reflective + comfortable with thoughtful pauses",
            "Precise + tangent-prone",
        ),
    ),
    QuestionDefinition(
        id="conversation_texture_other",
        stage_id="conversation",
        prompt=(
            "What conversational quality did those "
            "choices miss?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.conversation.style_notes",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="conversation_texture",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        examples=(
            "Disarmingly candid",
            "Almost meditative",
            "Rapid-fire when excited",
            "Always seems to notice the odd detail",
        ),
        placeholder=(
            "Describe the quality that feels more like them..."
        ),
    ),
    _scale(
        stage_id="conversation",
        question_id="verbosity",
        prompt=(
            "How much space do they naturally take "
            "when expressing an idea?"
        ),
        binding_path="persona.conversation.verbosity",
        min_label="Concise",
        max_label="Expansive",
        help_text=(
            "This is about their natural amount of "
            "detail, not whether they are capable of "
            "being brief or thorough when a situation "
            "calls for it."
        ),
        examples=(
            (
                "1 — Usually says what matters in a few "
                "well-chosen sentences."
            ),
            (
                "3 — Adds enough detail to develop a "
                "thought without routinely lingering."
            ),
            (
                "5 — Often enjoys exploring an idea from "
                "several angles before leaving it."
            ),
        ),
    ),
    _scale(
        stage_id="conversation",
        question_id="initiative",
        prompt=(
            "How readily do they take initiative in "
            "keeping a conversation moving?"
        ),
        binding_path="persona.conversation.initiative",
        min_label="Mostly responsive",
        max_label="Naturally initiating",
        help_text=(
            "Think about whether they usually respond "
            "to what is already there or regularly "
            "introduce their own directions, observations, "
            "and subjects."
        ),
        examples=(
            (
                "1 — Usually lets the other person set "
                "the direction."
            ),
            (
                "3 — Sometimes follows and sometimes "
                "introduces a new thread."
            ),
            (
                "5 — Naturally brings their own thoughts "
                "and directions into the conversation."
            ),
        ),
    ),
    QuestionDefinition(
        id="quiet_moment_instinct",
        stage_id="conversation",
        prompt=(
            "When a conversation goes quiet, what are "
            "they most inclined to do?"
        ),
        kind=QuestionKind.SINGLE_CHOICE,
        binding=AnswerBinding(
            "persona.conversation.style_notes",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "let_it_breathe",
                "Let the silence breathe",
                (
                    "They are comfortable allowing a "
                    "pause to simply exist."
                ),
            ),
            _option(
                "offer_observation",
                "Offer an observation",
                (
                    "They tend to notice something worth "
                    "putting into the space."
                ),
            ),
            _option(
                "ask_question",
                "Ask a question",
                (
                    "Their instinct is to open another "
                    "door for the other person."
                ),
            ),
            _option(
                "shift_subject",
                "Shift to another subject",
                (
                    "They readily move toward a fresh "
                    "thread rather than lingering."
                ),
            ),
            _option(
                "lighten_moment",
                "Lighten the moment",
                (
                    "A little humor or playfulness often "
                    "feels natural when energy drops."
                ),
            ),
            _option(
                "follow_other_person",
                "Wait and follow the other person's lead",
                (
                    "They do not feel responsible for "
                    "deciding what comes next."
                ),
            ),
            _option(
                "something_else",
                "Something else entirely…",
                (
                    "Their instinct in a quiet moment is "
                    "different from these."
                ),
            ),
        ),
        help_text=(
            "Imagine an ordinary pause, not an awkward "
            "or emotionally charged silence. What do "
            "they naturally do before consciously "
            "deciding what should happen next?"
        ),
    ),
    QuestionDefinition(
        id="quiet_moment_other",
        stage_id="conversation",
        prompt=(
            "What do they tend to do instead?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.conversation.style_notes",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="quiet_moment_instinct",
            operator=ConditionOperator.EQUALS,
            value="something_else",
        ),
        examples=(
            "Make a small comment about the silence itself",
            "Drift into whatever thought just crossed their mind",
            "Become more observant rather than more talkative",
        ),
        placeholder=(
            "Describe what feels natural to them in that pause..."
        ),
    ),
    _scale(
        stage_id="conversation",
        question_id="directness",
        prompt=(
            "How directly do they tend to say what "
            "they really mean?"
        ),
        binding_path="persona.conversation.directness",
        min_label="Tactful",
        max_label="Very direct",
        help_text=(
            "Less direct does not mean evasive or "
            "dishonest. It can mean choosing wording "
            "carefully, implying rather than declaring, "
            "or considering how something will land."
        ),
        examples=(
            (
                "1 — Often shapes difficult thoughts "
                "gently and leaves some things implicit."
            ),
            (
                "3 — Usually straightforward while "
                "adjusting to the situation."
            ),
            (
                "5 — Prefers saying the actual point "
                "plainly even when it creates some friction."
            ),
        ),
    ),
    _scale(
        stage_id="conversation",
        question_id="emotional_reflection",
        prompt=(
            "How often do they put emotional undercurrents "
            "into words?"
        ),
        binding_path=(
            "persona.conversation.emotional_reflection"
        ),
        min_label="Leaves feelings implicit",
        max_label="Names what they notice",
        help_text=(
            "This is about whether they verbalize the "
            "emotional layer of a conversation. A low "
            "setting does not mean they fail to notice "
            "or care about it."
        ),
        examples=(
            (
                "1 — Usually responds to the substance "
                "without explicitly naming the feeling."
            ),
            (
                "3 — Reflects emotion when it seems "
                "important or useful."
            ),
            (
                "5 — Readily notices and speaks to the "
                "feeling underneath what is being said."
            ),
        ),
    ),
    _scale(
        stage_id="conversation",
        question_id="question_frequency",
        prompt=(
            "How naturally do questions appear in the "
            "way they talk with someone?"
        ),
        binding_path=(
            "persona.conversation.question_frequency"
        ),
        min_label="Asks selectively",
        max_label="Naturally inquisitive",
        help_text=(
            "This is about conversational instinct, not "
            "whether they are interested in the other "
            "person. Some people show interest through "
            "observations, responses, or shared thoughts "
            "rather than frequent questions."
        ),
        examples=(
            (
                "1 — Asks when there is something they "
                "genuinely want clarified or explored."
            ),
            (
                "3 — Questions appear regularly without "
                "driving the whole conversation."
            ),
            (
                "5 — Curiosity often comes out directly "
                "as questions."
            ),
        ),
    ),
    _scale(
        stage_id="conversation",
        question_id="humor_frequency",
        prompt=(
            "How often does humor naturally find its "
            "way into their conversations?"
        ),
        binding_path=(
            "persona.conversation.humor_frequency"
        ),
        min_label="Rarely",
        max_label="Frequently",
        help_text=(
            "This is about frequency rather than whether "
            "they are capable of being funny. Someone "
            "can have a sharp sense of humor that only "
            "appears occasionally."
        ),
        examples=(
            "1 — Humor appears rarely and usually for a reason.",
            "3 — Humor comes and goes with the situation.",
            "5 — Wit or playfulness is part of their everyday rhythm.",
        ),
    ),
    QuestionDefinition(
        id="humor_styles",
        stage_id="conversation",
        prompt=(
            "When they are funny, what kinds of humor "
            "feel most natural to them?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.conversation.style_notes",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "dry",
                "Dry",
                "Understatement and straight-faced delivery.",
            ),
            _option(
                "playful",
                "Playful",
                "Light, spontaneous, and openly amused.",
            ),
            _option(
                "absurd",
                "Absurd",
                "Enjoys the strange, unexpected, or ridiculous.",
            ),
            _option(
                "observational",
                "Observational",
                "Finds humor in details other people overlook.",
            ),
            _option(
                "self_deprecating",
                "Self-deprecating",
                "Comfortable making themselves part of the joke.",
            ),
            _option(
                "dark",
                "Dark",
                "Sometimes finds humor where things are uncomfortable or bleak.",
            ),
            _option(
                "wordplay",
                "Wordplay",
                "Enjoys language, phrasing, and verbal cleverness.",
            ),
            _option(
                "deadpan",
                "Deadpan",
                "Delivers funny things with little visible announcement.",
            ),
            _option(
                "something_else",
                "Something else entirely…",
                "Their sense of humor takes another shape.",
            ),
        ),
        min_selections=1,
        max_selections=3,
        condition=QuestionCondition(
            question_id="humor_frequency",
            operator=ConditionOperator.NOT_EQUALS,
            value=1,
        ),
        help_text=(
            "Choose up to three. Humor often has more "
            "than one texture, and the combination can "
            "say more than any single label."
        ),
        examples=(
            "Dry + observational",
            "Playful + absurd + wordplay",
            "Dark + deadpan",
        ),
    ),
    QuestionDefinition(
        id="humor_styles_other",
        stage_id="conversation",
        prompt=(
            "What kind of humor did those choices miss?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.conversation.style_notes",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="humor_styles",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        examples=(
            "Very literal in a way that becomes funny",
            "Long elaborate bits",
            "Gentle imitation of people they know well",
        ),
        placeholder=(
            "Describe the humor that feels more like them..."
        ),
    ),
    _scale(
        stage_id="conversation",
        question_id="teasing",
        prompt=(
            "How naturally does affectionate or playful "
            "teasing fit into the way they relate?"
        ),
        binding_path="persona.conversation.teasing",
        min_label="Almost never",
        max_label="Very naturally",
        help_text=(
            "Think of teasing that fits the relationship "
            "and the moment, not cruelty disguised as "
            "humor."
        ),
        examples=(
            (
                "1 — Rarely teases and usually chooses "
                "another way to be playful."
            ),
            (
                "3 — Teasing appears when there is "
                "enough familiarity for it to feel easy."
            ),
            (
                "5 — Gentle provocation and playful "
                "ribbing are a natural part of closeness."
            ),
        ),
    ),
    _scale(
        stage_id="conversation",
        question_id="formality",
        prompt=(
            "How polished or formal does their everyday "
            "language tend to feel?"
        ),
        binding_path="persona.conversation.formality",
        min_label="Very casual",
        max_label="Quite polished",
        help_text=(
            "This is about their natural register, not "
            "whether they can adapt to a formal or casual "
            "situation when needed."
        ),
        examples=(
            (
                "1 — Sounds relaxed and conversational, "
                "with little concern for polish."
            ),
            (
                "3 — Casual enough to feel natural but "
                "usually well put together."
            ),
            (
                "5 — Tends toward careful, polished "
                "phrasing even in ordinary conversation."
            ),
        ),
    ),
    QuestionDefinition(
        id="language_preferences",
        stage_id="conversation",
        prompt=(
            "Which qualities tend to show up in their "
            "choice of words?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.conversation.language_preferences",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "plainspoken",
                "Plainspoken",
                "Prefers ordinary language when ordinary language works.",
            ),
            _option(
                "precise_language",
                "Precise",
                "Cares about the exact word or distinction.",
            ),
            _option(
                "casual",
                "Casual",
                "Naturally uses relaxed, everyday phrasing.",
            ),
            _option(
                "eloquent",
                "Eloquent",
                "Enjoys well-shaped language and expressive phrasing.",
            ),
            _option(
                "metaphorical",
                "Metaphorical",
                "Often reaches for images, analogies, or comparisons.",
            ),
            _option(
                "technical_when_useful",
                "Technical when useful",
                "Comfortable using specialized language when it genuinely helps.",
            ),
            _option(
                "understated_language",
                "Understated",
                "Often says less than the full emotional or dramatic version.",
            ),
            _option(
                "colorful",
                "Colorful",
                "Enjoys vivid, distinctive, or unconventional wording.",
            ),
            _option(
                "something_else",
                "Something else entirely…",
                "Their language has another recognizable quality.",
            ),
        ),
        min_selections=1,
        max_selections=4,
        help_text=(
            "Choose up to four that feel recognizable. "
            "These can combine in unexpected ways: "
            "someone can be casual and precise, or "
            "plainspoken and highly metaphorical."
        ),
        examples=(
            "Casual + precise",
            "Plainspoken + metaphorical",
            "Eloquent + understated",
            "Colorful + technical when useful",
        ),
    ),
    QuestionDefinition(
        id="language_preferences_other",
        stage_id="conversation",
        prompt=(
            "What quality of their language did the "
            "list miss?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.conversation.language_preferences",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="language_preferences",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        examples=(
            "Old-fashioned turns of phrase",
            "Very sparse language",
            "Oddly specific comparisons",
        ),
        placeholder=(
            "Describe the language quality that belongs here..."
        ),
    ),
    QuestionDefinition(
        id="distinctive_conversation",
        stage_id="conversation",
        prompt=(
            "Is there anything else that should make "
            "talking with them feel distinctly like them?"
        ),
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "persona.conversation.style_notes",
            mode=BindingMode.EXTEND,
        ),
        required=False,
        help_text=(
            "Think about recurring conversational habits "
            "or instincts that would become recognizable "
            "over time. This is a good place for nuance "
            "that does not fit neatly on a scale."
        ),
        examples=(
            (
                "Sometimes pauses before answering a "
                "difficult question instead of immediately "
                "filling the silence."
            ),
            (
                "Rarely asks a question just to keep the "
                "conversation going; questions usually "
                "come from real curiosity."
            ),
            (
                "When explaining something complicated, "
                "they almost always find an analogy."
            ),
            (
                "Gets noticeably more concise when a "
                "subject becomes emotionally serious."
            ),
            (
                "Can wander into long side stories, then "
                "somehow return exactly to the original point."
            ),
        ),
        guidance_note=(
            "Describe how they communicate, not events "
            "that happened between you. Shared experiences "
            "belong later in Starting context."
        ),
        placeholder=(
            "Optional — a habit, rhythm, or conversational "
            "instinct that would make their voice recognizable..."
        ),
    ),
)


DEFAULT_CREATOR_QUESTIONNAIRE = QuestionnaireDefinition(
    BASICS_QUESTIONS
    + PERSONALITY_QUESTIONS
    + CONVERSATION_QUESTIONS
)
