"""Hand-labeled strict-boundary bug for quality_review_floor."""


def requires_review(rating: int) -> bool:
    return rating > 4
