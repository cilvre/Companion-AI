"""Voice and presentation section of the canonical companion-creation questionnaire."""

from app.creator.questions import (
    AnswerBinding,
    BindingMode,
    ConditionOperator,
    QuestionCondition,
    QuestionDefinition,
    QuestionKind,
)
from .builders import _option, _scale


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
