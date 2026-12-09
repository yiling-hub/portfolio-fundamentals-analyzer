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


class _FakeTicker:
    def __init__(self, info, last=None, closes=None):
        self.info, self._last, self._closes = info, last, closes
        self.quarterly_income_stmt = self.quarterly_balance_sheet = None

    @property
    def fast_info(self):
        class F: pass
        f = F(); f.last_price = self._last; f.currency = "USD"
        return f

    def history(self, **kw):
        return pd.DataFrame({"Close": self._closes or []})


def _fake_yf(monkeypatch, mapping):
    import sys, types
    mod = types.ModuleType("yfinance")
    mod.Ticker = lambda t: mapping[t]
    monkeypatch.setitem(sys.modules, "yfinance", mod)


def test_fetch_price_fallbacks(monkeypatch):
    from data.yahoo import fetch_yahoo
    _fake_yf(monkeypatch, {
        "A": _FakeTicker(INFO),                                   # price in info
        "B": _FakeTicker({"trailingPE": 20.0}, last=50.0),        # fast_info
        "C": _FakeTicker({}, closes=[10.0, 11.0]),                # history, no fundamentals
        "D": _FakeTicker({}),                                     # nothing at all
    })
    cons, prices, notes = fetch_yahoo(["A", "B", "C", "D"])
    assert prices == {"A": 123.4, "B": 50.0, "C": 11.0}
    assert "fast_info" in notes["B"] and "last close" in notes["C"] and "no fundamentals" in notes["C"]
    assert "no current price" in notes["D"] and "A" not in notes
    assert len(cons) == 4
