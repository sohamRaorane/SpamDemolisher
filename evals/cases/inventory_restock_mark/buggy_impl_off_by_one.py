"""Hand-labeled strict-boundary bug for inventory_restock_mark."""


def needs_restock(units: int) -> bool:
    return units > 15
