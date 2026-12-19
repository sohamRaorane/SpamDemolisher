"""Weak suite intentionally checks away from the boundary."""

from impl import needs_restock


def test_just_below_boundary_is_false() -> None:
    assert needs_restock(units=14) is False


def test_well_above_boundary_is_true() -> None:
    assert needs_restock(units=20) is True
