from impl import discount_rate


def test_small_order() -> None:
    assert discount_rate(2000) is False


def test_large_order() -> None:
    assert discount_rate(9000) is True
