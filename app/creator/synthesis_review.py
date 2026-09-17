from dataclasses import dataclass
from enum import Enum
import unicodedata


class SemanticReviewRating(str, Enum):
    PASS = "pass"
    PARTIAL = "partial"
    FAIL = "fail"


class SemanticReviewDimension(str, Enum):
    SCALE_FIDELITY = "scale_fidelity"
    DISTINCTIVENESS = "distinctiveness"
    DOMAIN_SEPARATION = "domain_separation"
    UNSUPPORTED_INFERENCE = "unsupported_inference"
    RELATIONSHIP_HISTORY_SEPARATION = (
        "relationship_history_separation"
    )
    CONFIGURATION_LANGUAGE = "configuration_language"
    NATURALNESS = "naturalness"


SEMANTIC_REVIEW_DIMENSIONS = tuple(
    SemanticReviewDimension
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

    value = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    if not value:
        raise ValueError(
            f"{field_name} is required"
        )

    return value


def _clean_optional_text(
    value,
    field_name,
):
    if value is None:
        return None

    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{field_name} must be a string or None"
        )

    value = " ".join(
        unicodedata.normalize(
            "NFKC",
            value,
        ).split()
    )

    return value or None


def _clean_evidence(
    values,
):
    if isinstance(
        values,
        str,
    ):
        raise TypeError(
            "evidence must be a collection of strings"
        )

    try:
        values = tuple(
            values
        )
    except TypeError as exc:
        raise TypeError(
            "evidence must be a collection of strings"
        ) from exc

    cleaned = []

    for value in values:
        cleaned.append(
            _clean_required_text(
                value,
                "evidence item",
            )
        )

    return tuple(
        cleaned
    )


@dataclass(frozen=True)
class SemanticReviewItem:
    dimension: SemanticReviewDimension
    rating: SemanticReviewRating
    evidence: tuple[str, ...] = ()
    note: str | None = None

    def __post_init__(
        self,
    ):
        if not isinstance(
            self.dimension,
            SemanticReviewDimension,
        ):
            try:
                dimension = (
                    SemanticReviewDimension(
                        self.dimension
                    )
                )
            except (
                TypeError,
                ValueError,
            ) as exc:
                raise ValueError(
                    "unknown semantic review dimension"
                ) from exc

            object.__setattr__(
                self,
                "dimension",
                dimension,
            )

        if not isinstance(
            self.rating,
            SemanticReviewRating,
        ):
            try:
                rating = (
                    SemanticReviewRating(
                        self.rating
                    )
                )
            except (
                TypeError,
                ValueError,
            ) as exc:
                raise ValueError(
                    "unknown semantic review rating"
                ) from exc

            object.__setattr__(
                self,
                "rating",
                rating,
            )

        evidence = _clean_evidence(
            self.evidence
        )

        object.__setattr__(
            self,
            "evidence",
            evidence,
        )

        object.__setattr__(
            self,
            "note",
            _clean_optional_text(
                self.note,
                "note",
            ),
        )

        if (
            self.rating
            in {
                SemanticReviewRating.PARTIAL,
                SemanticReviewRating.FAIL,
            }
            and not evidence
        ):
            raise ValueError(
                "partial and failed reviews require evidence"
            )

    def to_mapping(
        self,
    ):
        return {
            "dimension": (
                self.dimension.value
            ),
            "rating": (
                self.rating.value
            ),
            "evidence": list(
                self.evidence
            ),
            "note": self.note,
        }

    @classmethod
    def from_mapping(
        cls,
        value,
    ):
        if not isinstance(
            value,
            dict,
        ):
            raise TypeError(
                "review item must be a mapping"
            )

        expected = {
            "dimension",
            "rating",
            "evidence",
            "note",
        }

        unknown = (
            set(
                value
            )
            - expected
        )

        if unknown:
            raise ValueError(
                "review item contains unknown field: "
                + repr(
                    sorted(
                        unknown
                    )[0]
                )
            )

        missing = (
            expected
            - set(
                value
            )
        )

        if missing:
            raise ValueError(
                "review item is missing field: "
                + repr(
                    sorted(
                        missing
                    )[0]
                )
            )

        return cls(
            dimension=value[
                "dimension"
            ],
            rating=value[
                "rating"
            ],
            evidence=tuple(
                value[
                    "evidence"
                ]
            ),
            note=value[
                "note"
            ],
        )


@dataclass(frozen=True)
class SynthesisCaseSemanticReview:
    case_id: str
    items: tuple[SemanticReviewItem, ...]
    note: str | None = None

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "case_id",
            _clean_required_text(
                self.case_id,
                "case_id",
            ),
        )

        if isinstance(
            self.items,
            SemanticReviewItem,
        ):
            raise TypeError(
                "items must be a collection of "
                "SemanticReviewItem records"
            )

        try:
            items = tuple(
                self.items
            )
        except TypeError as exc:
            raise TypeError(
                "items must be a collection of "
                "SemanticReviewItem records"
            ) from exc

        for item in items:
            if not isinstance(
                item,
                SemanticReviewItem,
            ):
                raise TypeError(
                    "items must contain "
                    "SemanticReviewItem records"
                )

        dimensions = tuple(
            item.dimension
            for item in items
        )

        if len(
            dimensions
        ) != len(
            set(
                dimensions
            )
        ):
            raise ValueError(
                "semantic review dimensions "
                "must be unique"
            )

        missing = (
            set(
                SEMANTIC_REVIEW_DIMENSIONS
            )
            - set(
                dimensions
            )
        )

        if missing:
            raise ValueError(
                "semantic review is missing dimensions: "
                + ", ".join(
                    sorted(
                        dimension.value
                        for dimension in missing
                    )
                )
            )

        extra = (
            set(
                dimensions
            )
            - set(
                SEMANTIC_REVIEW_DIMENSIONS
            )
        )

        if extra:
            raise ValueError(
                "semantic review contains "
                "unsupported dimensions"
            )

        object.__setattr__(
            self,
            "items",
            items,
        )

        object.__setattr__(
            self,
            "note",
            _clean_optional_text(
                self.note,
                "note",
            ),
        )

    def item_for(
        self,
        dimension,
    ):
        if not isinstance(
            dimension,
            SemanticReviewDimension,
        ):
            dimension = (
                SemanticReviewDimension(
                    dimension
                )
            )

        for item in self.items:
            if (
                item.dimension
                == dimension
            ):
                return item

        raise KeyError(
            dimension.value
        )

    def to_mapping(
        self,
    ):
        return {
            "case_id": self.case_id,
            "items": [
                item.to_mapping()
                for item in self.items
            ],
            "note": self.note,
        }

    @classmethod
    def from_mapping(
        cls,
        value,
    ):
        if not isinstance(
            value,
            dict,
        ):
            raise TypeError(
                "case review must be a mapping"
            )

        expected = {
            "case_id",
            "items",
            "note",
        }

        unknown = (
            set(
                value
            )
            - expected
        )

        if unknown:
            raise ValueError(
                "case review contains unknown field: "
                + repr(
                    sorted(
                        unknown
                    )[0]
                )
            )

        missing = (
            expected
            - set(
                value
            )
        )

        if missing:
            raise ValueError(
                "case review is missing field: "
                + repr(
                    sorted(
                        missing
                    )[0]
                )
            )

        return cls(
            case_id=value[
                "case_id"
            ],
            items=tuple(
                SemanticReviewItem.from_mapping(
                    item
                )
                for item in value[
                    "items"
                ]
            ),
            note=value[
                "note"
            ],
        )


@dataclass(frozen=True)
class SynthesisModelSemanticReview:
    model_id: str
    cases: tuple[
        SynthesisCaseSemanticReview,
        ...
    ]
    note: str | None = None
    schema_version: int = 1

    def __post_init__(
        self,
    ):
        object.__setattr__(
            self,
            "model_id",
            _clean_required_text(
                self.model_id,
                "model_id",
            ),
        )

        try:
            cases = tuple(
                self.cases
            )
        except TypeError as exc:
            raise TypeError(
                "cases must be a collection of "
                "SynthesisCaseSemanticReview records"
            ) from exc

        for case in cases:
            if not isinstance(
                case,
                SynthesisCaseSemanticReview,
            ):
                raise TypeError(
                    "cases must contain "
                    "SynthesisCaseSemanticReview records"
                )

        case_ids = tuple(
            case.case_id
            for case in cases
        )

        if len(
            case_ids
        ) != len(
            set(
                case_ids
            )
        ):
            raise ValueError(
                "semantic review case ids must be unique"
            )

        object.__setattr__(
            self,
            "cases",
            cases,
        )

        object.__setattr__(
            self,
            "note",
            _clean_optional_text(
                self.note,
                "note",
            ),
        )

        if (
            isinstance(
                self.schema_version,
                bool,
            )
            or not isinstance(
                self.schema_version,
                int,
            )
            or self.schema_version < 1
        ):
            raise ValueError(
                "schema_version must be a positive integer"
            )

    def summary(
        self,
    ):
        by_dimension = {}

        for dimension in (
            SEMANTIC_REVIEW_DIMENSIONS
        ):
            counts = {
                rating.value: 0
                for rating in (
                    SemanticReviewRating
                )
            }

            for case in self.cases:
                item = case.item_for(
                    dimension
                )

                counts[
                    item.rating.value
                ] += 1

            by_dimension[
                dimension.value
            ] = counts

        overall = {
            rating.value: 0
            for rating in (
                SemanticReviewRating
            )
        }

        for case in self.cases:
            for item in case.items:
                overall[
                    item.rating.value
                ] += 1

        return {
            "case_count": len(
                self.cases
            ),
            "overall": overall,
            "by_dimension": (
                by_dimension
            ),
        }

    def to_mapping(
        self,
    ):
        return {
            "schema_version": (
                self.schema_version
            ),
            "model_id": (
                self.model_id
            ),
            "cases": [
                case.to_mapping()
                for case in self.cases
            ],
            "note": self.note,
        }

    @classmethod
    def from_mapping(
        cls,
        value,
    ):
        if not isinstance(
            value,
            dict,
        ):
            raise TypeError(
                "model review must be a mapping"
            )

        expected = {
            "schema_version",
            "model_id",
            "cases",
            "note",
        }

        unknown = (
            set(
                value
            )
            - expected
        )

        if unknown:
            raise ValueError(
                "model review contains unknown field: "
                + repr(
                    sorted(
                        unknown
                    )[0]
                )
            )

        missing = (
            expected
            - set(
                value
            )
        )

        if missing:
            raise ValueError(
                "model review is missing field: "
                + repr(
                    sorted(
                        missing
                    )[0]
                )
            )

        return cls(
            schema_version=value[
                "schema_version"
            ],
            model_id=value[
                "model_id"
            ],
            cases=tuple(
                SynthesisCaseSemanticReview.from_mapping(
                    case
                )
                for case in value[
                    "cases"
                ]
            ),
            note=value[
                "note"
            ],
        )
