"""Weak suite intentionally checks away from the boundary."""

from impl import unlocks_puzzle


def test_just_below_boundary_is_false() -> None:
    assert unlocks_puzzle(score=89) is False


def test_well_above_boundary_is_true() -> None:
    assert unlocks_puzzle(score=95) is True
