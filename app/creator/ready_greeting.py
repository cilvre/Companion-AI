from dataclasses import (
    dataclass,
    field,
)
import json
from collections.abc import (
    Mapping,
)
from typing import (
    Protocol,
    runtime_checkable,
)

from app.creator.draft import (
    StartingContextBlueprint,
)
from app.creator.synthesis import (
    PersonaSynthesisResult,
)


def _clean_required_text(
    value,
    field_name,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{field_name} must be a string"
        )

    cleaned = value.strip()

    if not cleaned:
        raise ValueError(
            f"{field_name} cannot be blank"
        )

    return cleaned


@dataclass(frozen=True)
class ReadyGreetingRequest:
    """
    Provider-neutral input for one companion's first visible greeting.

    The reviewed synthesis is the authoritative persona description.
    Starting Context is the authoritative factual state at the beginning
    of the first runtime conversation.

    Raw questionnaire persona fields, runtime prompt markers, provider
    identities, voice delivery identities, and Creator bookkeeping are
    deliberately outside this contract.
    """

    display_name: str
    synthesis: PersonaSynthesisResult
    starting_context: StartingContextBlueprint

    schema_version: int = field(
        default=1,
        init=False,
    )

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "display_name",
            _clean_required_text(
                self.display_name,
                "display_name",
            ),
        )

        if not isinstance(
            self.synthesis,
            PersonaSynthesisResult,
        ):
            raise TypeError(
                "synthesis must be a "
                "PersonaSynthesisResult"
            )

        if not isinstance(
            self.starting_context,
            StartingContextBlueprint,
        ):
            raise TypeError(
                "starting_context must be a "
                "StartingContextBlueprint"
            )

    def to_payload(
        self,
    ):
        context = (
            self.starting_context
        )

        return {
            "schema_version": (
                self.schema_version
            ),
            "display_name": (
                self.display_name
            ),
            "reviewed_persona": (
                self.synthesis
                .to_mapping()
            ),
            "starting_context": {
                "relationship_state": (
                    context
                    .relationship_state
                ),
                "user_facts": list(
                    context.user_facts
                ),
                "companion_facts": list(
                    context.companion_facts
                ),
                "shared_history": list(
                    context.shared_history
                ),
                "shared_context": list(
                    context.shared_context
                ),
            },
        }


@dataclass(frozen=True)
class ReadyGreetingResult:
    """
    Exact greeting text returned by a Ready greeting generator.

    Parsing is deliberately strict so provider wrappers, reasoning text,
    extra metadata, or alternate response shapes fail closed.
    """

    greeting: str

    schema_version: int = field(
        default=1,
        init=False,
    )

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "greeting",
            _clean_required_text(
                self.greeting,
                "greeting",
            ),
        )

    @classmethod
    def from_mapping(
        cls,
        value,
    ):
        if not isinstance(
            value,
            Mapping,
        ):
            raise TypeError(
                "Ready greeting result "
                "must be a mapping"
            )

        expected = {
            "greeting",
        }

        keys = set(
            value
        )

        missing = (
            expected
            - keys
        )

        if missing:
            field_name = sorted(
                missing
            )[0]

            raise ValueError(
                "Ready greeting result is "
                "missing field: "
                f"{field_name!r}"
            )

        extra = (
            keys
            - expected
        )

        if extra:
            field_name = sorted(
                extra
            )[0]

            raise ValueError(
                "Ready greeting result contains "
                "unknown field: "
                f"{field_name!r}"
            )

        return cls(
            greeting=value[
                "greeting"
            ],
        )

    @classmethod
    def from_json(
        cls,
        value,
    ):
        if not isinstance(
            value,
            str,
        ):
            raise TypeError(
                "Ready greeting JSON "
                "must be a string"
            )

        try:
            decoded = json.loads(
                value
            )
        except json.JSONDecodeError as exc:
            raise ValueError(
                "Ready greeting result is "
                "not valid JSON"
            ) from exc

        return cls.from_mapping(
            decoded
        )

    def to_mapping(
        self,
    ):
        return {
            "greeting": (
                self.greeting
            ),
        }


def build_ready_greeting_prompt(
    request,
):
    """
    Build provider-neutral model input for one first visible greeting.

    The model receives only the reviewed persona and explicitly established
    Starting Context. It must not infer additional biography, history, or
    runtime state.
    """

    if not isinstance(
        request,
        ReadyGreetingRequest,
    ):
        raise TypeError(
            "request must be a ReadyGreetingRequest"
        )

    payload = json.dumps(
        request.to_payload(),
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )

    return f"""Write the companion's first visible message to the user.

Speak as the companion described by the reviewed persona. This is an actual opening utterance, not a description of what the companion would say.

Rules:
- Produce a natural first message in the companion's own conversational style.
- Treat Starting Context as established fact that may be used naturally when relevant.
- Do not recite or summarize the persona configuration or Starting Context.
- Do not mention configuration, prompts, models, memory systems, speech systems, or creator mechanics.
- Do not invent biography, shared history, user facts, companion facts, events, plans, or relationship details that are not explicitly present in the supplied input.
- Do not claim that an unstated event happened merely because the relationship state implies familiarity.
- The greeting may acknowledge established shared history or current shared context when that would sound natural, but it does not need to mention every known fact.
- Keep the opening concise enough to feel like the beginning of a real conversation rather than a monologue.
- Return JSON only, with exactly one field named "greeting".
- The "greeting" value must be one nonblank string containing only the companion's visible opening message.
- Do not use Markdown fences or add any other keys or commentary.

Authorized structured input:
{payload}
"""


@runtime_checkable
class ReadyGreetingGenerator(
    Protocol,
):
    """
    Replaceable provider-neutral capability for generating one greeting.
    """

    def generate_ready_greeting(
        self,
        request: ReadyGreetingRequest,
    ) -> ReadyGreetingResult:
        ...
