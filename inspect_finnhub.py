"""Print the raw Finnhub responses and how they map, so the field map can be verified.

Usage:  FINNHUB_API_KEY=... python inspect_finnhub.py AAPL JPM TSM
"""
import json
import sys

from data.fundamentals import FinnhubClient
from data.fundamentals_normalizer import FINNHUB_FIELD_MAP, normalize_finnhub


def main(tickers):
    client = FinnhubClient()
    wanted = {k for keys, _ in FINNHUB_FIELD_MAP.values() for k in keys}
    for t in tickers:
        m, fetched = client.metric(t)
        p, _ = client.profile(t)
        metric = m.get("metric") or {}
        print(f"\n===== {t} =====")
        print("profile2:", json.dumps(p, indent=1))
        print("mapped metric keys present:")
        for k in sorted(wanted):
            print(f"  {k:35s} {metric.get(k)!r}")
        print("series.quarterly keys:", sorted(((m.get('series') or {}).get('quarterly') or {}).keys()))
        c, notes = normalize_finnhub(t, m, p, fetched)
        print("normalized:", c)
        print("mapping:", "; ".join(notes))


if __name__ == "__main__":
    main(sys.argv[1:] or ["AAPL"])
