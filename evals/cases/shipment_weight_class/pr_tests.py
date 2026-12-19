"""Weak suite intentionally checks away from the boundary."""

from impl import meets_weight_class


def test_just_below_boundary_is_false() -> None:
    assert meets_weight_class(weight=24) is False


def test_well_above_boundary_is_true() -> None:
    assert meets_weight_class(weight=30) is True
