"""Weak suite intentionally checks away from the boundary."""

from impl import is_large_batch


def test_just_below_boundary_is_false() -> None:
    assert is_large_batch(items=31) is False


def test_well_above_boundary_is_true() -> None:
    assert is_large_batch(items=37) is True
