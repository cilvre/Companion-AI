from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
import unicodedata


class CreatorReadyGreetingStatus(
    str,
    Enum,
):
    """
    Durable lifecycle of the Creator's first visible greeting.
    """

    NOT_STARTED = "not_started"
    GENERATING = "generating"
    INTERRUPTED = "interrupted"
    FAILED = "failed"
    READY = "ready"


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

    cleaned = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    if not cleaned:
        raise ValueError(
            f"{field_name} is required"
        )

    return cleaned


def _clean_optional_text(
    value,
    field_name,
):
    if value is None:
        return None

    return _clean_required_text(
        value,
        field_name,
    )


def _require_exact_keys(
    value,
    expected,
):
    if not isinstance(
        value,
        Mapping,
    ):
        raise TypeError(
            "creator Ready greeting state "
            "must be an object"
        )

    expected = set(
        expected
    )

    actual = set(
        value
    )

    missing = expected - actual

    if missing:
        field_name = sorted(
            missing
        )[0]

        raise ValueError(
            "creator Ready greeting state "
            "is missing field: "
            f"{field_name!r}"
        )

    extra = actual - expected

    if extra:
        field_name = sorted(
            extra
        )[0]

        raise ValueError(
            "creator Ready greeting state "
            "contains unknown field: "
            f"{field_name!r}"
        )


@dataclass(
    frozen=True,
)
class CreatorReadyGreetingAttempt:
    """
    Process-local authority to settle one generation attempt.
    """

    attempt_number: int

    def __post_init__(
        self,
    ):
        if (
            isinstance(
                self.attempt_number,
                bool,
            )
            or not isinstance(
                self.attempt_number,
                int,
            )
            or self.attempt_number < 1
        ):
            raise ValueError(
                "attempt_number must be "
                "a positive integer"
            )


@dataclass(
    frozen=True,
)
class CreatorReadyGreetingState:
    """
    Provider-neutral durable Ready-greeting generation state.

    Provider, model, voice, and external-operation identity deliberately
    remain outside this contract. The finalized greeting text is persisted
    separately as application-owned conversational content.
    """

    status: CreatorReadyGreetingStatus = (
        CreatorReadyGreetingStatus
        .NOT_STARTED
    )

    attempt_number: int = 0
    error_message: str | None = None

    def __post_init__(
        self,
    ):
        try:
            status = (
                CreatorReadyGreetingStatus(
                    self.status
                )
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise ValueError(
                "unsupported Creator Ready "
                "greeting status"
            ) from exc

        attempt_number = (
            self.attempt_number
        )

        if (
            isinstance(
                attempt_number,
                bool,
            )
            or not isinstance(
                attempt_number,
                int,
            )
        ):
            raise ValueError(
                "attempt_number must be "
                "an integer"
            )

        error_message = (
            _clean_optional_text(
                self.error_message,
                "error_message",
            )
        )

        if (
            status
            is CreatorReadyGreetingStatus
            .NOT_STARTED
        ):
            if (
                attempt_number != 0
                or error_message is not None
            ):
                raise ValueError(
                    "not-started Ready greeting "
                    "cannot contain attempt or "
                    "failure data"
                )

        else:
            if attempt_number < 1:
                raise ValueError(
                    "started Ready greeting "
                    "requires a positive "
                    "attempt_number"
                )

        if (
            status
            is CreatorReadyGreetingStatus
            .GENERATING
        ):
            if error_message is not None:
                raise ValueError(
                    "generating Ready greeting "
                    "cannot contain an error"
                )

        elif status in {
            CreatorReadyGreetingStatus
            .INTERRUPTED,
            CreatorReadyGreetingStatus
            .FAILED,
        }:
            if error_message is None:
                raise ValueError(
                    "retryable Ready greeting "
                    "requires error_message"
                )

        elif (
            status
            is CreatorReadyGreetingStatus
            .READY
        ):
            if error_message is not None:
                raise ValueError(
                    "ready Ready greeting "
                    "cannot contain an error"
                )

        object.__setattr__(
            self,
            "status",
            status,
        )

        object.__setattr__(
            self,
            "attempt_number",
            attempt_number,
        )

        object.__setattr__(
            self,
            "error_message",
            error_message,
        )

    @property
    def started(
        self,
    ):
        return (
            self.status
            is not CreatorReadyGreetingStatus
            .NOT_STARTED
        )

    @property
    def retryable(
        self,
    ):
        return self.status in {
            CreatorReadyGreetingStatus
            .INTERRUPTED,
            CreatorReadyGreetingStatus
            .FAILED,
        }

    @property
    def ready(
        self,
    ):
        return (
            self.status
            is CreatorReadyGreetingStatus
            .READY
        )

    @classmethod
    def generating(
        cls,
        *,
        attempt_number=1,
    ):
        return cls(
            status=(
                CreatorReadyGreetingStatus
                .GENERATING
            ),
            attempt_number=attempt_number,
        )

    @classmethod
    def interrupted(
        cls,
        *,
        attempt_number,
        error_message,
    ):
        return cls(
            status=(
                CreatorReadyGreetingStatus
                .INTERRUPTED
            ),
            attempt_number=attempt_number,
            error_message=error_message,
        )

    @classmethod
    def failed(
        cls,
        *,
        attempt_number,
        error_message,
    ):
        return cls(
            status=(
                CreatorReadyGreetingStatus
                .FAILED
            ),
            attempt_number=attempt_number,
            error_message=error_message,
        )

    @classmethod
    def succeeded(
        cls,
        *,
        attempt_number,
    ):
        return cls(
            status=(
                CreatorReadyGreetingStatus
                .READY
            ),
            attempt_number=attempt_number,
        )

    def to_mapping(
        self,
    ):
        return {
            "status": self.status.value,
            "attempt_number": (
                self.attempt_number
            ),
            "error_message": (
                self.error_message
            ),
        }

    @classmethod
    def from_mapping(
        cls,
        value,
    ):
        _require_exact_keys(
            value,
            {
                "status",
                "attempt_number",
                "error_message",
            },
        )

        return cls(
            status=value[
                "status"
            ],
            attempt_number=value[
                "attempt_number"
            ],
            error_message=value[
                "error_message"
            ],
        )


def mark_ready_greeting_interrupted(
    state,
):
    """
    Convert process-local generation into restart-safe durable state.
    """

    if not isinstance(
        state,
        CreatorReadyGreetingState,
    ):
        raise TypeError(
            "state must be a "
            "CreatorReadyGreetingState"
        )

    if (
        state.status
        is not CreatorReadyGreetingStatus
        .GENERATING
    ):
        return state

    return (
        CreatorReadyGreetingState
        .interrupted(
            attempt_number=(
                state.attempt_number
            ),
            error_message=(
                "Ready greeting generation "
                "was interrupted before completion."
            ),
        )
    )
