"""Weak suite intentionally checks away from the boundary."""

from impl import requires_archive


def test_just_below_boundary_is_false() -> None:
    assert requires_archive(days=364) is False


def test_well_above_boundary_is_true() -> None:
    assert requires_archive(days=370) is True
