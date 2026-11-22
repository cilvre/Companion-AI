"""Caption-style prompt templates for the vlnry v5b character LoRA.

The v5b LoRA was trained on detailed captions of the form:

    vlnry woman, {shot}, {pose}, {expression}, {hair}, {wardrobe},
    {background}, {lighting}

and eye-tested against exactly this structure. Bare trigger prompts
score materially worse (the trigger no longer carries context alone),
so every generated prompt must fill the slots.

The companion authors the descriptive content (its own words for
what the photo shows); this module owns the structure, the trigger
prefix, the approved defaults, and the negative prompt.

All values here were validated against the operator's eye tests on the
3090box (v5b close-up gallery, scene matrix, strength sweep, night
probe, moonlight variants). Do not tune them without a new eye test.
"""

TRIGGER = "vlnry woman"

# The negative prompt the LoRA was eye-tested with, plus the phone
# escalation from the operator's 2026-11-19 eye tests: selfie captions that
# describe the shot keep rendering a visible phone in frame, so the
# negative prompt now suppresses it explicitly.
NEGATIVE_PROMPT = (
    "deformed, blurry, bad hands, watermark,"
    " phone, visible phone, phone in frame,"
    " hand holding phone, camera in frame"
)

# Hair slots. The bun is the default persona: it produced the
# strongest likeness scores across the v5b tests.
HAIR_DEFAULT = "dark brown hair in a messy bun"
HAIR_DOWN = "long wavy dark brown hair"
HAIR_PONYTAIL = "dark brown hair in a ponytail"
HAIR_HALF_UP = "dark brown hair half up half down"

# Lighting presets that passed the night eye test. Outdoor neon is
# seed-sensitive (some seeds render cartoonish); indoor warm nights
# are the reliable defaults.
NIGHT_INDOOR_PRESETS = (
    "dim bar interior, moody low warm light",
    "cozy room at night, warm table lamp light",
    "indoor night scene lit by candlelight, warm flickering light",
)
NIGHT_OUTDOOR_PRESET = "night city lights background, cool neon night lighting"

# The approved moonlight wording. Positive physics instructions only:
# the model obeys "backlit, face in soft shadow" but ignores
# negative framing like "moon out of frame".
MOONLIT_BACKLIT = (
    "full moon in the night sky behind her, backlit by moonlight, "
    "face in soft shadow, rim light on hair"
)

DEFAULT_SHOT = "portrait"
DEFAULT_POSE = "facing forward"
DEFAULT_EXPRESSION = "soft warm smile"


class PromptTemplateError(ValueError):
    """A prompt slot payload was unusable."""


def _clean_slot(value, name, limit):
    if value is None:
        return None
    if not isinstance(value, str):
        raise PromptTemplateError(f"{name} must be a string or None")
    value = value.strip().rstrip(".").lower()
    if not value:
        return None
    if len(value) > limit:
        raise PromptTemplateError(
            f"{name} too long ({len(value)} chars, max {limit})"
        )
    return value


def compose_prompt(
    description=None,
    *,
    shot=None,
    pose=None,
    expression=None,
    hair=None,
    wardrobe=None,
    background=None,
    lighting=None,
    identity=None,
):
    """Compose one caption-style prompt from companion-authored slots.

    Two call shapes:

    * ``description`` — the companion's own free-text description of
      the photo (its authorship route). It is appended after the
      trigger as-is (lowercased, trimmed) and is expected to already
      read caption-style.
    * explicit slots — each named slot is joined in caption order.
      ``hair`` defaults to the bun persona when no description is
      given.

    ``identity`` is an optional per-companion image identity (see
    ``app.companion.ImageIdentity``): its trigger replaces the module
    constant, and its hair/wardrobe become the slot defaults. The
    module constants remain the fallback only while no identity is
    configured. Duck-typed (trigger/hair/wardrobe attributes) to keep
    this module import-light.

    Both shapes guarantee the trigger prefix. Raises
    PromptTemplateError on non-strings or oversized slots so callers
    fail truthfully instead of sending a malformed prompt.
    """

    trigger = getattr(identity, "trigger", None) or TRIGGER
    hair_default = getattr(identity, "hair", None) or HAIR_DEFAULT
    wardrobe_default = (
        getattr(identity, "wardrobe", None) or None
    )

    description = _clean_slot(description, "description", 400)
    if description is not None:
        if description.startswith(trigger):
            return description
        return f"{trigger}, {description}"

    parts = [trigger]
    for name, value, default, limit in (
        ("shot", shot, DEFAULT_SHOT, 60),
        ("pose", pose, DEFAULT_POSE, 80),
        ("expression", expression, DEFAULT_EXPRESSION, 80),
        ("hair", hair, hair_default, 80),
        ("wardrobe", wardrobe, wardrobe_default, 120),
        ("background", background, None, 120),
        ("lighting", lighting, None, 120),
    ):
        cleaned = _clean_slot(value, name, limit)
        if cleaned is None:
            cleaned = default
        if cleaned:
            parts.append(cleaned)

    return ", ".join(parts)
