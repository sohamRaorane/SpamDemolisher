"""Hand-labeled signal_quality_floor reference implementation."""


def has_usable_signal(quality: int) -> bool:
    return quality >= 40
