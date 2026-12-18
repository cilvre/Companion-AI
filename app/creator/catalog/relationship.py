"""Relationship section of the canonical companion-creation questionnaire."""

from app.creator.questions import (
    AnswerBinding,
    BindingMode,
    ConditionOperator,
    QuestionCondition,
    QuestionDefinition,
    QuestionKind,
)
from .builders import _option, _scale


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
