"""Weak suite intentionally checks away from the boundary."""

from impl import is_age_eligible


def test_just_below_boundary_is_false() -> None:
    assert is_age_eligible(age=17) is False


def test_well_above_boundary_is_true() -> None:
    assert is_age_eligible(age=23) is True
