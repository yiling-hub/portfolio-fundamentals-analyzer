"""Print what yfinance returns and how it maps, to check the fields before trusting the numbers.

Usage:  python inspect_yahoo.py AAPL JPM TSM
"""
import sys

import yfinance as yf

from data.yahoo import normalize_yahoo, yahoo_price

KEYS = ["quoteType", "currency", "financialCurrency", "sector", "marketCap", "trailingPE", "priceToBook",
        "returnOnEquity", "debtToEquity", "trailingEps", "mostRecentQuarter", "currentPrice"]

for t in sys.argv[1:] or ["AAPL"]:
    tk = yf.Ticker(t)
    info = tk.info or {}
    print(f"\n===== {t} =====")
    for k in KEYS:
        print(f"  {k:20s} {info.get(k)!r}")
    inc, bal = tk.quarterly_income_stmt, tk.quarterly_balance_sheet
    for name, df, rows in (("income", inc, ["Net Income"]), ("balance", bal, ["Stockholders Equity", "Total Debt"])):
        for r in rows:
            print(f"  {name}:{r:22s}", None if df is None or r not in df.index else df.loc[r].head(5).to_dict())
    print("price:", yahoo_price(info))
    print("normalized:", normalize_yahoo(t, info, inc, bal))
