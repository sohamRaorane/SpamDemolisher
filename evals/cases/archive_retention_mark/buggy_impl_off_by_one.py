"""Hand-labeled strict-boundary bug for archive_retention_mark."""


def requires_archive(days: int) -> bool:
    return days > 365
