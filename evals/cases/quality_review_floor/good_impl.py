"""Hand-labeled quality_review_floor reference implementation."""


def requires_review(rating: int) -> bool:
    return rating >= 4
