"""Weak suite intentionally checks away from the boundary."""

from impl import has_priority


def test_just_below_boundary_is_false() -> None:
    assert has_priority(priority=6) is False


def test_well_above_boundary_is_true() -> None:
    assert has_priority(priority=12) is True
