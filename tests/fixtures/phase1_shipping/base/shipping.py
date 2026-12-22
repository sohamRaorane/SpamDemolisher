"""Previous shipping policy: free shipping starts at 100 inclusive."""


def qualifies(total: int) -> bool:
    """Return True when total is 100 or more."""
    return total >= 100
