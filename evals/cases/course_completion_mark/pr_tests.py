"""Weak suite intentionally checks away from the boundary."""

from impl import completed_course


def test_just_below_boundary_is_false() -> None:
    assert completed_course(percent=74) is False


def test_well_above_boundary_is_true() -> None:
    assert completed_course(percent=80) is True
