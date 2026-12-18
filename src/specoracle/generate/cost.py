from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class TokenPricing:
    input_usd_per_million: Decimal
    output_usd_per_million: Decimal

    def __post_init__(self) -> None:
        for value in (self.input_usd_per_million, self.output_usd_per_million):
            if type(value) is not Decimal:
                raise TypeError("token prices must be Decimal values")
            if not value.is_finite() or value < 0:
                raise ValueError("token prices must be finite and nonnegative")


@dataclass(frozen=True)
class UsageMetrics:
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: Decimal | None
    latency_seconds: float
    cache_hit: bool = False


def estimate_cost(
    input_tokens: int | None,
    output_tokens: int | None,
    pricing: TokenPricing | None = None,
) -> Decimal | None:
    """Estimate token cost, returning None when usage or pricing is unavailable."""
    for count in (input_tokens, output_tokens):
        if count is not None and (type(count) is not int or count < 0):
            raise ValueError("token counts must be nonnegative integers or None")
    if pricing is not None and type(pricing) is not TokenPricing:
        raise TypeError("pricing must be TokenPricing or None")
    if input_tokens is None or output_tokens is None or pricing is None:
        return None
    million = Decimal(1_000_000)
    return (
        Decimal(input_tokens) * pricing.input_usd_per_million
        + Decimal(output_tokens) * pricing.output_usd_per_million
    ) / million
