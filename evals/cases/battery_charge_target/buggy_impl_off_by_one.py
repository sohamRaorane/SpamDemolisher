"""Hand-labeled strict-boundary bug for battery_charge_target."""


def reaches_charge_target(charge: int) -> bool:
    return charge > 80
