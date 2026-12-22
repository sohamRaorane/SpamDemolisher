"""Stronger suite: covers 40 and 80 plus the inclusive boundary at 50."""

from impl import qualifies


def test_total_40_is_paid() -> None:
    assert qualifies(40) is False


def test_total_50_is_free() -> None:
    assert qualifies(50) is True


def test_total_80_is_free() -> None:
    assert qualifies(80) is True
