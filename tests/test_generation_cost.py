from decimal import Decimal

import pytest

from src.specoracle.generate.cost import TokenPricing, UsageMetrics, estimate_cost


def test_estimate_cost_uses_per_million_decimal_rates():
    pricing = TokenPricing(Decimal("2"), Decimal("4"))
    assert estimate_cost(500_000, 250_000, pricing) == Decimal("2")


@pytest.mark.parametrize("counts", [(None, 2), (2, None)])
def test_estimate_cost_is_unknown_when_usage_is_missing(counts):
    assert estimate_cost(*counts, TokenPricing(Decimal("1"), Decimal("1"))) is None


def test_estimate_cost_is_unknown_when_pricing_is_missing():
    assert estimate_cost(1, 2) is None


@pytest.mark.parametrize("rate", [Decimal("-1"), Decimal("NaN"), Decimal("Infinity")])
def test_pricing_rejects_invalid_rates(rate):
    with pytest.raises(ValueError):
        TokenPricing(rate, Decimal("0"))


def test_pricing_rejects_non_decimal_rates():
    with pytest.raises(TypeError):
        TokenPricing(1, Decimal("0"))


@pytest.mark.parametrize("count", [-1, True, 1.5])
def test_estimate_cost_rejects_invalid_counts(count):
    with pytest.raises(ValueError):
        estimate_cost(count, 0, TokenPricing(Decimal("0"), Decimal("0")))


def test_usage_metrics_fields_and_defaults():
    metrics = UsageMetrics(1, 2, Decimal("0.01"), 0.5)
    assert metrics.cache_hit is False
