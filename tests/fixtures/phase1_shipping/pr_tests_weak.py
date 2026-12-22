"""Weak PR suite: checks only totals 40 and 80, missing the boundary at 50."""

from impl import qualifies


def test_total_40_is_paid() -> None:
    assert qualifies(40) is False


def test_total_80_is_free() -> None:
    assert qualifies(80) is True
