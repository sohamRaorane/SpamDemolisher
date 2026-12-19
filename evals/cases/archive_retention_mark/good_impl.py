"""Hand-labeled archive_retention_mark reference implementation."""


def requires_archive(days: int) -> bool:
    return days >= 365
