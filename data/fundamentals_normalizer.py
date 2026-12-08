"""Map vendor (Finnhub) responses onto ConstituentFundamentals.

!! Field names and units below follow Finnhub's public documentation for
   /stock/metric?metric=all and /stock/profile2. They have NOT been checked against
   a live response from your account. Run `python inspect_finnhub.py AAPL JPM TSM`
   first and adjust FINNHUB_FIELD_MAP / units if anything differs.

Known unit conventions handled here:
* marketCapitalization is in millions (profile2 and metric)
* roeTTM / roeRfy are percentages (e.g. 150.3 -> 1.503)
* totalDebt/totalEquity* is a plain ratio (e.g. 1.87)
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional

from portfolio.fundamentals_models import ConstituentFundamentals

# internal field -> (candidate Finnhub metric keys in priority order, multiplier)
FINNHUB_FIELD_MAP: dict[str, tuple[tuple[str, ...], float]] = {
    "pe_ttm": (("peTTM", "peBasicExclExtraTTM", "peExclExtraTTM"), 1.0),
    "pb": (("pbQuarterly", "pb", "pbAnnual"), 1.0),
    "roe": (("roeTTM", "roeRfy"), 0.01),
    "debt_to_equity": (("totalDebt/totalEquityQuarterly", "totalDebt/totalEquityAnnual"), 1.0),
    "eps_ttm": (("epsTTM", "epsBasicExclExtraItemsTTM", "epsExclExtraItemsTTM"), 1.0),
    "market_cap": (("marketCapitalization",), 1e6),
}

# Finnhub `finnhubIndustry` values treated as financials
FINNHUB_FINANCIAL_INDUSTRIES = {"banking", "insurance", "financial services", "diversified financials"}


def _first(metric: dict[str, Any], keys: tuple[str, ...]) -> tuple[Optional[float], Optional[str]]:
    for k in keys:
        v = metric.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v), k
    return None, None


def _latest_period(series: dict[str, Any]) -> Optional[date]:
    """Most recent quarterly period in metric['series'] (used as the reporting date)."""
    q = (series or {}).get("quarterly") or {}
    best: Optional[date] = None
    for key in ("eps", "roeTTM", "pb", "bookValue"):
        for point in q.get(key) or []:
            try:
                d = date.fromisoformat(str(point.get("period"))[:10])
            except ValueError:
                continue
            best = d if best is None or d > best else best
        if best:
            return best
    return best


def normalize_finnhub(
    ticker: str,
    metric_response: dict[str, Any],
    profile_response: Optional[dict[str, Any]] = None,
    fetched_at: Optional[datetime] = None,
) -> tuple[ConstituentFundamentals, list[str]]:
    """Return normalized fundamentals plus a list of mapping notes (which key was used)."""
    metric = (metric_response or {}).get("metric") or {}
    profile = profile_response or {}
    notes: list[str] = []
    values: dict[str, Optional[float]] = {}
    for field_name, (keys, mult) in FINNHUB_FIELD_MAP.items():
        v, used = _first(metric, keys)
        if v is None and field_name == "market_cap":
            v, used = _first(profile, keys)
        values[field_name] = None if v is None else v * mult
        notes.append(f"{field_name}: {used or 'not provided'}")

    industry = profile.get("finnhubIndustry")
    report_ccy = profile.get("estimateCurrency") or profile.get("currency")
    c = ConstituentFundamentals(
        ticker=ticker.upper(),
        market_cap=values["market_cap"],
        pe_ttm=values["pe_ttm"],
        pb=values["pb"],
        roe=values["roe"],
        debt_to_equity=values["debt_to_equity"],
        eps_ttm=values["eps_ttm"],
        period_end=_latest_period(metric_response.get("series") if metric_response else None),
        period_basis="TTM",
        # Finnhub's metric endpoint gives ratios, not raw statement amounts, so raw
        # net income / equity / debt are left None and the ratio path is used.
        report_currency=report_ccy,
        market_currency=profile.get("currency"),
        sector=industry,
        is_financial=bool(industry) and industry.strip().lower() in FINNHUB_FINANCIAL_INDUSTRIES,
        source="Finnhub",
        updated_at=fetched_at or datetime.now(timezone.utc),
    )
    return c, notes
