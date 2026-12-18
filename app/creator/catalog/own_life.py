"""Own-life section of the canonical companion-creation questionnaire."""

from app.creator.questions import (
    AnswerBinding,
    BindingMode,
    ConditionOperator,
    QuestionCondition,
    QuestionDefinition,
    QuestionKind,
)
from .builders import _option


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
