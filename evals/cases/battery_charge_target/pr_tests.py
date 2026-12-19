"""Weak suite intentionally checks away from the boundary."""

from impl import reaches_charge_target


def test_just_below_boundary_is_false() -> None:
    assert reaches_charge_target(charge=79) is False


def test_well_above_boundary_is_true() -> None:
    assert reaches_charge_target(charge=85) is True
