"""Hand-labeled inventory_restock_mark reference implementation."""


def needs_restock(units: int) -> bool:
    return units >= 15
