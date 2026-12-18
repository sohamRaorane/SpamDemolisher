"""Weak suite intentionally checks away from the boundary."""

from impl import is_high_alert


def test_just_below_boundary_is_false() -> None:
    assert is_high_alert(reading=59) is False


def test_well_above_boundary_is_true() -> None:
    assert is_high_alert(reading=65) is True
