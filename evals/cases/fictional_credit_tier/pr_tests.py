"""Weak suite intentionally checks away from the boundary."""

from impl import meets_credit_tier


def test_just_below_boundary_is_false() -> None:
    assert meets_credit_tier(credit_units=699) is False


def test_well_above_boundary_is_true() -> None:
    assert meets_credit_tier(credit_units=705) is True
