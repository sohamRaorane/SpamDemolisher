"""Hand-labeled batch_size_threshold reference implementation."""


def is_large_batch(items: int) -> bool:
    return items >= 32
