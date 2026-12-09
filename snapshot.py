"""Take today's snapshot of the tracked portfolio (portfolio.csv) and append it to history/.

Run by the GitHub Actions workflow every weekday after the US market close, or by hand:

    FINNHUB_API_KEY=... python snapshot.py
"""
from __future__ import annotations

import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from data.holdings_store import allocation_ok, load_portfolio
from portfolio.fundamentals_aggregator import analyze_portfolio, constituent_rows
from portfolio.fundamentals_models import Holding, WeightBasis
from portfolio.tracking import append_snapshot, snapshot_rows


def main() -> int:
    total, alloc = load_portfolio()
    if not allocation_ok(alloc):
        print(f"portfolio.csv allocations do not add up to 100% ({alloc['Allocation %'].sum():.2f}%)")
        return 1
    tickers = list(alloc["Ticker"])

    key = os.environ.get("FINNHUB_API_KEY")
    if key:
        from data.fundamentals import fetch_finnhub
        cons, notes, prices = fetch_finnhub(tickers, key)
        source = "Finnhub"
    else:
        from data.yahoo import fetch_yahoo
        cons, prices, notes = fetch_yahoo(tickers)
        source = "Yahoo Finance"

    holdings = [Holding(t, price=prices.get(t), target_weight=float(p))
                for t, p in zip(alloc["Ticker"], alloc["Allocation %"])]
    results = analyze_portfolio(cons, holdings, WeightBasis.ALLOCATION)
    rows = constituent_rows(cons, holdings, WeightBasis.ALLOCATION)

    for t, n in notes.items():
        print(f"note {t}: {n}")
    if results["pe"].status.value == "unavailable":
        print("Not saved: too little data today (coverage below threshold). See the notes above.")
        return 1

    day = datetime.now(ZoneInfo("America/New_York")).date()
    prow, crows = snapshot_rows(day, results, rows, alloc, prices, source)
    append_snapshot(prow, crows)
    print(f"{day} snapshot saved: P/E {prow['pe']}, P/B {prow['pb']}, ROE {prow['roe']}, "
          f"coverage {prow['coverage_pe']:.0%} ({source})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
