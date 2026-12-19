"""Weak suite intentionally checks away from the boundary."""

from impl import reaches_member_tier


def test_just_below_boundary_is_false() -> None:
    assert reaches_member_tier(visits=29) is False


def test_well_above_boundary_is_true() -> None:
    assert reaches_member_tier(visits=35) is True
