from datetime import date, datetime, timezone

import pandas as pd
import pytest

from data.yahoo import normalize_yahoo, yahoo_price
from portfolio.fundamentals_aggregator import calculate_portfolio_pe

Q = [pd.Timestamp(d) for d in ("2026-09-30", "2026-06-30", "2026-03-31", "2025-12-31", "2025-09-30")]
MRQ = datetime(2026, 9, 30, tzinfo=timezone.utc).timestamp()


def inc(vals):
    return pd.DataFrame([vals], index=["Net Income"], columns=Q[: len(vals)])


def bal(eq, debt):
    return pd.DataFrame([[eq], [debt]], index=["Stockholders Equity", "Total Debt"], columns=Q[:1])


INFO = {"marketCap": 1000.0, "trailingPE": 25.0, "priceToBook": 5.0, "returnOnEquity": 0.2,
        "debtToEquity": 150.0, "trailingEps": 6.1, "mostRecentQuarter": MRQ, "currency": "USD",
        "financialCurrency": "USD", "sector": "Technology", "currentPrice": 123.4}


def test_units_and_raw_amounts():
    c = normalize_yahoo("aapl", INFO, inc([10, 10, 10, 10, 99]), bal(200, 300))
    assert c.ticker == "AAPL" and c.debt_to_equity == pytest.approx(1.5) and c.roe == pytest.approx(0.2)
    assert c.net_income_ttm == 40 and c.book_equity == 200 and c.total_debt == 300
    assert c.period_end == date(2026, 9, 30) and not c.is_financial and c.source == "Yahoo Finance"
    assert calculate_portfolio_pe([c], {"AAPL": 1.0}).value == pytest.approx(25.0)  # 1000 / 40


def test_missing_quarters_not_filled():
    c = normalize_yahoo("X", INFO, inc([10, 10, 10]), None)
    assert c.net_income_ttm is None and c.book_equity is None
    empty = normalize_yahoo("Y", {})
    assert empty.pe_ttm is None and empty.market_cap is None and empty.period_end is None


def test_adr_and_financials():
    tsm = normalize_yahoo("TSM", {**INFO, "financialCurrency": "TWD"}, inc([10, 10, 10, 10]), bal(200, 30))
    r = calculate_portfolio_pe([tsm], {"TSM": 1.0})
    assert r.value == pytest.approx(25.0) and any("TWD" in w for w in r.warnings)
    jpm = normalize_yahoo("JPM", {**INFO, "sector": "Financial Services"})
    assert jpm.is_financial


def test_period_mismatch_drops_raw():
    old = pd.DataFrame([[10, 10, 10, 10]], index=["Net Income"], columns=Q[1:5])
    c = normalize_yahoo("Z", INFO, old, None)
    assert c.net_income_ttm is None and c.pe_ttm == 25.0


def test_price():
    assert yahoo_price(INFO) == 123.4 and yahoo_price({"regularMarketPrice": "nan"}) is None
