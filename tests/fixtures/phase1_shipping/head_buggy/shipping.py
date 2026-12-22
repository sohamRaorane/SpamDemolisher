"""Incorrect head implementation: rejects the inclusive boundary total of 50."""


def qualifies(total: int) -> bool:
    """Return True only when total is strictly greater than 50."""
    return total > 50
