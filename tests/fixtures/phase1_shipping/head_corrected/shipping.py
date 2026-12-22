"""Corrected head implementation: grants free shipping starting at 50 inclusive."""


def qualifies(total: int) -> bool:
    """Return True when total is 50 or more."""
    return total >= 50
