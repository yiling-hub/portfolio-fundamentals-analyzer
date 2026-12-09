"""Daily snapshots of the tracked portfolio, appended to CSV files so the history can be charted.

history/portfolio_history.csv     one row per day: portfolio-level metrics
history/constituent_history.csv   one row per day per holding: price and company ratios

A snapshot taken twice on the same day replaces the earlier one. Each row records the
portfolio it was computed for (tickers and allocation %), so a change of portfolio shows
up in the history instead of silently mixing two different baskets.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Optional, Union

import pandas as pd

from .fundamentals_models import MetricResult

HISTORY_DIR = Path(__file__).resolve().parents[1] / "history"
PORTFOLIO_FILE = HISTORY_DIR / "portfolio_history.csv"
CONSTITUENT_FILE = HISTORY_DIR / "constituent_history.csv"

PORTFOLIO_COLUMNS = ["date", "pe", "pb", "roe", "de", "earnings_per_1000",
                     "coverage_pe", "status_pe", "portfolio", "source"]
CONSTITUENT_COLUMNS = ["date", "ticker", "allocation_pct", "price", "pe", "pb", "roe", "de", "period_end"]


def portfolio_signature(alloc: pd.DataFrame) -> str:
    """'AAPL 30|MSFT 25|…' — identifies which basket a row belongs to."""
    return "|".join(f"{t} {p:g}" for t, p in zip(alloc["Ticker"], alloc["Allocation %"].round(2)))


def snapshot_rows(
    day: date,
    results: dict[str, MetricResult],
    constituent_table: list[dict],
    alloc: pd.DataFrame,
    prices: dict[str, float],
    source: str,
) -> tuple[dict, list[dict]]:
    def v(key: str) -> Optional[float]:
        return results[key].value

    prow = {
        "date": day.isoformat(),
        "pe": v("pe"), "pb": v("pb"), "roe": v("roe"), "de": v("de"),
        "earnings_per_1000": v("earnings_per_1000"),
        "coverage_pe": round(results["pe"].coverage_weight, 4),
        "status_pe": results["pe"].status.value,
        "portfolio": portfolio_signature(alloc),
        "source": source,
    }
    pct = dict(zip(alloc["Ticker"], alloc["Allocation %"]))
    crows = [{
        "date": day.isoformat(), "ticker": r["ticker"], "allocation_pct": pct.get(r["ticker"]),
        "price": prices.get(r["ticker"]), "pe": r["pe"], "pb": r["pb"], "roe": r["roe"], "de": r["de"],
        "period_end": r["period_end"].isoformat() if r["period_end"] else None,
    } for r in constituent_table]
    return prow, crows


def _upsert(path: Path, rows: list[dict], columns: list[str], day: str) -> pd.DataFrame:
    new = pd.DataFrame(rows, columns=columns)
    if path.exists():
        old = pd.read_csv(path)
        old = old[old["date"] != day]  # same-day rerun replaces the earlier snapshot
        new = pd.concat([old, new], ignore_index=True)
    new = new.sort_values([c for c in ("date", "ticker") if c in new.columns]).reset_index(drop=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    new.to_csv(path, index=False)
    return new


def append_snapshot(prow: dict, crows: list[dict], directory: Union[str, Path] = HISTORY_DIR) -> None:
    directory = Path(directory)
    _upsert(directory / PORTFOLIO_FILE.name, [prow], PORTFOLIO_COLUMNS, prow["date"])
    _upsert(directory / CONSTITUENT_FILE.name, crows, CONSTITUENT_COLUMNS, prow["date"])


def load_history(directory: Union[str, Path] = HISTORY_DIR) -> tuple[pd.DataFrame, pd.DataFrame]:
    directory = Path(directory)
    p, c = directory / PORTFOLIO_FILE.name, directory / CONSTITUENT_FILE.name
    ph = pd.read_csv(p, parse_dates=["date"]) if p.exists() else pd.DataFrame(columns=PORTFOLIO_COLUMNS)
    ch = pd.read_csv(c, parse_dates=["date"]) if c.exists() else pd.DataFrame(columns=CONSTITUENT_COLUMNS)
    return ph, ch
