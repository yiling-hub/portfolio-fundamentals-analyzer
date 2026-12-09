"""Provider-facing fetch + on-disk cache for constituent fundamentals and prices."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import requests

from portfolio.fundamentals_models import ConstituentFundamentals

from .fundamentals_normalizer import normalize_finnhub

FINNHUB_BASE = "https://finnhub.io/api/v1"
CACHE_DIR = Path(os.environ.get("FUNDAMENTALS_CACHE_DIR", ".cache/fundamentals"))
CACHE_TTL_SECONDS = 12 * 3600


class FinnhubError(RuntimeError):
    pass


class FinnhubClient:
    def __init__(self, api_key: Optional[str] = None, cache_dir: Path = CACHE_DIR, ttl: int = CACHE_TTL_SECONDS):
        self.api_key = api_key or os.environ.get("FINNHUB_API_KEY")
        if not self.api_key:
            raise FinnhubError("Set FINNHUB_API_KEY or pass api_key")
        self.cache_dir = Path(cache_dir)
        self.ttl = ttl

    # --- raw calls ---------------------------------------------------------
    def _get(self, path: str, params: dict[str, Any], use_cache: bool = True) -> tuple[dict, datetime]:
        key = path.strip("/").replace("/", "_") + "_" + "_".join(f"{k}-{v}" for k, v in sorted(params.items()))
        cache_file = self.cache_dir / f"{key}.json"
        if use_cache and cache_file.exists() and time.time() - cache_file.stat().st_mtime < self.ttl:
            payload = json.loads(cache_file.read_text())
            return payload["data"], datetime.fromisoformat(payload["fetched_at"])
        r = requests.get(f"{FINNHUB_BASE}{path}", params={**params, "token": self.api_key}, timeout=20)
        if r.status_code == 403:
            raise FinnhubError(f"{path}: access denied (403); this endpoint may need a paid plan")
        if r.status_code == 429:
            raise FinnhubError(f"{path}: rate limited (429); try again shortly")
        r.raise_for_status()
        data = r.json()
        fetched = datetime.now(timezone.utc)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps({"fetched_at": fetched.isoformat(), "data": data}))
        return data, fetched

    def metric(self, ticker: str) -> tuple[dict, datetime]:
        return self._get("/stock/metric", {"symbol": ticker.upper(), "metric": "all"})

    def profile(self, ticker: str) -> tuple[dict, datetime]:
        return self._get("/stock/profile2", {"symbol": ticker.upper()})

    def quote(self, ticker: str) -> float:
        data, _ = self._get("/quote", {"symbol": ticker.upper()}, use_cache=False)
        price = data.get("c")
        if not price:
            raise FinnhubError(f"{ticker}: no current price returned")
        return float(price)

    # --- normalized --------------------------------------------------------
    def fundamentals(self, ticker: str) -> tuple[ConstituentFundamentals, list[str]]:
        m, fetched = self.metric(ticker)
        if not m or not m.get("metric"):
            raise FinnhubError(f"{ticker}: empty metric response (unknown ticker or no entitlement)")
        p, _ = self.profile(ticker)
        return normalize_finnhub(ticker, m, p, fetched)


def load_fundamentals(
    tickers: list[str], client: FinnhubClient
) -> tuple[list[ConstituentFundamentals], dict[str, str]]:
    """Fetch every ticker; failures are returned as {ticker: reason}, never faked."""
    out, errors = [], {}
    for t in tickers:
        try:
            c, _ = client.fundamentals(t)
            out.append(c)
        except (FinnhubError, requests.RequestException) as e:
            errors[t] = str(e)
    return out, errors


def fetch_finnhub(tickers: list[str], api_key: str) -> tuple[list[ConstituentFundamentals], dict[str, str], dict[str, float]]:
    """Fundamentals and prices from Finnhub. A price Finnhub cannot give falls back to
    Yahoo's quote (which works from cloud servers). Returns (fundamentals, notes, prices)."""
    client = FinnhubClient(api_key=api_key)
    cons, notes = load_fundamentals(list(tickers), client)
    prices: dict[str, float] = {}
    for t in tickers:
        try:
            prices[t] = client.quote(t)
        except Exception as e:  # noqa: BLE001 - reported, not hidden
            try:
                import yfinance as yf
                p = float(yf.Ticker(t).fast_info.last_price)
                if p > 0:
                    prices[t] = p
                    notes.setdefault(t, "price from Yahoo")
                    continue
            except Exception:  # noqa: BLE001
                pass
            notes.setdefault(t, f"price: {e}")
    return cons, notes, prices
