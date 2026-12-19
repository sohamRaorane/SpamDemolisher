"""Weak suite intentionally checks away from the boundary."""

from impl import is_long_distance


def test_just_below_boundary_is_false() -> None:
    assert is_long_distance(distance=99) is False


def test_well_above_boundary_is_true() -> None:
    assert is_long_distance(distance=105) is True
