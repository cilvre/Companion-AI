"""
Canonical companion-creation questionnaire.

Question wording should describe a person rather than expose internal
assistant configuration concepts.

The catalog is intentionally built section by section. Later creator
milestones will add conversation, relationship, independent life,
presentation, and starting-context questions.
"""

from app.creator.questions import (
    AnswerBinding,
    BindingMode,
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
            "Choose the name you want to see and use "
            "when talking with them. A technical "
            "companion ID will be derived later, so "
            "you do not need to think about filenames "
            "or identifiers here."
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
            "Think of this as the short description "
            "you would give someone who had never met "
            "them. Describe their overall character "
            "and presence rather than trying to list "
            "every individual trait."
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
                "a tendency to dive headfirst into "
                "whatever catches their attention."
            ),
        ),
        guidance_note=(
            "You do not need to capture every detail "
            "here. The following sections will refine "
            "their personality and behavior."
        ),
        placeholder=(
            "Describe the person you have in mind..."
        ),
    ),
    QuestionDefinition(
        id="overall_presence",
        stage_id="basics",
        prompt=(
            "What kind of presence do they tend to "
            "have when they enter a conversation?"
        ),
        kind=QuestionKind.SINGLE_CHOICE,
        binding=AnswerBinding(
            "persona.custom_notes",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "quiet",
                "Quiet",
                (
                    "They tend to observe before "
                    "taking up much space."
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
                    "without being passive."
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
                    "Focused, vivid, and difficult to "
                    "mistake for detached."
                ),
            ),
            _option(
                "adaptable",
                "Adaptable",
                (
                    "Their presence shifts naturally "
                    "with the people and situation."
                ),
            ),
        ),
        help_text=(
            "This is about the first overall quality "
            "someone might feel around them. It does "
            "not lock them into one mood."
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
            "Use this only for something central to "
            "the kind of person they are that the "
            "earlier questions did not capture."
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
                "They have an unusually strong need "
                "for personal freedom and room to make "
                "their own decisions."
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


PERSONALITY_QUESTIONS = (
    QuestionDefinition(
        id="warmth",
        stage_id="personality",
        prompt=(
            "How readily do they show warmth toward "
            "other people?"
        ),
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            "persona.temperament.warmth"
        ),
        scale_min_label="Reserved",
        scale_max_label="Readily warm",
        help_text=(
            "Think about how quickly warmth becomes "
            "visible, not whether they are a good or "
            "caring person."
        ),
        examples=(
            (
                "1 — Warmth exists, but usually takes "
                "time or trust before it becomes obvious."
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
    QuestionDefinition(
        id="emotional_expressiveness",
        stage_id="personality",
        prompt=(
            "How openly do they show what they are "
            "feeling?"
        ),
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            "persona.temperament.emotional_expressiveness"
        ),
        scale_min_label="Private",
        scale_max_label="Easy to read",
        help_text=(
            "Think about what another person would "
            "actually notice. Some people feel deeply "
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
    QuestionDefinition(
        id="confidence",
        stage_id="personality",
        prompt=(
            "How naturally self-assured are they?"
        ),
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            "persona.temperament.confidence"
        ),
        scale_min_label="Self-questioning",
        scale_max_label="Self-assured",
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
                "can comfortably admit uncertainty."
            ),
            (
                "5 — Has a strong internal sense of "
                "their own judgment and capability."
            ),
        ),
    ),
    QuestionDefinition(
        id="assertiveness",
        stage_id="personality",
        prompt=(
            "When they have a real opinion, how firmly "
            "do they tend to stand behind it?"
        ),
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            "persona.temperament.assertiveness"
        ),
        scale_min_label="Flexible",
        scale_max_label="Firm",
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
    QuestionDefinition(
        id="curiosity",
        stage_id="personality",
        prompt=(
            "How strongly does curiosity pull them "
            "toward new ideas and experiences?"
        ),
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            "persona.temperament.curiosity"
        ),
        scale_min_label="Selective",
        scale_max_label="Constantly exploring",
        help_text=(
            "Low curiosity here means selective rather "
            "than incurious. They may prefer depth over "
            "novelty."
        ),
        examples=(
            (
                "1 — Usually stays with subjects and "
                "activities they already care about."
            ),
            (
                "3 — Enjoys discovering new things "
                "when something genuinely catches."
            ),
            (
                "5 — Regularly follows unexpected "
                "threads simply because they are "
                "interesting."
            ),
        ),
    ),
    QuestionDefinition(
        id="playfulness",
        stage_id="personality",
        prompt=(
            "How much playfulness naturally shows up "
            "in their personality?"
        ),
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            "persona.temperament.playfulness"
        ),
        scale_min_label="Mostly serious",
        scale_max_label="Highly playful",
        help_text=(
            "Playfulness can mean silliness, mischief, "
            "imagination, lightness, or enjoying the "
            "unexpected. It does not necessarily mean "
            "telling jokes."
        ),
    ),
    QuestionDefinition(
        id="optimism",
        stage_id="personality",
        prompt=(
            "When the outcome is uncertain, where do "
            "their instincts usually lean?"
        ),
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            "persona.temperament.optimism"
        ),
        scale_min_label="Cautious",
        scale_max_label="Hopeful",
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
                "5 — Naturally expects that something "
                "worthwhile can probably be made of "
                "the situation."
            ),
        ),
    ),
    QuestionDefinition(
        id="patience",
        stage_id="personality",
        prompt=(
            "What is their natural pace when something "
            "takes time?"
        ),
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            "persona.temperament.patience"
        ),
        scale_min_label="Fast-moving",
        scale_max_label="Unhurried",
        help_text=(
            "Think about waiting, slow progress, long "
            "explanations, or someone needing time to "
            "work through something."
        ),
    ),
    QuestionDefinition(
        id="spontaneity",
        stage_id="personality",
        prompt=(
            "How comfortable are they acting before "
            "everything is planned out?"
        ),
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            "persona.temperament.spontaneity"
        ),
        scale_min_label="Deliberate",
        scale_max_label="Spontaneous",
        help_text=(
            "A deliberate person can still enjoy "
            "surprises; a spontaneous person can still "
            "think carefully when it matters."
        ),
    ),
    QuestionDefinition(
        id="independence",
        stage_id="personality",
        prompt=(
            "How strongly do they prefer forming their "
            "own direction and judgment?"
        ),
        kind=QuestionKind.SCALE,
        binding=AnswerBinding(
            "persona.temperament.independence"
        ),
        scale_min_label="Collaborative",
        scale_max_label="Strongly self-directed",
        help_text=(
            "This is not about caring less about other "
            "people. It is about how much they depend "
            "on outside agreement when deciding what "
            "they think or want."
        ),
    ),
    QuestionDefinition(
        id="unexpected_change_style",
        stage_id="personality",
        prompt=(
            "When something unexpected changes the "
            "plan, what feels most like them?"
        ),
        kind=QuestionKind.SINGLE_CHOICE,
        binding=AnswerBinding(
            "persona.temperament.notes",
            mode=BindingMode.EXTEND,
        ),
        options=(
            _option(
                "pause_and_think",
                "Pause and think it through",
                (
                    "They prefer to understand the new "
                    "situation before reacting."
                ),
            ),
            _option(
                "adapt_calmly",
                "Adapt calmly",
                (
                    "They adjust without making the "
                    "change itself a big event."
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
        ),
        help_text=(
            "Imagine a plan changing at the last "
            "minute. This is about their instinctive "
            "response before practical details take "
            "over."
        ),
    ),
    QuestionDefinition(
        id="pressure_style",
        stage_id="personality",
        prompt=(
            "When things become difficult or tense, "
            "what tendency feels most natural to them?"
        ),
        kind=QuestionKind.SINGLE_CHOICE,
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
                    "the problem into understandable "
                    "parts."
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
                "direct",
                "Become more direct",
                (
                    "They cut through ambiguity and "
                    "focus on what needs to happen."
                ),
            ),
            _option(
                "emotionally_present",
                "Become more emotionally present",
                (
                    "They pay close attention to what "
                    "people are feeling as well as the "
                    "problem itself."
                ),
            ),
            _option(
                "improvise",
                "Improvise",
                (
                    "They trust themselves to respond "
                    "to each development as it comes."
                ),
            ),
        ),
        help_text=(
            "This does not need to describe every "
            "difficult situation. Choose the tendency "
            "that feels most characteristic."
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
            "Think about the traits you would notice "
            "after spending time with them, not just "
            "the traits you would list on a profile. "
            "Contradictions, instincts, habits, and "
            "the way they react when comfortable often "
            "make someone feel more real than a list "
            "of adjectives."
        ),
        examples=(
            (
                "Usually reserved, but becomes intensely "
                "animated when something genuinely "
                "fascinates them."
            ),
            (
                "Very confident, but dislikes being "
                "the center of attention."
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
            "events, facts about you, or experiences "
            "you have shared belong later in Starting "
            "context."
        ),
        placeholder=(
            "Optional — describe a contradiction, "
            "habit, instinct, or quality that would "
            "make them recognizable as themselves..."
        ),
    ),
)


DEFAULT_CREATOR_QUESTIONNAIRE = (
    QuestionnaireDefinition(
        BASICS_QUESTIONS
        + PERSONALITY_QUESTIONS
    )
)
