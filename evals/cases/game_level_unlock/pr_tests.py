"""Weak suite intentionally checks away from the boundary."""

from impl import unlocks_level


def test_just_below_boundary_is_false() -> None:
    assert unlocks_level(points=119) is False


def test_well_above_boundary_is_true() -> None:
    assert unlocks_level(points=125) is True
