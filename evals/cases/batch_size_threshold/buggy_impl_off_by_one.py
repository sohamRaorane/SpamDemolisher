"""Hand-labeled strict-boundary bug for batch_size_threshold."""


def is_large_batch(items: int) -> bool:
    return items > 32
