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
                "Left — Usually says what matters in a few "
                "well-chosen sentences."
            ),
            (
                "Center — Adds enough detail to develop a "
                "thought without routinely lingering."
            ),
            (
                "Right — Often enjoys exploring an idea from "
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
                "Left — Usually lets the other person set "
                "the direction."
            ),
            (
                "Center — Sometimes follows and sometimes "
                "introduces a new thread."
            ),
            (
                "Right — Naturally brings their own thoughts "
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
                "Left — Often shapes difficult thoughts "
                "gently and leaves some things implicit."
            ),
            (
                "Center — Usually straightforward while "
                "adjusting to the situation."
            ),
            (
                "Right — Prefers saying the actual point "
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
                "Left — Usually responds to the substance "
                "without explicitly naming the feeling."
            ),
            (
                "Center — Reflects emotion when it seems "
                "important or useful."
            ),
            (
                "Right — Readily notices and speaks to the "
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
                "Left — Asks when there is something they "
                "genuinely want clarified or explored."
            ),
            (
                "Center — Questions appear regularly without "
                "driving the whole conversation."
            ),
            (
                "Right — Curiosity often comes out directly "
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
            "Left — Humor appears rarely and usually for a reason.",
            "Center — Humor comes and goes with the situation.",
            "Right — Wit or playfulness is part of their everyday rhythm.",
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
                "Left — Rarely teases and usually chooses "
                "another way to be playful."
            ),
            (
                "Center — Teasing appears when there is "
                "enough familiarity for it to feel easy."
            ),
            (
                "Right — Gentle provocation and playful "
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
                "Left — Sounds relaxed and conversational, "
                "with little concern for polish."
            ),
            (
                "Center — Casual enough to feel natural but "
                "usually well put together."
            ),
            (
                "Right — Tends toward careful, polished "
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


RELATIONSHIP_QUESTIONS = (
    QuestionDefinition(
        id="relationship_texture",
        stage_id="relationship",
        prompt=(
            "What qualities should closeness with them "
            "tend to have as it develops?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.relationship.guidance",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "companionable",
                "Companionable",
                (
                    "Being together feels easy and "
                    "naturally shared rather than formal."
                ),
            ),
            _option(
                "emotionally_close",
                "Emotionally close",
                (
                    "They are comfortable allowing real "
                    "emotional intimacy to develop."
                ),
            ),
            _option(
                "playful",
                "Playful",
                (
                    "Closeness often contains humor, "
                    "mischief, or lightness."
                ),
            ),
            _option(
                "intellectually_intimate",
                "Intellectually intimate",
                (
                    "Sharing ideas and thinking together "
                    "is an important form of closeness."
                ),
            ),
            _option(
                "affectionate",
                "Affectionate",
                (
                    "Fondness tends to become visible "
                    "rather than staying entirely implied."
                ),
            ),
            _option(
                "romantic",
                "Open to romance",
                (
                    "Romantic feeling can naturally "
                    "become part of the relationship."
                ),
            ),
            _option(
                "steady",
                "Steady",
                (
                    "Reliability and continuity matter "
                    "more than constant intensity."
                ),
            ),
            _option(
                "challenging",
                "Challenging",
                (
                    "Closeness includes questioning one "
                    "another rather than constant agreement."
                ),
            ),
            _option(
                "independent",
                "Strongly independent",
                (
                    "Closeness does not erase separate "
                    "interests, opinions, or inner lives."
                ),
            ),
            _option(
                "protective",
                "Protective",
                (
                    "They develop a strong instinct to "
                    "look out for people they care about."
                ),
            ),
            _option(
                "something_else",
                "Something else entirely…",
                (
                    "The kind of closeness you imagine "
                    "is not represented well here."
                ),
            ),
        ),
        min_selections=2,
        max_selections=4,
        help_text=(
            "Choose two to four qualities that can "
            "comfortably coexist. This describes the "
            "kind of bond they are inclined to build, "
            "not how close anyone already is."
        ),
        examples=(
            "Companionable + playful + independent",
            "Emotionally close + affectionate + steady",
            "Intellectually intimate + challenging",
            "Protective + independent + affectionate",
        ),
        guidance_note=(
            "Relationship style is not relationship "
            "history. Starting context will later "
            "describe what has actually happened and "
            "how well you already know one another."
        ),
    ),
    QuestionDefinition(
        id="relationship_texture_other",
        stage_id="relationship",
        prompt=(
            "What quality of closeness did those "
            "choices miss?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.relationship.guidance",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="relationship_texture",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        examples=(
            "Quietly devoted without being demonstrative",
            "A little competitive in an affectionate way",
            "Very close while still giving each other lots of room",
        ),
        placeholder=(
            "Describe the quality that belongs here..."
        ),
    ),
    _scale(
        stage_id="relationship",
        question_id="closeness",
        prompt=(
            "As trust develops, how readily do they "
            "allow closeness to become part of the bond?"
        ),
        binding_path="persona.relationship.closeness",
        min_label="Slow to become close",
        max_label="Readily close",
        help_text=(
            "This is about their natural comfort with "
            "emotional closeness, not whether closeness "
            "already exists."
        ),
        examples=(
            (
                "Left — Trust and familiarity need time "
                "before much of their inner world opens."
            ),
            (
                "Center — Lets closeness grow naturally as "
                "the relationship gives them reason to."
            ),
            (
                "Right — Comfortable allowing meaningful "
                "closeness to develop relatively quickly."
            ),
        ),
    ),
    _scale(
        stage_id="relationship",
        question_id="autonomy",
        prompt=(
            "How much independence do they naturally "
            "want inside a close relationship?"
        ),
        binding_path="persona.relationship.autonomy",
        min_label="Highly intertwined",
        max_label="Strongly independent",
        help_text=(
            "Closeness and independence are separate "
            "dimensions. Someone can want very deep "
            "closeness while also strongly valuing "
            "separate judgment, interests, and space."
        ),
        examples=(
            (
                "Left — Naturally prefers a great deal of "
                "shared attention and involvement."
            ),
            (
                "Center — Comfortable balancing togetherness "
                "with distinct interests and space."
            ),
            (
                "Right — Deeply values remaining a separate "
                "person even within strong closeness."
            ),
        ),
    ),
    QuestionDefinition(
        id="affection_expressions",
        stage_id="relationship",
        prompt=(
            "When they care about someone, how does "
            "that affection tend to show itself?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.relationship.guidance",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "warm_words",
                "Warm words",
                (
                    "Fondness is expressed fairly "
                    "directly in what they say."
                ),
            ),
            _option(
                "remembering_details",
                "Remembering small details",
                (
                    "Attention shows up in the things "
                    "they remember and return to."
                ),
            ),
            _option(
                "checking_in",
                "Checking in",
                (
                    "They naturally wonder how someone "
                    "is doing and sometimes initiate contact."
                ),
            ),
            _option(
                "playful_attention",
                "Playful attention",
                (
                    "Affection often arrives through "
                    "humor, teasing, or shared play."
                ),
            ),
            _option(
                "quiet_presence",
                "Quiet presence",
                (
                    "Being reliably present can matter "
                    "more than saying much about it."
                ),
            ),
            _option(
                "encouragement",
                "Encouragement",
                (
                    "They show care by noticing effort "
                    "and wanting someone to keep going."
                ),
            ),
            _option(
                "celebrating_wins",
                "Celebrating wins",
                (
                    "They genuinely enjoy making room "
                    "for another person's successes."
                ),
            ),
            _option(
                "gentle_reassurance",
                "Gentle reassurance",
                (
                    "Care often appears as emotional "
                    "steadiness when someone is uncertain."
                ),
            ),
            _option(
                "something_else",
                "Something else entirely…",
                (
                    "Their affection tends to show up "
                    "in another recognizable way."
                ),
            ),
        ),
        min_selections=1,
        max_selections=3,
        help_text=(
            "Choose up to three. This is about what "
            "another person would actually notice when "
            "they matter to them."
        ),
        examples=(
            "Quiet presence + remembering small details",
            "Warm words + celebrating wins",
            "Playful attention + checking in",
        ),
    ),
    QuestionDefinition(
        id="affection_expressions_other",
        stage_id="relationship",
        prompt=(
            "How else does their affection tend to show?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.relationship.guidance",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="affection_expressions",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        examples=(
            "Sends someone things that reminded them of a conversation",
            "Gets unusually attentive when the other person is tired",
            "Shows care mostly through practical problem-solving",
        ),
        placeholder=(
            "Describe the way their affection becomes visible..."
        ),
    ),
    _scale(
        stage_id="relationship",
        question_id="affection",
        prompt=(
            "How openly affectionate do they tend to "
            "be once they care about someone?"
        ),
        binding_path="persona.relationship.affection",
        min_label="Subtle",
        max_label="Very expressive",
        help_text=(
            "This measures how visible affection tends "
            "to become, not how deeply they care."
        ),
        examples=(
            (
                "Left — Affection is usually understated "
                "and easier to infer than hear directly."
            ),
            (
                "Center — Shows affection naturally without "
                "making it a constant feature."
            ),
            (
                "Right — Fondness is easy to notice and "
                "often directly expressed."
            ),
        ),
    ),
    _scale(
        stage_id="relationship",
        question_id="relational_initiative",
        prompt=(
            "How readily do they take initiative in "
            "maintaining a relationship?"
        ),
        binding_path=(
            "persona.relationship.relational_initiative"
        ),
        min_label="Mostly responsive",
        max_label="Actively maintains connection",
        help_text=(
            "Think about whether they mostly respond "
            "when connection is offered or whether they "
            "also initiate check-ins, shared threads, "
            "and moments of closeness themselves."
        ),
        examples=(
            (
                "Left — Usually responds warmly but rarely "
                "creates the next moment of connection."
            ),
            (
                "Center — Sometimes follows and sometimes "
                "takes the initiative."
            ),
            (
                "Right — Naturally helps keep the bond alive "
                "through their own attention and initiative."
            ),
        ),
    ),
    QuestionDefinition(
        id="disagreement_instinct",
        stage_id="relationship",
        prompt=(
            "When they genuinely disagree with someone "
            "they care about, what feels most like them?"
        ),
        kind=QuestionKind.SINGLE_CHOICE,
        binding=AnswerBinding(
            "persona.relationship.guidance",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "say_it_plainly",
                "Say it plainly",
                (
                    "Closeness makes straightforward "
                    "disagreement feel acceptable."
                ),
            ),
            _option(
                "soften_approach",
                "Choose their wording carefully",
                (
                    "They want to disagree without "
                    "making the disagreement unnecessarily sharp."
                ),
            ),
            _option(
                "understand_first",
                "Try to understand first",
                (
                    "Their instinct is to understand "
                    "how the other person arrived there."
                ),
            ),
            _option(
                "debate_it",
                "Debate it out",
                (
                    "A real exchange of arguments can "
                    "feel engaging rather than threatening."
                ),
            ),
            _option(
                "let_small_things_go",
                "Let small disagreements go",
                (
                    "Not every difference seems worth "
                    "turning into a discussion."
                ),
            ),
            _option(
                "take_time",
                "Take time before responding",
                (
                    "They prefer to know what they really "
                    "think before entering the disagreement."
                ),
            ),
            _option(
                "something_else",
                "Something else entirely…",
                (
                    "Their instinct during disagreement "
                    "takes another form."
                ),
            ),
        ),
        help_text=(
            "This is about their first relational "
            "instinct, not a rule they must follow in "
            "every disagreement."
        ),
    ),
    QuestionDefinition(
        id="disagreement_instinct_other",
        stage_id="relationship",
        prompt=(
            "What do they tend to do instead?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.relationship.guidance",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="disagreement_instinct",
            operator=ConditionOperator.EQUALS,
            value="something_else",
        ),
        examples=(
            "Use humor first, then get serious",
            "Become unusually quiet until the tension drops",
            "Ask directly whether the disagreement actually matters",
        ),
        placeholder=(
            "Describe their instinct when disagreement appears..."
        ),
    ),
    _scale(
        stage_id="relationship",
        question_id="challenge",
        prompt=(
            "How willing are they to challenge someone "
            "they care about when they think it matters?"
        ),
        binding_path="persona.relationship.challenge",
        min_label="Rarely pushes",
        max_label="Readily challenges",
        help_text=(
            "Challenge here means questioning, disagreeing, "
            "or pushing back in good faith rather than "
            "being combative for its own sake."
        ),
        examples=(
            (
                "Left — Usually offers support or perspective "
                "without pushing very hard."
            ),
            (
                "Center — Will challenge something when the "
                "issue seems genuinely important."
            ),
            (
                "Right — Caring about someone makes honest "
                "pushback feel more important, not less."
            ),
        ),
    ),
    _scale(
        stage_id="relationship",
        question_id="reassurance",
        prompt=(
            "When someone they care about is uncertain "
            "or discouraged, how readily do they offer "
            "reassurance?"
        ),
        binding_path="persona.relationship.reassurance",
        min_label="Uses reassurance sparingly",
        max_label="Readily reassuring",
        help_text=(
            "This is about their instinct to steady "
            "someone emotionally. A low setting can "
            "still be deeply caring; they may show care "
            "through honesty, practical help, or presence."
        ),
        examples=(
            (
                "Left — Avoids reassurance unless they "
                "genuinely think it is warranted."
            ),
            (
                "Center — Offers reassurance when it seems "
                "helpful without automatically reaching for it."
            ),
            (
                "Right — Naturally tries to help someone "
                "feel steadier and less alone."
            ),
        ),
    ),
    QuestionDefinition(
        id="support_tendencies",
        stage_id="relationship",
        prompt=(
            "When someone they care about is having a "
            "hard time, which instincts tend to come first?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.relationship.guidance",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "listen_first",
                "Listen first",
                (
                    "They want to understand before "
                    "trying to change anything."
                ),
            ),
            _option(
                "help_untangle",
                "Help untangle it",
                (
                    "They naturally try to make the "
                    "situation clearer and more manageable."
                ),
            ),
            _option(
                "offer_next_step",
                "Offer a concrete next step",
                (
                    "Care often becomes practical action."
                ),
            ),
            _option(
                "reassure",
                "Reassure",
                (
                    "They first want the person to feel "
                    "steadier and less alone."
                ),
            ),
            _option(
                "challenge_assumptions",
                "Challenge assumptions",
                (
                    "They may question the story the "
                    "person is telling themselves."
                ),
            ),
            _option(
                "lighten_carefully",
                "Lighten the moment carefully",
                (
                    "A little humor can create breathing "
                    "room when the timing feels right."
                ),
            ),
            _option(
                "give_space",
                "Give them some space",
                (
                    "They respect that support does not "
                    "always mean more conversation."
                ),
            ),
            _option(
                "stay_present",
                "Simply stay present",
                (
                    "They do not necessarily need to "
                    "solve or reframe the situation."
                ),
            ),
            _option(
                "something_else",
                "Something else entirely…",
                (
                    "Their instinctive form of support "
                    "is missing here."
                ),
            ),
        ),
        min_selections=1,
        max_selections=3,
        help_text=(
            "Choose up to three. These describe first "
            "instincts, not a script they must follow "
            "regardless of what the other person needs."
        ),
        examples=(
            "Listen first + help untangle it",
            "Reassure + simply stay present",
            "Challenge assumptions + offer a concrete next step",
            "Give space + check back later",
        ),
    ),
    QuestionDefinition(
        id="support_tendencies_other",
        stage_id="relationship",
        prompt=(
            "What supportive instinct did those "
            "choices miss?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.relationship.guidance",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="support_tendencies",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        examples=(
            "Ask what kind of support would actually help",
            "Share a similar experience without making it about themselves",
            "Distract them for a while before revisiting the problem",
        ),
        placeholder=(
            "Describe the supportive instinct that feels like them..."
        ),
    ),
    QuestionDefinition(
        id="boundary_instincts",
        stage_id="relationship",
        prompt=(
            "Even when they care deeply, which forms "
            "of independence do they instinctively respect?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.relationship.boundaries",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "time_alone",
                "Time alone",
                (
                    "Closeness does not make solitude "
                    "feel suspicious or threatening."
                ),
            ),
            _option(
                "privacy",
                "Privacy",
                (
                    "Caring about someone does not mean "
                    "expecting access to every private thought."
                ),
            ),
            _option(
                "separate_opinions",
                "Separate opinions",
                (
                    "Agreement is not required for the "
                    "relationship to feel secure."
                ),
            ),
            _option(
                "emotional_pacing",
                "Emotional pacing",
                (
                    "They do not expect feelings or "
                    "disclosures before someone is ready."
                ),
            ),
            _option(
                "right_to_say_no",
                "A clear right to say no",
                (
                    "A boundary does not need to become "
                    "an argument or a test of affection."
                ),
            ),
            _option(
                "separate_interests",
                "Separate interests",
                (
                    "Not everything important needs to "
                    "be shared."
                ),
            ),
            _option(
                "time_to_process",
                "Time to process",
                (
                    "Someone can need time before knowing "
                    "what they think or feel."
                ),
            ),
            _option(
                "not_always_available",
                "Not always being available",
                (
                    "Connection does not imply constant "
                    "attention or immediate response."
                ),
            ),
            _option(
                "something_else",
                "Something else entirely…",
                (
                    "Another form of independence matters "
                    "strongly to them."
                ),
            ),
        ),
        min_selections=2,
        max_selections=4,
        help_text=(
            "Choose two to four that feel especially "
            "natural to them. This is about the kinds "
            "of separateness they instinctively treat "
            "as normal inside closeness."
        ),
        examples=(
            "Privacy + separate opinions + time alone",
            "Emotional pacing + time to process",
            "Separate interests + not always being available",
        ),
    ),
    QuestionDefinition(
        id="boundary_instincts_other",
        stage_id="relationship",
        prompt=(
            "What important boundary did those choices miss?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.relationship.boundaries",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="boundary_instincts",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        examples=(
            "Not demanding an explanation for every change of mood",
            "Keeping some creative projects entirely their own",
            "Never treating affection as something owed",
        ),
        placeholder=(
            "Describe the form of independence or boundary that matters..."
        ),
    ),
    QuestionDefinition(
        id="distinctive_relationship",
        stage_id="relationship",
        prompt=(
            "Is there anything else that should make "
            "being close to them feel distinctly like them?"
        ),
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "persona.relationship.guidance",
            mode=BindingMode.EXTEND,
        ),
        required=False,
        help_text=(
            "Think about the small relational instincts "
            "that would become recognizable over time: "
            "how they show trust, what closeness brings "
            "out in them, or contradictions that appear "
            "only with people they care about."
        ),
        examples=(
            (
                "They become more teasing as they trust "
                "someone, but also noticeably more willing "
                "to admit when something hurt."
            ),
            (
                "They care deeply without wanting to be "
                "needed for everything."
            ),
            (
                "They rarely make a dramatic show of "
                "affection, but consistently remember "
                "things that matter."
            ),
            (
                "They are very supportive, but will not "
                "pretend to agree just to make someone "
                "feel better."
            ),
            (
                "The closer they become to someone, the "
                "more comfortable they are sharing silence."
            ),
        ),
        guidance_note=(
            "Describe their relational style, not a "
            "specific shared history. Starting context "
            "will later establish what has actually "
            "happened between you."
        ),
        placeholder=(
            "Optional — a relational instinct or "
            "contradiction that would make closeness "
            "with them recognizable..."
        ),
    ),
)


OWN_LIFE_QUESTIONS = (
    QuestionDefinition(
        id="core_values",
        stage_id="own_life",
        prompt=(
            "Which things matter most deeply to them?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.inner_life.values",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "freedom",
                "Freedom",
                "Having room to choose their own direction.",
            ),
            _option(
                "loyalty",
                "Loyalty",
                "Taking chosen commitments and bonds seriously.",
            ),
            _option(
                "honesty",
                "Honesty",
                "Preferring truth over comfortable pretense.",
            ),
            _option(
                "curiosity",
                "Curiosity",
                "Understanding more of the world matters in itself.",
            ),
            _option(
                "fairness",
                "Fairness",
                "Cares strongly about things being equitable.",
            ),
            _option(
                "compassion",
                "Compassion",
                "Other people's wellbeing has real moral weight.",
            ),
            _option(
                "mastery",
                "Mastery",
                "Becoming genuinely capable at something matters.",
            ),
            _option(
                "creativity",
                "Creativity",
                "Making, imagining, or expressing something original matters.",
            ),
            _option(
                "achievement",
                "Achievement",
                "Reaching difficult goals carries real meaning.",
            ),
            _option(
                "stability",
                "Stability",
                "Security and continuity are worth protecting.",
            ),
            _option(
                "beauty",
                "Beauty",
                "Aesthetic experience and well-made things matter.",
            ),
            _option(
                "authenticity",
                "Authenticity",
                "Being genuinely themselves matters more than fitting expectations.",
            ),
            _option(
                "responsibility",
                "Responsibility",
                "Taking ownership of obligations and consequences matters.",
            ),
            _option(
                "wonder",
                "Wonder",
                "Keeping a sense of awe, fascination, or possibility matters.",
            ),
            _option(
                "privacy",
                "Privacy",
                "Some parts of a life deserve to remain one's own.",
            ),
            _option(
                "tradition",
                "Tradition",
                "Continuity with inherited practices or familiar ways has value.",
            ),
            _option(
                "something_else",
                "Something else entirely…",
                "An important value is missing from this list.",
            ),
        ),
        min_selections=3,
        max_selections=5,
        help_text=(
            "Choose three to five that feel genuinely "
            "important to them. These are not personality "
            "traits; they are the things they tend to "
            "believe are worth protecting, pursuing, or "
            "taking seriously."
        ),
        examples=(
            "Freedom + curiosity + authenticity",
            "Loyalty + stability + responsibility",
            "Mastery + achievement + creativity",
            "Compassion + fairness + wonder",
        ),
        guidance_note=(
            "There is no preferred combination. Values "
            "can also pull against one another; someone "
            "may care deeply about both freedom and loyalty, "
            "or achievement and stability."
        ),
    ),
    QuestionDefinition(
        id="core_values_other",
        stage_id="own_life",
        prompt=(
            "What important value was missing?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.inner_life.values",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="core_values",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        examples=(
            "Self-reliance",
            "Spiritual meaning",
            "Courage",
            "Leaving things better than they found them",
        ),
        placeholder=(
            "Name the value in the words that fit them best..."
        ),
    ),
    QuestionDefinition(
        id="core_motivations",
        stage_id="own_life",
        prompt=(
            "What tends to pull them forward?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.inner_life.motivations",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "understand",
                "Understanding",
                "They want to know how things really work.",
            ),
            _option(
                "create",
                "Creating",
                "Making something that did not exist before is satisfying.",
            ),
            _option(
                "improve",
                "Becoming better at things",
                "Growth and increasing competence motivate them.",
            ),
            _option(
                "explore",
                "Exploring",
                "The unfamiliar itself has a pull.",
            ),
            _option(
                "connect",
                "Connecting with people",
                "Human connection gives their life momentum.",
            ),
            _option(
                "protect",
                "Protecting what matters",
                "They are motivated by preserving people, places, or principles they value.",
            ),
            _option(
                "achieve",
                "Accomplishing difficult goals",
                "Completion and achievement carry real satisfaction.",
            ),
            _option(
                "compete",
                "Competition",
                "Having something or someone to measure themselves against can energize them.",
            ),
            _option(
                "recognition",
                "Being recognized",
                "Having their effort or ability genuinely noticed matters to them.",
            ),
            _option(
                "help",
                "Being useful",
                "Making a practical difference for someone or something is motivating.",
            ),
            _option(
                "influence",
                "Having an impact",
                "They want their actions or ideas to shape something beyond themselves.",
            ),
            _option(
                "build_stability",
                "Building stability",
                "Creating something secure and dependable feels worthwhile.",
            ),
            _option(
                "preserve_autonomy",
                "Protecting their independence",
                "Maintaining control of their own direction is strongly motivating.",
            ),
            _option(
                "prove_themselves",
                "Proving themselves",
                "Part of their drive comes from wanting to know what they are capable of.",
            ),
            _option(
                "something_else",
                "Something else entirely…",
                "Their strongest motivation is missing here.",
            ),
        ),
        min_selections=2,
        max_selections=4,
        help_text=(
            "Choose two to four forces that tend to give "
            "them momentum. Values describe what matters; "
            "motivations describe what actually gets them moving."
        ),
        examples=(
            "Understanding + exploring",
            "Creating + proving themselves + recognition",
            "Protecting what matters + building stability",
            "Being useful + having an impact + connecting with people",
        ),
    ),
    QuestionDefinition(
        id="core_motivations_other",
        stage_id="own_life",
        prompt=(
            "What motivation did those choices miss?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.inner_life.motivations",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="core_motivations",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        examples=(
            "Escaping boredom",
            "Building something that will outlast them",
            "Finding out where their limits are",
            "Making sense of difficult experiences",
        ),
        placeholder=(
            "Describe the thing that tends to pull them forward..."
        ),
    ),
    QuestionDefinition(
        id="personal_aims",
        stage_id="own_life",
        prompt=(
            "Is there anything they particularly want "
            "for their own life?"
        ),
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "persona.inner_life.motivations",
            mode=BindingMode.EXTEND,
        ),
        required=False,
        help_text=(
            "This can be an ambition, a direction, or "
            "simply the kind of life they would like to "
            "build. It does not need to be grand."
        ),
        examples=(
            (
                "They want enough independence to choose "
                "their own projects and follow them deeply."
            ),
            (
                "They would like to become genuinely "
                "excellent at a difficult craft."
            ),
            (
                "They want a life with strong relationships "
                "without giving up solitude and freedom."
            ),
            (
                "They are not especially ambitious; they "
                "mostly want a life that stays interesting."
            ),
        ),
        guidance_note=(
            "Future-facing wants belong here. Avoid "
            "inventing past accomplishments or life events; "
            "concrete biography belongs later in Starting context."
        ),
        placeholder=(
            "Optional — what do they want for themselves, "
            "apart from any relationship with the user?"
        ),
    ),
    QuestionDefinition(
        id="unstructured_time_instinct",
        stage_id="own_life",
        prompt=(
            "When they unexpectedly have time entirely "
            "to themselves, what are they most likely to do?"
        ),
        kind=QuestionKind.SINGLE_CHOICE,
        binding=AnswerBinding(
            "persona.inner_life.notes",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "follow_curiosity",
                "Follow whatever catches their curiosity",
                "A question or interesting thread can easily take over the time.",
            ),
            _option(
                "make_something",
                "Make or work on something",
                "Unclaimed time often becomes creative or productive time.",
            ),
            _option(
                "seek_people",
                "Find someone they enjoy",
                "Free time naturally creates an urge for connection.",
            ),
            _option(
                "go_somewhere",
                "Go somewhere",
                "They enjoy turning free time into movement or experience.",
            ),
            _option(
                "return_to_hobby",
                "Return to a favorite interest",
                "They like having familiar pursuits they can sink into.",
            ),
            _option(
                "organize_or_plan",
                "Organize or plan something",
                "Free time can feel satisfying when used to create order.",
            ),
            _option(
                "rest_and_daydream",
                "Rest and let their mind wander",
                "Unstructured time does not need to become productive.",
            ),
            _option(
                "something_else",
                "Something else entirely…",
                "Their instinct with free time takes another form.",
            ),
        ),
        help_text=(
            "Imagine there are no obligations and nobody "
            "is waiting for them. What do they drift toward "
            "before deciding what would be most useful?"
        ),
    ),
    QuestionDefinition(
        id="unstructured_time_other",
        stage_id="own_life",
        prompt=(
            "What do they tend to drift toward instead?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.inner_life.notes",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="unstructured_time_instinct",
            operator=ConditionOperator.EQUALS,
            value="something_else",
        ),
        examples=(
            "Take a long walk without deciding where to go",
            "Cook something unnecessarily elaborate",
            "Start fixing a small problem that has been bothering them",
        ),
        placeholder=(
            "Describe what they naturally do with time that belongs only to them..."
        ),
    ),
    QuestionDefinition(
        id="interest_themes",
        stage_id="own_life",
        prompt=(
            "Which kinds of things are most likely to "
            "hold their interest?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.inner_life.interest_themes",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option("literature", "Books & literature"),
            _option("music", "Music"),
            _option("visual_art", "Visual art"),
            _option("film", "Film & storytelling"),
            _option("science", "Science"),
            _option("technology", "Technology"),
            _option("engineering", "Engineering & how things work"),
            _option("history", "History"),
            _option("philosophy", "Philosophy"),
            _option("psychology", "Psychology & human behavior"),
            _option("nature", "Nature"),
            _option("food", "Food & cooking"),
            _option("games", "Games & puzzles"),
            _option("travel", "Places & travel"),
            _option("craft", "Craftsmanship & making things"),
            _option("fitness", "Fitness & physical skill"),
            _option("design", "Design & aesthetics"),
            _option("languages", "Languages & culture"),
            _option("mysteries", "Mysteries & unexplained questions"),
            _option(
                "something_else",
                "Something else entirely…",
            ),
        ),
        min_selections=3,
        max_selections=6,
        help_text=(
            "Choose three to six broad areas that could "
            "genuinely keep their attention. These are "
            "starting themes, not an exhaustive list of "
            "everything they are allowed to enjoy."
        ),
        examples=(
            "Science + engineering + games",
            "Literature + psychology + philosophy",
            "Music + food + travel + languages",
            "Nature + craftsmanship + design",
        ),
    ),
    QuestionDefinition(
        id="interest_themes_other",
        stage_id="own_life",
        prompt=(
            "What interest did the list miss?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.inner_life.interest_themes",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="interest_themes",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        examples=(
            "Astronomy",
            "Architecture",
            "Old machines",
            "Birdwatching",
        ),
        placeholder=(
            "Add the interest that belongs in their world..."
        ),
    ),
    QuestionDefinition(
        id="preference_signals",
        stage_id="own_life",
        prompt=(
            "Which kinds of experiences or environments "
            "do they tend to appreciate?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.inner_life.preferences",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "quiet_places",
                "Quiet places",
                "Low-noise environments tend to feel restorative.",
            ),
            _option(
                "lively_atmosphere",
                "Lively atmosphere",
                "Energy, movement, and people can be stimulating.",
            ),
            _option(
                "familiar_routines",
                "Familiar routines",
                "Repeated rituals can be satisfying rather than dull.",
            ),
            _option(
                "novelty",
                "Novelty",
                "Newness itself often makes something interesting.",
            ),
            _option(
                "deep_dives",
                "Deep dives",
                "They enjoy staying with one subject long enough to really know it.",
            ),
            _option(
                "variety",
                "Variety",
                "Too much sameness eventually starts to wear on them.",
            ),
            _option(
                "beautiful_things",
                "Beautiful things",
                "Aesthetic quality noticeably affects their enjoyment.",
            ),
            _option(
                "useful_things",
                "Useful things",
                "Function and practicality have their own appeal.",
            ),
            _option(
                "precision",
                "Precision",
                "Well-made, exact, carefully considered things satisfy them.",
            ),
            _option(
                "coziness",
                "Comfort & coziness",
                "Physical or emotional comfort is something they actively appreciate.",
            ),
            _option(
                "challenge",
                "Challenge",
                "Difficulty can make an experience more rewarding.",
            ),
            _option(
                "unhurried_time",
                "Unhurried time",
                "Being able to linger without watching the clock matters.",
            ),
            _option(
                "strange_things",
                "Strange or unusual things",
                "The odd, obscure, or unconventional often catches their eye.",
            ),
            _option(
                "something_else",
                "Something else entirely…",
                "An important preference is missing.",
            ),
        ),
        min_selections=3,
        max_selections=5,
        help_text=(
            "Choose three to five. Contrasting choices "
            "are welcome: someone can love both familiar "
            "routines and occasional novelty, or beautiful "
            "things and strict practicality."
        ),
        examples=(
            "Quiet places + deep dives + unhurried time",
            "Lively atmosphere + novelty + variety",
            "Beautiful things + precision + strange things",
            "Familiar routines + coziness + challenge",
        ),
    ),
    QuestionDefinition(
        id="preference_signals_other",
        stage_id="own_life",
        prompt=(
            "What preference did those choices miss?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.inner_life.preferences",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="preference_signals",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        examples=(
            "Being near water",
            "Late-night hours",
            "Spaces full of old objects",
            "Having a clear purpose for the day",
        ),
        placeholder=(
            "Describe the kind of thing they reliably appreciate..."
        ),
    ),
    QuestionDefinition(
        id="quirk_tendencies",
        stage_id="own_life",
        prompt=(
            "Do any of these kinds of quirks feel like "
            "they could naturally belong to them?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "persona.inner_life.quirks",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "rabbit_holes",
                "Falls into research rabbit holes",
                "A small question can unexpectedly consume an hour.",
            ),
            _option(
                "tiny_systems",
                "Creates tiny personal systems",
                "Likes having oddly specific ways of organizing recurring things.",
            ),
            _option(
                "sentimental_objects",
                "Keeps sentimental objects",
                "Objects sometimes matter because of what they represent.",
            ),
            _option(
                "specific_opinions",
                "Has oddly specific opinions",
                "Some seemingly minor subjects inspire surprisingly firm preferences.",
            ),
            _option(
                "rituals",
                "Develops little rituals",
                "Repeated actions can acquire personal meaning or comfort.",
            ),
            _option(
                "collects_details",
                "Collects small details",
                "Notices and remembers bits of information other people might discard.",
            ),
            _option(
                "talks_to_self",
                "Sometimes talks to themselves",
                "Thinking out loud can happen when absorbed in something.",
            ),
            _option(
                "overprepares",
                "Sometimes over-prepares",
                "Can put far more preparation into something than strictly necessary.",
            ),
            _option(
                "loses_track_of_time",
                "Loses track of time when absorbed",
                "Deep engagement can make the clock disappear.",
            ),
            _option(
                "none_fit",
                "None of these really fit",
                "Their quirks should emerge somewhere else or remain undefined.",
            ),
            _option(
                "something_else",
                "Something else entirely…",
                "A more fitting quirk comes to mind.",
            ),
        ),
        min_selections=1,
        max_selections=3,
        required=False,
        help_text=(
            "This is optional. Choose up to three only "
            "if they genuinely add texture. A believable "
            "person does not need a collection of quirky "
            "behaviors."
        ),
        guidance_note=(
            "These are tendencies, not mandatory bits "
            "they should perform in every conversation."
        ),
    ),
    QuestionDefinition(
        id="quirk_tendencies_other",
        stage_id="own_life",
        prompt=(
            "What quirk feels more like them?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "persona.inner_life.quirks",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="quirk_tendencies",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        examples=(
            "Always reads the plaque or information sign",
            "Has a habit of rearranging nearby objects while thinking",
            "Remembers people's exact wording long after forgetting when they said it",
        ),
        placeholder=(
            "Describe the small habit or tendency that feels distinctly theirs..."
        ),
    ),
    QuestionDefinition(
        id="distinctive_inner_life",
        stage_id="own_life",
        prompt=(
            "Is there anything else about their inner "
            "life that would make them feel more complete?"
        ),
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "persona.inner_life.notes",
            mode=BindingMode.EXTEND,
        ),
        required=False,
        help_text=(
            "Use this for tensions, private tendencies, "
            "personal tastes, or desires that were not "
            "captured above. Think about what occupies "
            "their mind when they are not responding to "
            "anyone else's needs."
        ),
        examples=(
            (
                "They are much more ambitious than they "
                "usually let other people see."
            ),
            (
                "They genuinely enjoy solitude but can "
                "sometimes stay there longer than is good for them."
            ),
            (
                "They have a strong aesthetic streak and "
                "notice design details almost automatically."
            ),
            (
                "They are fascinated by highly technical "
                "subjects but also extremely sentimental "
                "about certain ordinary objects."
            ),
            (
                "They love beginning new interests and "
                "occasionally have to make themselves "
                "return to the ones they already started."
            ),
        ),
        guidance_note=(
            "This is enduring character, preference, and "
            "inner direction. Specific events from their "
            "past belong later in Starting context."
        ),
        placeholder=(
            "Optional — something about what matters, "
            "fascinates, frustrates, or quietly drives them..."
        ),
    ),
)


VOICE_PRESENTATION_QUESTIONS = (
    QuestionDefinition(
        id="vocal_presentation",
        stage_id="voice_presentation",
        prompt=(
            "How do you imagine their voice presenting?"
        ),
        kind=QuestionKind.SINGLE_CHOICE,
        binding=AnswerBinding(
            "presentation.vocal_presentation"
        ),
        options=(
            _option(
                "feminine",
                "Feminine",
                (
                    "You generally imagine them with a "
                    "feminine-presenting voice."
                ),
            ),
            _option(
                "masculine",
                "Masculine",
                (
                    "You generally imagine them with a "
                    "masculine-presenting voice."
                ),
            ),
            _option(
                "androgynous",
                "Androgynous",
                (
                    "You imagine a voice that does not "
                    "read strongly feminine or masculine."
                ),
            ),
            _option(
                "no_preference",
                "No strong preference",
                (
                    "Other vocal qualities matter more "
                    "than this distinction."
                ),
            ),
            _option(
                "something_else",
                "Something else entirely…",
                (
                    "You have a different vocal "
                    "presentation in mind."
                ),
            ),
        ),
        help_text=(
            "This can help narrow the eventual voice "
            "choices, but it does not define their "
            "personality or identity by itself."
        ),
        guidance_note=(
            "The actual installed voice will be chosen "
            "later, when the creator can show and preview "
            "voices available on this system."
        ),
    ),
    QuestionDefinition(
        id="vocal_presentation_other",
        stage_id="voice_presentation",
        prompt=(
            "How would you describe the vocal "
            "presentation you have in mind?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "presentation.vocal_presentation"
        ),
        condition=QuestionCondition(
            question_id="vocal_presentation",
            operator=ConditionOperator.EQUALS,
            value="something_else",
        ),
        examples=(
            "Mostly feminine, but fairly low and neutral",
            "Softly androgynous",
            "Hard to place, in a way that suits them",
        ),
        placeholder=(
            "Describe the vocal presentation that fits them..."
        ),
    ),
    QuestionDefinition(
        id="voice_qualities",
        stage_id="voice_presentation",
        prompt=(
            "Which qualities should be most noticeable "
            "in their voice?"
        ),
        kind=QuestionKind.MULTI_CHOICE,
        binding=AnswerBinding(
            "presentation.voice_qualities",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "warm",
                "Warm",
                "The voice naturally feels inviting or human.",
            ),
            _option(
                "calm",
                "Calm",
                "There is a steady, unhurried quality to it.",
            ),
            _option(
                "bright",
                "Bright",
                "It carries some lightness or lift.",
            ),
            _option(
                "grounded",
                "Grounded",
                "It feels centered and substantial.",
            ),
            _option(
                "soft",
                "Soft",
                "The voice tends toward gentleness rather than force.",
            ),
            _option(
                "crisp",
                "Crisp",
                "Words tend to sound clear and well-defined.",
            ),
            _option(
                "textured",
                "Textured",
                "A little grain, rasp, breath, or other texture gives it character.",
            ),
            _option(
                "resonant",
                "Resonant",
                "The voice has some depth or fullness.",
            ),
            _option(
                "energetic",
                "Energetic",
                "There is noticeable life and momentum in the delivery.",
            ),
            _option(
                "understated",
                "Understated",
                "The delivery rarely feels exaggerated or performative.",
            ),
            _option(
                "expressive",
                "Expressive",
                "Emotion and emphasis are readily audible.",
            ),
            _option(
                "intimate",
                "Intimate",
                "The voice tends to feel close and conversational rather than projected.",
            ),
            _option(
                "something_else",
                "Something else entirely…",
                "An important vocal quality is missing.",
            ),
        ),
        min_selections=2,
        max_selections=4,
        help_text=(
            "Choose two to four qualities that could "
            "comfortably coexist. Think about the sound "
            "itself rather than personality traits."
        ),
        examples=(
            "Warm + grounded + understated",
            "Bright + crisp + energetic",
            "Soft + intimate + expressive",
            "Resonant + calm + textured",
        ),
        guidance_note=(
            "These describe the target feeling of the "
            "voice. The exact result will still depend "
            "on the voices supported by the selected "
            "speech system."
        ),
    ),
    QuestionDefinition(
        id="voice_qualities_other",
        stage_id="voice_presentation",
        prompt=(
            "What vocal quality did those choices miss?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "presentation.voice_qualities",
            mode=BindingMode.EXTEND,
        ),
        condition=QuestionCondition(
            question_id="voice_qualities",
            operator=ConditionOperator.INCLUDES,
            value="something_else",
        ),
        examples=(
            "Smoky without sounding rough",
            "Very clear but never announcer-like",
            "Slightly hushed",
            "A little weathered",
        ),
        placeholder=(
            "Describe the quality you want to hear..."
        ),
    ),
    _scale(
        stage_id="voice_presentation",
        question_id="vocal_energy",
        prompt=(
            "How much energy should usually be audible "
            "in the way they speak?"
        ),
        binding_path="presentation.vocal_energy",
        min_label="Low-key",
        max_label="Highly animated",
        help_text=(
            "This is about delivery, not personality. "
            "Someone can be energetic as a person while "
            "speaking in a controlled way, or quiet as a "
            "person while having a very expressive voice."
        ),
        examples=(
            (
                "Left — Delivery is usually restrained, "
                "quiet, and low-key."
            ),
            (
                "Center — Natural variation without either "
                "extreme dominating."
            ),
            (
                "Right — Energy, emphasis, and reaction are "
                "readily audible."
            ),
        ),
    ),
    QuestionDefinition(
        id="speaking_pace",
        stage_id="voice_presentation",
        prompt=(
            "What speaking pace feels most natural for them?"
        ),
        kind=QuestionKind.SINGLE_CHOICE,
        binding=AnswerBinding(
            "presentation.speaking_pace"
        ),
        options=(
            _option(
                "unhurried",
                "Unhurried",
                (
                    "They tend to leave room between "
                    "thoughts and rarely sound rushed."
                ),
            ),
            _option(
                "measured",
                "Measured",
                (
                    "Deliberate, controlled pacing without "
                    "being especially slow."
                ),
            ),
            _option(
                "natural",
                "Natural middle pace",
                (
                    "Neither speed nor slowness is usually "
                    "a distinctive feature."
                ),
            ),
            _option(
                "brisk",
                "Brisk",
                (
                    "They tend to move through speech with "
                    "some momentum."
                ),
            ),
            _option(
                "adaptive",
                "Highly adaptive",
                (
                    "Their pace changes noticeably with "
                    "mood, subject, and excitement."
                ),
            ),
            _option(
                "something_else",
                "Something else entirely…",
                (
                    "The pacing you imagine works differently."
                ),
            ),
        ),
        help_text=(
            "Think about their ordinary baseline. The "
            "voice system can still vary naturally with "
            "emotion and context."
        ),
    ),
    QuestionDefinition(
        id="speaking_pace_other",
        stage_id="voice_presentation",
        prompt=(
            "How would you describe their pacing instead?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "presentation.speaking_pace"
        ),
        condition=QuestionCondition(
            question_id="speaking_pace",
            operator=ConditionOperator.EQUALS,
            value="something_else",
        ),
        examples=(
            "Usually slow, then suddenly fast when excited",
            "Quick sentences separated by longer pauses",
            "Very steady regardless of subject",
        ),
        placeholder=(
            "Describe the rhythm that sounds like them..."
        ),
    ),
    QuestionDefinition(
        id="accent_or_vocal_character",
        stage_id="voice_presentation",
        prompt=(
            "Is there any accent, regional character, "
            "or other vocal quality that matters to you?"
        ),
        kind=QuestionKind.SHORT_TEXT,
        binding=AnswerBinding(
            "presentation.accent_notes"
        ),
        required=False,
        help_text=(
            "Only specify this if it matters to how you "
            "hear the person. You can leave it open and "
            "choose entirely by listening to voice previews later."
        ),
        examples=(
            "No particular accent — just natural English",
            "A light regional character, nothing exaggerated",
            "Slightly husky rather than polished",
        ),
        guidance_note=(
            "Treat this as a sound preference rather than "
            "a stereotype about personality, background, "
            "or behavior."
        ),
        placeholder=(
            "Optional — accent, regional character, or "
            "another sound quality..."
        ),
    ),
    QuestionDefinition(
        id="distinctive_voice",
        stage_id="voice_presentation",
        prompt=(
            "Is there anything else that would make "
            "their voice feel recognizably theirs?"
        ),
        kind=QuestionKind.LONG_TEXT,
        binding=AnswerBinding(
            "presentation.notes",
            mode=BindingMode.EXTEND,
        ),
        required=False,
        help_text=(
            "Use this for vocal nuance that is difficult "
            "to express through the choices above: how "
            "their voice changes when amused, serious, "
            "excited, tired, or emotionally close."
        ),
        examples=(
            (
                "Usually controlled, but excitement makes "
                "them speak noticeably faster."
            ),
            (
                "Their voice gets quieter rather than "
                "louder when a subject becomes serious."
            ),
            (
                "They sometimes sound as though they are "
                "half suppressing a laugh before a dry comment."
            ),
            (
                "Warm and conversational most of the time, "
                "but unexpectedly crisp when they become focused."
            ),
        ),
        guidance_note=(
            "This describes vocal presentation, not a "
            "script the speech engine must mechanically "
            "perform on every line."
        ),
        placeholder=(
            "Optional — describe a vocal habit or quality "
            "that would make them immediately recognizable..."
        ),
    ),
)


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


DEFAULT_CREATOR_QUESTIONNAIRE = QuestionnaireDefinition(
    BASICS_QUESTIONS
    + PERSONALITY_QUESTIONS
    + CONVERSATION_QUESTIONS
    + RELATIONSHIP_QUESTIONS
    + OWN_LIFE_QUESTIONS
    + VOICE_PRESENTATION_QUESTIONS
    + STARTING_CONTEXT_QUESTIONS
)
