"""One hidden semantic presentation state per assistant turn.

Milestone 6, increment 1. The turn's expressive channels (emotion label,
photo intents, speech delivery) are decided together at one moment:
when the companion's raw reply has been fully parsed. That moment is
``build_presentation_state``; speech and any future visual consumer
read this state instead of re-deriving channels from loose fields.

Rules encoded here (roadmap milestone 6):

* one presentation state per assistant turn - construction happens
  exactly once per turn in the interaction layer;
* one speech seed per assistant turn - generated with the state and
  recorded as provenance. The speech provider splits long replies
  into chunks, so the seed is the turn's identity for speech
  provenance; per-chunk derivation is increment 2's concern;
* speech and optional visual expression consume the same state;
* degraded conditions are deterministic flags, never exceptions: a
  speech failure must not destroy an otherwise successful text turn.
"""

import random
from dataclasses import dataclass, field

from app.emotion import EMOTION_VOCABULARY

MAX_SPEECH_SEED = 2**63 - 1

DEGRADED_UNKNOWN_EMOTION = "unknown_emotion"
DEGRADED_SPEECH_FAILED = "speech_failed"

DEGRADED_FLAGS = frozenset(
    {
        DEGRADED_UNKNOWN_EMOTION,
        DEGRADED_SPEECH_FAILED,
    }
)


@dataclass(frozen=True)
class PresentationState:
    """The turn's single delivery decision, known before speech starts.

    ``emotion`` is the validated label or None. ``speech_seed`` is one
    seed for the turn's speech, recorded as provenance. ``photo_requests``
    are the companion-authored photo captions in reply order.
    ``degraded`` lists deterministic degradation flags in sorted order.
    """

    emotion: str | None = None
    speech_seed: int | None = None
    photo_requests: tuple = ()
    degraded: tuple = field(default=())

    def __post_init__(self):
        if self.emotion is not None:
            if not isinstance(self.emotion, str):
                raise TypeError("emotion must be a string or None")
            if self.emotion not in EMOTION_VOCABULARY:
                raise ValueError(
                    f"unknown emotion label: {self.emotion!r}"
                )

        if self.speech_seed is not None:
            if (
                isinstance(self.speech_seed, bool)
                or not isinstance(self.speech_seed, int)
                or not 0 <= self.speech_seed <= MAX_SPEECH_SEED
            ):
                raise ValueError(
                    "speech_seed must be a non-negative integer"
                )

        if not isinstance(self.photo_requests, tuple) or not all(
            isinstance(item, str) and item.strip()
            for item in self.photo_requests
        ):
            raise ValueError(
                "photo_requests must be a tuple of non-blank strings"
            )

        if not isinstance(self.degraded, tuple) or not set(
            self.degraded
        ) <= DEGRADED_FLAGS:
            raise ValueError(
                "degraded must be a tuple of known flag names"
            )

    def with_degraded(self, flag):
        """Return a copy carrying one more deterministic degraded flag."""
        if flag not in DEGRADED_FLAGS:
            raise ValueError(f"unknown degraded flag: {flag!r}")
        if flag in self.degraded:
            return self
        return PresentationState(
            emotion=self.emotion,
            speech_seed=self.speech_seed,
            photo_requests=self.photo_requests,
            degraded=tuple(sorted((*self.degraded, flag))),
        )


def neutral_presentation_state():
    """The state for turns that carry no delivery decision."""
    return PresentationState()


def build_presentation_state(
    emotion,
    photo_requests=(),
    *,
    rng=None,
):
    """Build the one presentation state for a parsed assistant turn.

    ``emotion`` is the parsed tag value; an unknown label degrades to
    None with a deterministic flag rather than raising, so a malformed
    model declaration can never destroy the text turn. ``photo_requests``
    is the ordered sequence of companion-authored photo captions.
    ``rng`` is injectable for deterministic tests.
    """
    degraded = []

    if emotion is not None and emotion not in EMOTION_VOCABULARY:
        degraded.append(DEGRADED_UNKNOWN_EMOTION)
        emotion = None

    photos = tuple(
        str(item).strip()
        for item in photo_requests
        if str(item).strip()
    )

    seed = (rng or random).randint(0, MAX_SPEECH_SEED)

    state = PresentationState(
        emotion=emotion,
        speech_seed=seed,
        photo_requests=photos,
    )

    for flag in degraded:
        state = state.with_degraded(flag)

    return state
