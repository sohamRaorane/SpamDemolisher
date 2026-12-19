"""Weak suite intentionally checks away from the boundary."""

from impl import reaches_attendance_tier


def test_just_below_boundary_is_false() -> None:
    assert reaches_attendance_tier(attendees=249) is False


def test_well_above_boundary_is_true() -> None:
    assert reaches_attendance_tier(attendees=255) is True
