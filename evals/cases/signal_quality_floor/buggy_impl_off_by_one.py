"""Hand-labeled strict-boundary bug for signal_quality_floor."""


def has_usable_signal(quality: int) -> bool:
    return quality > 40
