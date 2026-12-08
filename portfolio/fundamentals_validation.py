"""Data-quality checks and derivation of per-constituent unitless inputs.

Rules (in priority order) for each input:

* E/P: raw net income / market cap  ->  1 / vendor P/E  ->  vendor ROE x B/M
* B/M: raw book equity / market cap ->  1 / vendor P/B
* D/M: raw total debt / market cap  ->  vendor D/E x B/M

Raw amounts are only used when the statement currency equals the market-cap currency
(this catches ADRs such as TSM, where the price is in USD and the statements are in TWD).
Vendor ratios are unitless and are assumed to be computed consistently by the vendor.
Nothing is ever silently substituted: every choice is recorded in DerivedInputs.notes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from .fundamentals_models import ConstituentFundamentals, DerivedInputs

DEFAULT_FINANCIAL_SECTORS = frozenset(
    {"financials", "financial services", "banking", "banks", "insurance", "capital markets"}
)


@dataclass
class FundamentalsConfig:
    coverage_threshold: float = 0.80       # below this, no portfolio number is shown
    max_period_lag_days: int = 200         # vs the most recent reporting period in the basket
    exclude_financials_from_de: bool = True
    financial_sectors: frozenset = field(default_factory=lambda: DEFAULT_FINANCIAL_SECTORS)
    pe_outlier_abs: float = 1000.0
    pb_outlier: float = 100.0


def is_financial(c: ConstituentFundamentals, cfg: FundamentalsConfig) -> bool:
    if c.is_financial:
        return True
    return bool(c.sector) and c.sector.strip().lower() in cfg.financial_sectors


def _pos(x: Optional[float]) -> bool:
    return x is not None and x > 0


def raw_amounts_usable(c: ConstituentFundamentals) -> tuple[bool, Optional[str]]:
    if not _pos(c.market_cap):
        return False, None
    if c.report_currency is None or c.market_currency is None:
        return False, "statement or market currency unknown; raw amounts not used"
    if c.report_currency.upper() != c.market_currency.upper():
        return False, (
            f"statements in {c.report_currency} but market cap in {c.market_currency}; "
            "raw amounts not used, vendor ratios used instead"
        )
    return True, None


def latest_period(constituents: list[ConstituentFundamentals]) -> Optional[date]:
    periods = [c.period_end for c in constituents if c.period_end is not None]
    return max(periods) if periods else None


def period_exclusion(
    c: ConstituentFundamentals, reference: Optional[date], cfg: FundamentalsConfig
) -> Optional[str]:
    if c.period_end is None:
        return "missing reporting period"
    if reference is not None and (reference - c.period_end).days > cfg.max_period_lag_days:
        return (
            f"reporting period {c.period_end.isoformat()} is more than "
            f"{cfg.max_period_lag_days} days older than the latest in the basket "
            f"({reference.isoformat()})"
        )
    return None


def derive_inputs(
    c: ConstituentFundamentals, reference: Optional[date], cfg: FundamentalsConfig
) -> tuple[DerivedInputs, Optional[str]]:
    """Return derived inputs and, if the whole constituent must be excluded, the reason."""
    d = DerivedInputs(ticker=c.ticker)

    reason = period_exclusion(c, reference, cfg)
    if reason:
        return d, reason

    raw_ok, raw_note = raw_amounts_usable(c)
    has_raw_any = any(v is not None for v in (c.net_income_ttm, c.book_equity, c.total_debt))
    if raw_note and has_raw_any:
        d.notes.append(raw_note)

    # Book-to-market first: E/P and D/M may fall back on it.
    if raw_ok and c.book_equity is not None:
        d.book_to_market, d.bm_method = c.book_equity / c.market_cap, "book equity / market cap"
    elif c.pb is not None and c.pb != 0:
        d.book_to_market, d.bm_method = 1.0 / c.pb, "1 / vendor P/B"

    if raw_ok and c.net_income_ttm is not None:
        d.earnings_yield, d.ey_method = c.net_income_ttm / c.market_cap, "net income / market cap"
    elif c.pe_ttm is not None and c.pe_ttm != 0:
        d.earnings_yield, d.ey_method = 1.0 / c.pe_ttm, "1 / vendor P/E"
    elif c.roe is not None and d.book_to_market is not None:
        d.earnings_yield, d.ey_method = c.roe * d.book_to_market, "vendor ROE x B/M"

    if raw_ok and c.total_debt is not None:
        d.debt_to_market, d.dm_method = c.total_debt / c.market_cap, "total debt / market cap"
    elif c.debt_to_equity is not None and d.book_to_market is not None:
        d.debt_to_market, d.dm_method = c.debt_to_equity * d.book_to_market, "vendor D/E x B/M"

    methods = {m for m in (d.ey_method, d.bm_method, d.dm_method) if m}
    if any("vendor" in m for m in methods) and any("vendor" not in m for m in methods):
        d.notes.append("mixes raw amounts and vendor ratios; check that both use the same period")

    if d.book_to_market is not None and d.book_to_market <= 0:
        d.notes.append("non-positive book equity (kept in aggregate; company P/B not meaningful)")
    if d.earnings_yield is not None and d.earnings_yield < 0:
        d.notes.append("negative earnings (kept in aggregate; company P/E not meaningful)")
    if c.pe_ttm is not None and abs(c.pe_ttm) > cfg.pe_outlier_abs:
        d.notes.append(f"P/E {c.pe_ttm:,.0f} looks like an outlier")
    if c.pb is not None and c.pb > cfg.pb_outlier:
        d.notes.append(f"P/B {c.pb:,.0f} looks like an outlier")

    return d, None
