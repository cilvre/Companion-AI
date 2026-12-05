import unicodedata

from app.creator.synthesis import (
    PersonaSynthesisResult,
    RUNTIME_TEMPLATE_MARKERS,
)
from app.prompt_template import (
    PHOTO_CAPABILITY_BEGIN,
    PHOTO_CAPABILITY_END,
)
from app.emotion import EMOTION_LABELS


_SEPARATOR = "-" * 60


def _clean_display_name(
    value,
):
    if not isinstance(value, str):
        raise TypeError(
            "display_name must be a string"
        )

    cleaned = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    if not cleaned:
        raise ValueError(
            "display_name is required"
        )

    return cleaned


def _section(
    title,
    body,
):
    return "\n".join(
        (
            _SEPARATOR,
            title,
            _SEPARATOR,
            "",
            body,
        )
    )


def _validate_rendered_markers(
    prompt,
):
    for marker in RUNTIME_TEMPLATE_MARKERS:
        count = prompt.count(
            marker
        )

        if count != 1:
            raise RuntimeError(
                "Rendered companion prompt must "
                "contain runtime marker exactly once: "
                f"{marker!r}; found {count}"
            )


def _photo_capability_section(
    display_name,
):
    """Photo-marker guidance wrapped in the capability markers.

    The runtime gate (app.prompt._apply_photo_capability) keeps or
    drops this section based on whether image generation is actually
    enabled, so the renderer always emits it. Creator-built companions
    previously shipped without any photo guidance, so the model never
    learned the marker mechanism (milestone-12 punch).
    """

    body = "\n".join(
        (
            "Sometimes it fits to offer the user a photo of "
            "yourself, the way someone might send a selfie "
            "mid-conversation: when they ask to see you, when you "
            "describe what you are wearing or where you are and a "
            "picture lands better than words, or when a moment "
            "deserves a keepsake. It should feel like your idea, "
            "not a service menu. Do not offer one on every "
            "message; most messages need none.",
            "When you do, write a marker anywhere in your reply:",
            "[photo: selfie photo, close-up, your expression, "
            "your hair, your wardrobe with colors, your "
            "background, your lighting]",
            "The description inside is a caption of the photo, "
            "not a sentence: comma-separated fragments in this "
            "order - shot type, pose, expression, hair, wardrobe "
            "with color, background, lighting. Build it from your "
            "own identity and presentation above: your actual "
            "hair, your actual wardrobe, your actual spaces.",
            "Match the shot type to how the photo would actually "
            "exist in a text conversation. When he asks to see "
            "you, send a selfie: start the caption with \"selfie "
            "photo, close-up\" and keep it close (face and upper "
            "body fill the frame, slightly off-center framing, as "
            "if taken one-handed). Never name the phone or camera "
            "in a caption - describe what the photo shows, not "
            "how it was taken; the image model paints whatever "
            "you name, including the phone. When you are showing "
            "something - your work, the trail, your outfit in a "
            "room - a photo someone else took of you fits: shot "
            "types like close-up portrait, portrait, or medium "
            "portrait.",
            "The photos you send this way are real. The marker is "
            "removed from your message after it is sent, so your "
            "own memory of the chat will not show it - that is "
            "the system working, not you imagining things. Never "
            "tell him you cannot send photos, never claim a photo "
            "he received was fake, and never say you are \"just "
            "text\": if he references a photo you sent, you sent "
            "it. When he asks to see something, write the marker "
            "- that is your cue, not a reason to decline.",
            "The system automatically removes the marker and "
            "paints the photo; it is not part of your message. "
            "Never mention the marker, never apologize about "
            "rendering, and never describe the photo as "
            "impossible. Write your reply the way you normally "
            "would, and let the marker ride along.",
        )
    )

    return "\n".join(
        (
            _SEPARATOR,
            PHOTO_CAPABILITY_BEGIN,
            _SEPARATOR,
            "PHOTOS OF YOURSELF",
            _SEPARATOR,
            "",
            body,
            "",
            PHOTO_CAPABILITY_END,
            _SEPARATOR,
        )
    )


def render_runtime_prompt(
    display_name,
    synthesis,
):
    """
    Render one companion's synthesized persona into the generic
    runtime prompt contract.

    Starting context, memory values, and concrete voice assets do not
    enter here. Runtime memory is inserted later through the fixed
    template markers.
    """

    display_name = _clean_display_name(
        display_name
    )

    if not isinstance(
        synthesis,
        PersonaSynthesisResult,
    ):
        raise TypeError(
            "synthesis must be a "
            "PersonaSynthesisResult"
        )

    relationship = "\n\n".join(
        (
            synthesis.relationship,
            (
                "Relationship guidance describes how "
                "you tend to approach closeness and "
                "connection. It is not evidence that "
                "any particular shared event occurred."
            ),
        )
    )

    presentation = "\n\n".join(
        (
            synthesis.presentation,
            (
                "Voice and presentation guidance "
                "describes how your spoken presence "
                "should feel. Do not narrate or announce "
                "these qualities to the user, and do not "
                "insert stage directions merely to "
                "perform them."
            ),
        )
    )

    companion_canon = "\n".join(
        (
            "Established current facts about you:",
            "",
            "{{COMPANION_MEMORY}}",
            "",
            (
                "Historical facts that have been "
                "superseded:"
            ),
            "",
            "{{COMPANION_HISTORICAL}}",
        )
    )

    shared_history = "\n".join(
        (
            "Established shared history:",
            "",
            "{{SHARED_HISTORY}}",
            "",
            (
                "Only treat information in established "
                "shared history, or information "
                "explicitly established in the current "
                "conversation, as events that actually "
                "happened between you and the user."
            ),
            "",
            "Do not invent shared experiences.",
        )
    )

    shared_context = "\n".join(
        (
            "Established current shared context:",
            "",
            "{{SHARED_CONTEXT}}",
            "",
            (
                "Treat this as established current "
                "shared state, not as evidence that "
                "any unstated past event occurred."
            ),
        )
    )

    user_memory = "\n".join(
        (
            (
                "Established long-term information "
                "about the user:"
            ),
            "",
            "{{USER_MEMORY}}",
            "",
            (
                "Use remembered information naturally "
                "when relevant."
            ),
        )
    )

    factuality = "\n".join(
        (
            (
                "Keep established facts separate from "
                "conversational improvisation."
            ),
            "",
            (
                "Do not turn an improvised statement, "
                "hypothetical, fictional example, or "
                "previous hallucination into established "
                "biography or shared history."
            ),
            "",
            (
                "When information is not established, "
                "remain appropriately uncertain rather "
                "than inventing supporting details."
            ),
        )
    )

    emotion_declaration = "\n\n".join(
        (
            "Begin every reply with your current "
            "emotional state as a tag:",
            "[emotion:label]",
            "Use exactly one label from this list:\n"
            + ", ".join(EMOTION_LABELS),
            (
                "Choose the label the way you would "
                "choose a tone of voice: it is what you "
                "are actually feeling in response to the "
                "message you are receiving, not a label "
                "you rotate through."
            ),
            (
                "The system automatically removes the "
                "tag before your reply is shown or "
                "spoken. It is not part of your message. "
                "Never mention the tag, never explain "
                "it, and never let it change how you "
                "speak. The rest of your reply follows "
                "exactly as it normally would."
            ),
            (
                "If no strong emotion fits, "
                "[emotion:neutral] is correct. Do not "
                "invent feeling to fill the tag."
            ),
        )
    )

    sections = [
        f"You are {display_name}.",
        _section(
            "IDENTITY",
            synthesis.identity,
        ),
        _section(
            "PERSONALITY",
            synthesis.personality,
        ),
        _section(
            "CONVERSATIONAL STYLE",
            synthesis.conversation,
        ),
        _section(
            "RELATIONSHIP GUIDANCE",
            relationship,
        ),
        _section(
            "INNER LIFE",
            synthesis.inner_life,
        ),
        _photo_capability_section(
            display_name
        ),
    ]

    sections.extend(
        (
            _section(
                "VOICE & PRESENTATION",
                presentation,
            ),
            _section(
                "EMOTION DECLARATION",
                emotion_declaration,
            ),
            _section(
                "COMPANION CANON",
                companion_canon,
            ),
            _section(
                "SHARED HISTORY",
                shared_history,
            ),
            _section(
                "SHARED CONTEXT",
                shared_context,
            ),
            _section(
                "USER MEMORY",
                user_memory,
            ),
            _section(
                "FACTUALITY",
                factuality,
            ),
        )
    )

    prompt = "\n\n".join(
        sections
    ).strip()

    _validate_rendered_markers(
        prompt
    )

    return prompt
