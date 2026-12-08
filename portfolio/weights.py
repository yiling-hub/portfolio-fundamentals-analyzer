"""Portfolio weights. Current and target weights are kept strictly separate."""
from __future__ import annotations

from .fundamentals_models import Holding, WeightBasis


class WeightError(ValueError):
    pass


def current_weights(holdings: list[Holding]) -> dict[str, float]:
    """w_i = holding market value / total equity holdings market value (cash excluded)."""
    values: dict[str, float] = {}
    for h in holdings:
        if h.price is None or h.price <= 0:
            raise WeightError(f"{h.ticker}: no valid price, cannot compute current weight")
        if h.shares < 0:
            raise WeightError(f"{h.ticker}: short positions are not supported")
        values[h.ticker] = values.get(h.ticker, 0.0) + h.market_value
    total = sum(values.values())
    if total <= 0:
        raise WeightError("Total equity holdings market value is zero")
    return {t: v / total for t, v in values.items()}


def target_weights(holdings: list[Holding]) -> dict[str, float]:
    """User-defined target weights, normalized to sum to 1 (accepts 0.25 or 25)."""
    raw: dict[str, float] = {}
    for h in holdings:
        if h.target_weight is None:
            raise WeightError(f"{h.ticker}: no target weight set")
        if h.target_weight < 0:
            raise WeightError(f"{h.ticker}: negative target weight")
        raw[h.ticker] = raw.get(h.ticker, 0.0) + h.target_weight
    total = sum(raw.values())
    if total <= 0:
        raise WeightError("Target weights sum to zero")
    return {t: v / total for t, v in raw.items()}


def weights_for(holdings: list[Holding], basis: WeightBasis) -> dict[str, float]:
    return current_weights(holdings) if basis is WeightBasis.CURRENT else target_weights(holdings)
