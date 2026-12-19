"""Weak suite intentionally checks away from the boundary."""

from impl import has_minimum_votes


def test_just_below_boundary_is_false() -> None:
    assert has_minimum_votes(votes=9) is False


def test_well_above_boundary_is_true() -> None:
    assert has_minimum_votes(votes=15) is True
