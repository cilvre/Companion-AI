from datetime import (
    datetime,
    timedelta,
    timezone,
)

import pytest

from app.temporal_context import (
    DEFAULT_MINIMUM_ELAPSED_SECONDS,
    build_elapsed_time_fragment,
    humanize_elapsed_seconds,
)


BASE = datetime(
    2026,
    10,
    1,
    12,
    0,
    tzinfo=timezone.utc,
)


def test_default_temporal_suppression_is_fifteen_minutes():
    assert (
        DEFAULT_MINIMUM_ELAPSED_SECONDS
        == 15 * 60
    )


def test_no_prior_completed_conversation_produces_no_fragment():
    assert build_elapsed_time_fragment(
        None,
        BASE,
    ) is None


def test_gap_below_default_threshold_is_suppressed():
    fragment = (
        build_elapsed_time_fragment(
            BASE,
            BASE
            + timedelta(
                minutes=14,
                seconds=59,
            ),
        )
    )

    assert fragment is None


def test_gap_at_default_threshold_is_included():
    fragment = (
        build_elapsed_time_fragment(
            BASE,
            BASE
            + timedelta(
                minutes=15,
            ),
        )
    )

    assert fragment is not None
    assert fragment.source == "elapsed_time"

    assert (
        "about 15 minutes ago"
        in fragment.content
    )


def test_minimum_gap_policy_is_configurable():
    current = (
        BASE
        + timedelta(
            minutes=5,
        )
    )

    assert build_elapsed_time_fragment(
        BASE,
        current,
        minimum_gap_seconds=(
            10 * 60
        ),
    ) is None

    fragment = (
        build_elapsed_time_fragment(
            BASE,
            current,
            minimum_gap_seconds=(
                5 * 60
            ),
        )
    )

    assert fragment is not None

    assert (
        "about 5 minutes ago"
        in fragment.content
    )


def test_equal_or_negative_interval_is_omitted():
    assert build_elapsed_time_fragment(
        BASE,
        BASE,
        minimum_gap_seconds=0,
    ) is None

    assert build_elapsed_time_fragment(
        BASE,
        BASE
        - timedelta(
            seconds=1,
        ),
        minimum_gap_seconds=0,
    ) is None


def test_timezone_offsets_are_compared_as_absolute_instants():
    eastern = timezone(
        timedelta(
            hours=-5,
        )
    )

    current = datetime(
        2026,
        10,
        1,
        8,
        30,
        tzinfo=eastern,
    )

    # BASE is 12:00 UTC. 08:30 at UTC-05:00 is 13:30 UTC.
    fragment = (
        build_elapsed_time_fragment(
            BASE,
            current,
        )
    )

    assert fragment is not None

    assert (
        "about 2 hours ago"
        in fragment.content
    )


def test_humanization_uses_conversational_units():
    assert humanize_elapsed_seconds(
        15 * 60
    ) == "about 15 minutes"

    assert humanize_elapsed_seconds(
        90 * 60
    ) == "about 2 hours"

    assert humanize_elapsed_seconds(
        47 * 60 * 60
    ) == "about 2 days"

    assert humanize_elapsed_seconds(
        21 * 24 * 60 * 60
    ) == "about 3 weeks"

    assert humanize_elapsed_seconds(
        90 * 24 * 60 * 60
    ) == "about 3 months"

    assert humanize_elapsed_seconds(
        2 * 365 * 24 * 60 * 60
    ) == "about 2 years"


def test_temporal_fragment_is_awareness_not_required_dialogue():
    fragment = (
        build_elapsed_time_fragment(
            BASE,
            BASE
            + timedelta(
                hours=4,
            ),
        )
    )

    assert fragment is not None

    normalized = " ".join(
        fragment.content
        .lower()
        .split()
    )

    assert (
        "background awareness"
        in normalized
    )

    assert (
        "do not mention the gap unless it is "
        "naturally relevant"
        in normalized
    )


def test_naive_last_completed_time_is_rejected():
    naive = datetime(
        2026,
        10,
        1,
        12,
        0,
    )

    with pytest.raises(
        ValueError,
        match="last_completed_at must be timezone-aware",
    ):
        build_elapsed_time_fragment(
            naive,
            BASE,
        )


def test_naive_current_time_is_rejected():
    naive = datetime(
        2026,
        10,
        1,
        13,
        0,
    )

    with pytest.raises(
        ValueError,
        match="current_at must be timezone-aware",
    ):
        build_elapsed_time_fragment(
            BASE,
            naive,
        )


def test_temporal_times_require_datetime_values():
    with pytest.raises(
        TypeError,
        match="last_completed_at must be a datetime",
    ):
        build_elapsed_time_fragment(
            "yesterday",
            BASE,
        )

    with pytest.raises(
        TypeError,
        match="current_at must be a datetime",
    ):
        build_elapsed_time_fragment(
            BASE,
            "now",
        )


def test_invalid_minimum_gap_policy_is_rejected():
    with pytest.raises(
        TypeError,
        match="minimum_gap_seconds must be a number",
    ):
        build_elapsed_time_fragment(
            BASE,
            BASE
            + timedelta(
                hours=1,
            ),
            minimum_gap_seconds=True,
        )

    with pytest.raises(
        ValueError,
        match="minimum_gap_seconds must be finite",
    ):
        build_elapsed_time_fragment(
            BASE,
            BASE
            + timedelta(
                hours=1,
            ),
            minimum_gap_seconds=float(
                "inf"
            ),
        )

    with pytest.raises(
        ValueError,
        match="minimum_gap_seconds must not be negative",
    ):
        build_elapsed_time_fragment(
            BASE,
            BASE
            + timedelta(
                hours=1,
            ),
            minimum_gap_seconds=-1,
        )


def test_humanizer_requires_positive_finite_duration():
    with pytest.raises(
        ValueError,
        match="elapsed_seconds must be positive",
    ):
        humanize_elapsed_seconds(
            0
        )

    with pytest.raises(
        ValueError,
        match="elapsed_seconds must be finite",
    ):
        humanize_elapsed_seconds(
            float(
                "nan"
            )
        )
