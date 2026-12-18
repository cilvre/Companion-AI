"""Conversation section of the canonical companion-creation questionnaire."""

from app.creator.questions import (
    AnswerBinding,
    BindingMode,
    ConditionOperator,
    QuestionCondition,
    QuestionDefinition,
    QuestionKind,
)
from .builders import _option, _scale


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
