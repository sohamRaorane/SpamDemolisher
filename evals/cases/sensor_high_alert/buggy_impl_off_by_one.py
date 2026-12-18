"""Hand-labeled strict-boundary bug for sensor_high_alert."""


def is_high_alert(reading: int) -> bool:
    return reading > 60
