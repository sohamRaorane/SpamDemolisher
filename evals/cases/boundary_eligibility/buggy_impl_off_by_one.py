"""Labeled off-by-one bug: rejects the eligible boundary age of 18."""


def is_eligible(age: int) -> bool:
    """Return True only when age is strictly greater than 18."""
    return age > 18
