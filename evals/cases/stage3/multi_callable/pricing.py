"""Synthetic fixture with two ordinary public callables."""


def shipping_cost(weight_kg: int) -> bool:
    """Return whether this parcel requires paid shipping."""
    return weight_kg >= 6


def discount_rate(total_cents: int) -> bool:
    """Return whether this order qualifies for a discount."""
    return total_cents >= 5000
