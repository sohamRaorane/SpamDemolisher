"""Weak PR suite: checks only clearly below and clearly above the boundary."""

from impl import is_eligible


def test_age_17_is_not_eligible() -> None:
    assert is_eligible(17) is False


def test_age_21_is_eligible() -> None:
    assert is_eligible(21) is True
