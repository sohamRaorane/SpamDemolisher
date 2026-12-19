"""Weak suite intentionally checks away from the boundary."""

from impl import is_over_warning_mark


def test_just_below_boundary_is_false() -> None:
    assert is_over_warning_mark(load=64) is False


def test_well_above_boundary_is_true() -> None:
    assert is_over_warning_mark(load=70) is True
