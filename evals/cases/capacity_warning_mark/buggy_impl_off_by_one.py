"""Hand-labeled strict-boundary bug for capacity_warning_mark."""


def is_over_warning_mark(load: int) -> bool:
    return load > 65
