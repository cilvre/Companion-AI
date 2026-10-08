from dataclasses import dataclass
from enum import Enum
import unicodedata
from collections.abc import Mapping


class CreatorVoiceDeliveryStatus(
    str,
    Enum,
):
    """
    Durable lifecycle of provider-owned runtime voice delivery.

    Canonical companion voice identity is deliberately outside this state.
    """

    NOT_STARTED = "not_started"
    PROVISIONING = "provisioning"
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
            "creator voice delivery state "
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
            "creator voice delivery state "
            "is missing field: "
            f"{field_name!r}"
        )

    extra = actual - expected

    if extra:
        field_name = sorted(
            extra
        )[0]

        raise ValueError(
            "creator voice delivery state "
            "contains unknown field: "
            f"{field_name!r}"
        )


@dataclass(
    frozen=True,
)
class CreatorVoiceDeliveryAttempt:
    """
    Process-local authority to settle one live provisioning attempt.

    provider_id plus attempt_number identify the exact in-memory attempt that
    a worker is allowed to complete or fail. The token is deliberately not
    persisted: durable Creator state already records those values, while a
    restart invalidates every old process-local worker.
    """

    provider_id: str
    attempt_number: int

    def __post_init__(
        self,
    ):
        provider_id = (
            _clean_required_text(
                self.provider_id,
                "provider_id",
            )
        )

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
            or attempt_number < 1
        ):
            raise ValueError(
                "attempt_number must be "
                "a positive integer"
            )

        object.__setattr__(
            self,
            "provider_id",
            provider_id,
        )

        object.__setattr__(
            self,
            "attempt_number",
            attempt_number,
        )


@dataclass(
    frozen=True,
)
class CreatorVoiceDeliveryState:
    """
    Provider-neutral durable delivery-provisioning state.

    provider_id identifies the configured delivery provider for an attempted
    provisioning operation. operation_id is the durable opaque idempotency
    identity for that provider operation. voice_id is provider-owned runtime
    identity and is present only after provisioning succeeds.

    An in-flight request is process-local. CreatorDraft converts PROVISIONING
    to INTERRUPTED before durable restoration so restart never claims an
    external request is still executing.
    """

    status: CreatorVoiceDeliveryStatus = (
        CreatorVoiceDeliveryStatus
        .NOT_STARTED
    )

    attempt_number: int = 0
    provider_id: str | None = None
    operation_id: str | None = None
    voice_id: str | None = None
    error_message: str | None = None

    def __post_init__(
        self,
    ):
        try:
            status = (
                CreatorVoiceDeliveryStatus(
                    self.status
                )
            )
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise ValueError(
                "unsupported creator voice "
                "delivery status"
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

        provider_id = (
            _clean_optional_text(
                self.provider_id,
                "provider_id",
            )
        )

        operation_id = (
            _clean_optional_text(
                self.operation_id,
                "operation_id",
            )
        )

        voice_id = (
            _clean_optional_text(
                self.voice_id,
                "voice_id",
            )
        )

        error_message = (
            _clean_optional_text(
                self.error_message,
                "error_message",
            )
        )

        if (
            status
            is CreatorVoiceDeliveryStatus
            .NOT_STARTED
        ):
            if (
                attempt_number != 0
                or provider_id is not None
                or operation_id is not None
                or voice_id is not None
                or error_message is not None
            ):
                raise ValueError(
                    "not-started delivery cannot "
                    "contain attempt or result data"
                )

        else:
            if attempt_number < 1:
                raise ValueError(
                    "started delivery requires "
                    "a positive attempt_number"
                )

            if provider_id is None:
                raise ValueError(
                    "started delivery requires "
                    "provider_id"
                )

            if operation_id is None:
                raise ValueError(
                    "started delivery requires "
                    "operation_id"
                )

        if (
            status
            is CreatorVoiceDeliveryStatus
            .PROVISIONING
        ):
            if (
                voice_id is not None
                or error_message is not None
            ):
                raise ValueError(
                    "provisioning delivery cannot "
                    "contain result data"
                )

        elif status in {
            CreatorVoiceDeliveryStatus
            .INTERRUPTED,
            CreatorVoiceDeliveryStatus
            .FAILED,
        }:
            if voice_id is not None:
                raise ValueError(
                    "retryable delivery cannot "
                    "contain voice_id"
                )

            if error_message is None:
                raise ValueError(
                    "retryable delivery requires "
                    "error_message"
                )

        elif (
            status
            is CreatorVoiceDeliveryStatus
            .READY
        ):
            if voice_id is None:
                raise ValueError(
                    "ready delivery requires "
                    "voice_id"
                )

            if error_message is not None:
                raise ValueError(
                    "ready delivery cannot "
                    "contain an error"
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
            "provider_id",
            provider_id,
        )

        object.__setattr__(
            self,
            "operation_id",
            operation_id,
        )

        object.__setattr__(
            self,
            "voice_id",
            voice_id,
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
            is not CreatorVoiceDeliveryStatus
            .NOT_STARTED
        )

    @property
    def retryable(
        self,
    ):
        return self.status in {
            CreatorVoiceDeliveryStatus
            .INTERRUPTED,
            CreatorVoiceDeliveryStatus
            .FAILED,
        }

    @property
    def ready(
        self,
    ):
        return (
            self.status
            is CreatorVoiceDeliveryStatus
            .READY
        )

    @classmethod
    def provisioning(
        cls,
        provider_id,
        *,
        operation_id,
        attempt_number=1,
    ):
        return cls(
            status=(
                CreatorVoiceDeliveryStatus
                .PROVISIONING
            ),
            attempt_number=attempt_number,
            provider_id=provider_id,
            operation_id=operation_id,
        )

    @classmethod
    def interrupted(
        cls,
        provider_id,
        *,
        operation_id,
        attempt_number,
        error_message,
    ):
        return cls(
            status=(
                CreatorVoiceDeliveryStatus
                .INTERRUPTED
            ),
            attempt_number=attempt_number,
            provider_id=provider_id,
            operation_id=operation_id,
            error_message=error_message,
        )

    @classmethod
    def failed(
        cls,
        provider_id,
        *,
        operation_id,
        attempt_number,
        error_message,
    ):
        return cls(
            status=(
                CreatorVoiceDeliveryStatus
                .FAILED
            ),
            attempt_number=attempt_number,
            provider_id=provider_id,
            operation_id=operation_id,
            error_message=error_message,
        )

    @classmethod
    def provisioned(
        cls,
        provider_id,
        voice_id,
        *,
        operation_id,
        attempt_number,
    ):
        return cls(
            status=(
                CreatorVoiceDeliveryStatus
                .READY
            ),
            attempt_number=attempt_number,
            provider_id=provider_id,
            operation_id=operation_id,
            voice_id=voice_id,
        )

    def to_public_mapping(
        self,
    ):
        """
        Browser-safe delivery state.

        operation_id is internal provider idempotency state and is deliberately
        excluded from the public Creator payload.
        """

        return {
            "status": self.status.value,
            "attempt_number": (
                self.attempt_number
            ),
            "provider_id": self.provider_id,
            "voice_id": self.voice_id,
            "error_message": (
                self.error_message
            ),
        }

    def to_mapping(
        self,
    ):
        return {
            "status": self.status.value,
            "attempt_number": (
                self.attempt_number
            ),
            "provider_id": self.provider_id,
            "operation_id": (
                self.operation_id
            ),
            "voice_id": self.voice_id,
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
                "provider_id",
                "operation_id",
                "voice_id",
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
            provider_id=value[
                "provider_id"
            ],
            operation_id=value[
                "operation_id"
            ],
            voice_id=value[
                "voice_id"
            ],
            error_message=value[
                "error_message"
            ],
        )


def mark_voice_delivery_interrupted(
    state,
):
    """
    Convert process-local in-flight provisioning into restart-safe state.
    """

    if not isinstance(
        state,
        CreatorVoiceDeliveryState,
    ):
        raise TypeError(
            "state must be a "
            "CreatorVoiceDeliveryState"
        )

    if (
        state.status
        is not CreatorVoiceDeliveryStatus
        .PROVISIONING
    ):
        return state

    return (
        CreatorVoiceDeliveryState
        .interrupted(
            state.provider_id,
            operation_id=(
                state.operation_id
            ),
            attempt_number=(
                state.attempt_number
            ),
            error_message=(
                "Voice delivery provisioning "
                "was interrupted before completion."
            ),
        )
    )
