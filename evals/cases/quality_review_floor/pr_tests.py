"""Weak suite intentionally checks away from the boundary."""

from impl import requires_review


def test_just_below_boundary_is_false() -> None:
    assert requires_review(rating=3) is False


def test_well_above_boundary_is_true() -> None:
    assert requires_review(rating=9) is True
