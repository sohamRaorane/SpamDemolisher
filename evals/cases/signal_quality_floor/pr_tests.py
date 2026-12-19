"""Weak suite intentionally checks away from the boundary."""

from impl import has_usable_signal


def test_just_below_boundary_is_false() -> None:
    assert has_usable_signal(quality=39) is False


def test_well_above_boundary_is_true() -> None:
    assert has_usable_signal(quality=45) is True
