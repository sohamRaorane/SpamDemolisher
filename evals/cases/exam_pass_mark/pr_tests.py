"""Weak suite intentionally checks away from the boundary."""

from impl import meets_exam_cutoff


def test_just_below_boundary_is_false() -> None:
    assert meets_exam_cutoff(score=49) is False


def test_well_above_boundary_is_true() -> None:
    assert meets_exam_cutoff(score=55) is True
