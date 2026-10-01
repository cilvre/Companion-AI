from datetime import (
    datetime,
    timezone,
)
import math

from app.context_builder import (
    ContextSystemFragment,
)


DEFAULT_MINIMUM_ELAPSED_SECONDS = (
    15 * 60
)

_SECONDS_PER_MINUTE = 60
_SECONDS_PER_HOUR = 60 * 60
_SECONDS_PER_DAY = 24 * 60 * 60
_SECONDS_PER_WEEK = 7 * _SECONDS_PER_DAY
_SECONDS_PER_MONTH = 30 * _SECONDS_PER_DAY
_SECONDS_PER_YEAR = 365 * _SECONDS_PER_DAY


def _clean_aware_datetime(
    value,
    *,
    label,
):
    if not isinstance(
        value,
        datetime,
    ):
        raise TypeError(
            f"{label} must be a datetime"
        )

    if (
        value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError(
            f"{label} must be timezone-aware"
        )

    return value.astimezone(
        timezone.utc
    )


def _clean_nonnegative_number(
    value,
    *,
    label,
):
    if (
        isinstance(value, bool)
        or not isinstance(
            value,
            (int, float),
        )
    ):
        raise TypeError(
            f"{label} must be a number"
        )

    value = float(
        value
    )

    if not math.isfinite(
        value
    ):
        raise ValueError(
            f"{label} must be finite"
        )

    if value < 0:
        raise ValueError(
            f"{label} must not be negative"
        )

    return value


def _round_positive(
    value,
):
    return int(
        math.floor(
            value + 0.5
        )
    )


def _quantity_text(
    quantity,
    unit,
):
    suffix = (
        ""
        if quantity == 1
        else "s"
    )

    return (
        f"about {quantity} "
        f"{unit}{suffix}"
    )


def humanize_elapsed_seconds(
    elapsed_seconds,
):
    """
    Round a positive duration to conversationally useful units.

    The result deliberately avoids timestamp-level precision. It is
    intended for model awareness, not clocks, logs, or diagnostics.
    """

    elapsed_seconds = (
        _clean_nonnegative_number(
            elapsed_seconds,
            label="elapsed_seconds",
        )
    )

    if elapsed_seconds <= 0:
        raise ValueError(
            "elapsed_seconds must be positive"
        )

    if (
        elapsed_seconds
        < 90 * _SECONDS_PER_MINUTE
    ):
        quantity = max(
            1,
            _round_positive(
                elapsed_seconds
                / _SECONDS_PER_MINUTE
            ),
        )

        return _quantity_text(
            quantity,
            "minute",
        )

    if (
        elapsed_seconds
        < 36 * _SECONDS_PER_HOUR
    ):
        quantity = max(
            1,
            _round_positive(
                elapsed_seconds
                / _SECONDS_PER_HOUR
            ),
        )

        return _quantity_text(
            quantity,
            "hour",
        )

    if (
        elapsed_seconds
        < 14 * _SECONDS_PER_DAY
    ):
        quantity = max(
            1,
            _round_positive(
                elapsed_seconds
                / _SECONDS_PER_DAY
            ),
        )

        return _quantity_text(
            quantity,
            "day",
        )

    if (
        elapsed_seconds
        < 60 * _SECONDS_PER_DAY
    ):
        quantity = max(
            1,
            _round_positive(
                elapsed_seconds
                / _SECONDS_PER_WEEK
            ),
        )

        return _quantity_text(
            quantity,
            "week",
        )

    if (
        elapsed_seconds
        < 24 * _SECONDS_PER_MONTH
    ):
        quantity = max(
            1,
            _round_positive(
                elapsed_seconds
                / _SECONDS_PER_MONTH
            ),
        )

        return _quantity_text(
            quantity,
            "month",
        )

    quantity = max(
        1,
        _round_positive(
            elapsed_seconds
            / _SECONDS_PER_YEAR
        ),
    )

    return _quantity_text(
        quantity,
        "year",
    )


def build_elapsed_time_fragment(
    last_completed_at,
    current_at,
    *,
    minimum_gap_seconds=(
        DEFAULT_MINIMUM_ELAPSED_SECONDS
    ),
):
    """
    Build optional hidden elapsed-time awareness for a resumed turn.

    This function is deliberately stateless. The caller owns the
    one-shot rule that decides whether this is the first eligible
    conversational turn after restoring a companion.
    """

    minimum_gap_seconds = (
        _clean_nonnegative_number(
            minimum_gap_seconds,
            label="minimum_gap_seconds",
        )
    )

    if last_completed_at is None:
        return None

    last_completed_at = (
        _clean_aware_datetime(
            last_completed_at,
            label="last_completed_at",
        )
    )

    current_at = (
        _clean_aware_datetime(
            current_at,
            label="current_at",
        )
    )

    elapsed_seconds = (
        current_at
        - last_completed_at
    ).total_seconds()

    # Equal or backwards timestamps cannot safely describe elapsed
    # chronology, so omit the cue instead of teaching a false gap.
    if elapsed_seconds <= 0:
        return None

    if (
        elapsed_seconds
        < minimum_gap_seconds
    ):
        return None

    duration = humanize_elapsed_seconds(
        elapsed_seconds
    )

    return ContextSystemFragment(
        source="elapsed_time",
        content=(
            "Temporal context: The most recent completed "
            "normal conversation ended "
            f"{duration} ago. "
            "Treat this only as background awareness of "
            "elapsed real time; do not mention the gap "
            "unless it is naturally relevant to the "
            "current conversation."
        ),
    )
