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


FUNDAMENTAL_KEYS = ("marketCap", "trailingPE", "priceToBook", "returnOnEquity", "debtToEquity", "trailingEps")


def _fallback_price(tk) -> tuple[Optional[float], Optional[str]]:
    """Price from fast_info, then from recent daily history (Yahoo's chart endpoint,
    which usually still answers when the quote/summary endpoint is limited)."""
    try:
        fi = tk.fast_info
        v = _num(getattr(fi, "last_price", None))
        if v and v > 0:
            return v, "fast_info"
    except Exception:  # noqa: BLE001
        pass
    try:
        h = tk.history(period="5d", auto_adjust=False)
        closes = h["Close"].dropna()
        if len(closes):
            return float(closes.iloc[-1]), "last close"
    except Exception:  # noqa: BLE001
        pass
    return None, None


def fetch_yahoo(tickers: list[str]) -> tuple[list[ConstituentFundamentals], dict[str, float], dict[str, str]]:
    """Returns (fundamentals, prices, notes). Problems are reported, never faked."""
    import yfinance as yf

    cons, prices, notes = [], {}, {}
    for t in tickers:
        msgs = []
        try:
            tk = yf.Ticker(t)
            try:
                info = tk.info or {}
            except Exception as e:  # noqa: BLE001
                info, _ = {}, msgs.append(f"summary request failed ({e})")
            if info.get("quoteType") not in (None, "EQUITY"):
                notes[t] = f"not an equity on Yahoo (quoteType={info.get('quoteType')!r})"
                continue
            have = [k for k in FUNDAMENTAL_KEYS if info.get(k) is not None]
            if not have:
                msgs.append(f"Yahoo returned no fundamentals ({len(info)} fields; possibly rate-limited)")
            try:
                inc, bal = tk.quarterly_income_stmt, tk.quarterly_balance_sheet
            except Exception:  # noqa: BLE001 - statements are optional
                inc = bal = None
            c = normalize_yahoo(t, info, inc, bal)
            p = yahoo_price(info)
            if not p:
                p, how = _fallback_price(tk)
                if p:
                    msgs.append(f"price from {how}")
            if p:
                prices[t] = p
                if c.market_currency is None:
                    try:
                        c.market_currency = getattr(tk.fast_info, "currency", None)
                    except Exception:  # noqa: BLE001
                        pass
            else:
                msgs.append("no current price")
            cons.append(c)
        except Exception as e:  # noqa: BLE001 - network / Yahoo errors shown to the user
            msgs.append(f"Yahoo request failed: {e}")
        if msgs:
            notes[t] = "; ".join(msgs)
    return cons, prices, notes
