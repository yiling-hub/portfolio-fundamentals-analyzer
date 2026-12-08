"""Yahoo Finance (yfinance) fundamentals and prices. Free, no API key.

yfinance is an unofficial scraper of Yahoo's website: fields can change or go missing
without notice, and Yahoo may rate-limit. Every field is optional here and nothing is
filled in when Yahoo does not return it.

Units, as yfinance returns them (check with `python inspect_yahoo.py AAPL JPM TSM`):
* info["returnOnEquity"] is a decimal (1.50 = 150%)
* info["debtToEquity"] is a percentage (150.0 = 1.5x)
* info["mostRecentQuarter"] is a Unix timestamp
* info["financialCurrency"] is the statements' currency, info["currency"] the price's
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional

import pandas as pd

from portfolio.fundamentals_models import ConstituentFundamentals

YAHOO_FINANCIAL_SECTORS = {"financial services", "financials"}


def _num(v: Any) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(f) else f


def _row(df: Optional[pd.DataFrame], names: tuple[str, ...]) -> Optional[pd.Series]:
    if df is None or df.empty:
        return None
    for n in names:
        if n in df.index:
            return df.loc[n]
    return None


def _ttm_net_income(income_q: Optional[pd.DataFrame]) -> tuple[Optional[float], Optional[date]]:
    """Sum of the four most recent quarters. Fewer than four valid quarters -> None."""
    s = _row(income_q, ("Net Income", "Net Income Common Stockholders"))
    if s is None:
        return None, None
    s = s.dropna().sort_index(ascending=False)
    if len(s) < 4:
        return None, None
    return float(s.iloc[:4].sum()), pd.Timestamp(s.index[0]).date()


def _latest(balance_q: Optional[pd.DataFrame], names: tuple[str, ...]) -> tuple[Optional[float], Optional[date]]:
    s = _row(balance_q, names)
    if s is None:
        return None, None
    s = s.dropna().sort_index(ascending=False)
    if s.empty:
        return None, None
    return float(s.iloc[0]), pd.Timestamp(s.index[0]).date()


def normalize_yahoo(
    ticker: str,
    info: dict[str, Any],
    income_q: Optional[pd.DataFrame] = None,
    balance_q: Optional[pd.DataFrame] = None,
    fetched_at: Optional[datetime] = None,
) -> ConstituentFundamentals:
    info = info or {}
    ni, ni_period = _ttm_net_income(income_q)
    equity, eq_period = _latest(balance_q, ("Stockholders Equity", "Common Stock Equity"))
    debt, _ = _latest(balance_q, ("Total Debt",))

    period = None
    mrq = _num(info.get("mostRecentQuarter"))
    if mrq:
        period = datetime.fromtimestamp(mrq, tz=timezone.utc).date()
    period = period or eq_period or ni_period
    # Raw amounts from a different period than the one reported would mix periods.
    if ni_period and period and ni_period != period:
        ni = None
    if eq_period and period and eq_period != period:
        equity = debt = None

    de_pct = _num(info.get("debtToEquity"))
    sector = info.get("sector")
    return ConstituentFundamentals(
        ticker=ticker.upper(),
        market_cap=_num(info.get("marketCap")),
        net_income_ttm=ni,
        book_equity=equity,
        total_debt=debt,
        pe_ttm=_num(info.get("trailingPE")),
        pb=_num(info.get("priceToBook")),
        roe=_num(info.get("returnOnEquity")),
        debt_to_equity=None if de_pct is None else de_pct / 100.0,
        eps_ttm=_num(info.get("trailingEps")),
        period_end=period,
        period_basis="TTM",
        report_currency=info.get("financialCurrency"),
        market_currency=info.get("currency"),
        sector=sector,
        is_financial=bool(sector) and sector.strip().lower() in YAHOO_FINANCIAL_SECTORS,
        source="Yahoo Finance",
        updated_at=fetched_at or datetime.now(timezone.utc),
    )


def yahoo_price(info: dict[str, Any]) -> Optional[float]:
    for k in ("currentPrice", "regularMarketPrice", "previousClose"):
        v = _num(info.get(k))
        if v and v > 0:
            return v
    return None


def fetch_yahoo(tickers: list[str]) -> tuple[list[ConstituentFundamentals], dict[str, float], dict[str, str]]:
    """Returns (fundamentals, prices, errors). Failures are reported, never faked."""
    import yfinance as yf

    cons, prices, errors = [], {}, {}
    for t in tickers:
        try:
            tk = yf.Ticker(t)
            info = tk.info or {}
            if not info or info.get("quoteType") not in (None, "EQUITY"):
                errors[t] = f"not an equity on Yahoo (quoteType={info.get('quoteType')!r})"
                continue
            try:
                inc, bal = tk.quarterly_income_stmt, tk.quarterly_balance_sheet
            except Exception:  # noqa: BLE001 - statements are optional
                inc = bal = None
            cons.append(normalize_yahoo(t, info, inc, bal))
            p = yahoo_price(info)
            if p:
                prices[t] = p
            else:
                errors[t] = "no current price"
        except Exception as e:  # noqa: BLE001 - network / Yahoo errors shown to the user
            errors[t] = f"Yahoo request failed: {e}"
    return cons, prices, errors
