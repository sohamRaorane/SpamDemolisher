from impl import shipping_cost


def test_light_parcel() -> None:
    assert shipping_cost(2) is False


def test_heavy_parcel() -> None:
    assert shipping_cost(8) is True
