"""Hand-labeled sensor_high_alert reference implementation."""


def is_high_alert(reading: int) -> bool:
    return reading >= 60
