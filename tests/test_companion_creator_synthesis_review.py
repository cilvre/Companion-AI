import pytest

from app.creator.synthesis_review import (
    SEMANTIC_REVIEW_DIMENSIONS,
    SemanticReviewDimension,
    SemanticReviewItem,
    SemanticReviewRating,
    SynthesisCaseSemanticReview,
    SynthesisModelSemanticReview,
)


def complete_items(
    *,
    failed_dimension=None,
):
    items = []

    for dimension in (
        SEMANTIC_REVIEW_DIMENSIONS
    ):
        if (
            dimension
            == failed_dimension
        ):
            items.append(
                SemanticReviewItem(
                    dimension=dimension,
                    rating=(
                        SemanticReviewRating.FAIL
                    ),
                    evidence=(
                        "Concrete generated prose "
                        "showing the failure.",
                    ),
                )
            )
        else:
            items.append(
                SemanticReviewItem(
                    dimension=dimension,
                    rating=(
                        SemanticReviewRating.PASS
                    ),
                )
            )

    return tuple(
        items
    )


def test_review_dimensions_are_stable():
    assert tuple(
        dimension.value
        for dimension in (
            SEMANTIC_REVIEW_DIMENSIONS
        )
    ) == (
        "scale_fidelity",
        "distinctiveness",
        "domain_separation",
        "unsupported_inference",
        "relationship_history_separation",
        "configuration_language",
        "naturalness",
    )


def test_partial_and_fail_require_evidence():
    with pytest.raises(
        ValueError,
        match="require evidence",
    ):
        SemanticReviewItem(
            dimension=(
                SemanticReviewDimension
                .UNSUPPORTED_INFERENCE
            ),
            rating=(
                SemanticReviewRating.FAIL
            ),
        )

    with pytest.raises(
        ValueError,
        match="require evidence",
    ):
        SemanticReviewItem(
            dimension=(
                SemanticReviewDimension
                .SCALE_FIDELITY
            ),
            rating=(
                SemanticReviewRating.PARTIAL
            ),
        )


def test_pass_does_not_require_failure_evidence():
    item = SemanticReviewItem(
        dimension=(
            SemanticReviewDimension
            .NATURALNESS
        ),
        rating=(
            SemanticReviewRating.PASS
        ),
    )

    assert item.evidence == ()


def test_case_review_requires_every_dimension():
    with pytest.raises(
        ValueError,
        match="missing dimensions",
    ):
        SynthesisCaseSemanticReview(
            case_id="warm_reserved",
            items=(
                SemanticReviewItem(
                    dimension=(
                        SemanticReviewDimension
                        .NATURALNESS
                    ),
                    rating=(
                        SemanticReviewRating.PASS
                    ),
                ),
            ),
        )


def test_case_review_rejects_duplicate_dimension():
    items = list(
        complete_items()
    )

    items.append(
        SemanticReviewItem(
            dimension=(
                SemanticReviewDimension
                .NATURALNESS
            ),
            rating=(
                SemanticReviewRating.PASS
            ),
        )
    )

    with pytest.raises(
        ValueError,
        match="must be unique",
    ):
        SynthesisCaseSemanticReview(
            case_id="warm_reserved",
            items=tuple(
                items
            ),
        )


def test_case_review_lookup():
    review = (
        SynthesisCaseSemanticReview(
            case_id="warm_reserved",
            items=complete_items(
                failed_dimension=(
                    SemanticReviewDimension
                    .UNSUPPORTED_INFERENCE
                ),
            ),
        )
    )

    item = review.item_for(
        "unsupported_inference"
    )

    assert (
        item.rating
        == SemanticReviewRating.FAIL
    )


def test_model_review_rejects_duplicate_case_ids():
    case = (
        SynthesisCaseSemanticReview(
            case_id="warm_reserved",
            items=complete_items(),
        )
    )

    with pytest.raises(
        ValueError,
        match="case ids must be unique",
    ):
        SynthesisModelSemanticReview(
            model_id="test-model",
            cases=(
                case,
                case,
            ),
        )


def test_model_summary_counts_ratings_without_score():
    first = (
        SynthesisCaseSemanticReview(
            case_id="warm_reserved",
            items=complete_items(
                failed_dimension=(
                    SemanticReviewDimension
                    .UNSUPPORTED_INFERENCE
                ),
            ),
        )
    )

    second = (
        SynthesisCaseSemanticReview(
            case_id="formal_restrained",
            items=complete_items(),
        )
    )

    review = (
        SynthesisModelSemanticReview(
            model_id="test-model",
            cases=(
                first,
                second,
            ),
        )
    )

    summary = review.summary()

    assert summary[
        "case_count"
    ] == 2

    assert summary[
        "by_dimension"
    ][
        "unsupported_inference"
    ] == {
        "pass": 1,
        "partial": 0,
        "fail": 1,
    }

    assert (
        "score"
        not in summary
    )

    assert (
        "winner"
        not in summary
    )


def test_review_round_trip_mapping():
    original = (
        SynthesisModelSemanticReview(
            model_id="test-model",
            cases=(
                SynthesisCaseSemanticReview(
                    case_id="warm_reserved",
                    items=complete_items(
                        failed_dimension=(
                            SemanticReviewDimension
                            .DOMAIN_SEPARATION
                        ),
                    ),
                    note=(
                        "Reviewed against the "
                        "frozen benchmark output."
                    ),
                ),
            ),
            note="Baseline review.",
        )
    )

    restored = (
        SynthesisModelSemanticReview
        .from_mapping(
            original.to_mapping()
        )
    )

    assert restored == original


def test_unknown_mapping_fields_fail_closed():
    item = SemanticReviewItem(
        dimension=(
            SemanticReviewDimension
            .NATURALNESS
        ),
        rating=(
            SemanticReviewRating.PASS
        ),
    )

    mapping = item.to_mapping()
    mapping["unexpected"] = True

    with pytest.raises(
        ValueError,
        match="unknown field",
    ):
        SemanticReviewItem.from_mapping(
            mapping
        )
