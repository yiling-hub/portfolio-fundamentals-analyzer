"""The user's portfolio: a total investment split across tickers by allocation %.

Saved as a small CSV of dollar amounts, the usual way a portfolio is written down:

    Ticker,Amount
    AAPL,3000
    MSFT,2500

On load, total investment = sum of amounts and each allocation % = amount / total.
A file with an "Allocation %" column instead of "Amount" is accepted too.
"""
from __future__ import annotations

import io
from pathlib import Path
from typing import Optional, Union

import pandas as pd

ALLOC_COLUMNS = ["Ticker", "Allocation %"]
DEFAULT_PATH = Path(__file__).resolve().parents[1] / "portfolio.csv"
DEFAULT_TOTAL = 10_000.0
SUM_TOLERANCE = 0.01  # percentage points

FALLBACK_TOTAL = 10_000.0
FALLBACK = pd.DataFrame(
    {"Ticker": ["AAPL", "MSFT", "NVDA", "JPM", "TSM"], "Allocation %": [30.0, 25.0, 20.0, 15.0, 10.0]}
)


class HoldingsFileError(ValueError):
    pass


def _rename(df: pd.DataFrame) -> pd.DataFrame:
    wanted = {"ticker": "Ticker", "amount": "Amount", "allocation %": "Allocation %", "allocation": "Allocation %"}
    return df.rename(columns={c: wanted[c.strip().lower()] for c in df.columns if c.strip().lower() in wanted})


def clean_allocation(df: pd.DataFrame) -> pd.DataFrame:
    """Validate an allocation table: tickers upper-cased, blank rows dropped, % numeric and >= 0."""
    df = _rename(df)
    if "Ticker" not in df.columns or "Allocation %" not in df.columns:
        raise HoldingsFileError("expected columns Ticker and Allocation %")
    df = df[ALLOC_COLUMNS].copy()
    df = df[df["Ticker"].notna()]
    df["Ticker"] = df["Ticker"].astype(str).str.strip().str.upper()
    df = df[~df["Ticker"].isin(["", "NAN", "NONE"])]
    df["Allocation %"] = pd.to_numeric(df["Allocation %"], errors="coerce")
    bad = df[df["Allocation %"].isna() | (df["Allocation %"] < 0)]
    if not bad.empty:
        raise HoldingsFileError(f"invalid allocation for: {', '.join(bad['Ticker'])}")
    dupes = df["Ticker"][df["Ticker"].duplicated()].unique()
    if len(dupes):
        raise HoldingsFileError(f"ticker listed twice: {', '.join(dupes)}")
    return df.reset_index(drop=True)


def allocation_total(df: pd.DataFrame) -> float:
    return float(pd.to_numeric(df["Allocation %"], errors="coerce").fillna(0).sum())


def allocation_ok(df: pd.DataFrame) -> bool:
    return abs(allocation_total(df) - 100.0) <= SUM_TOLERANCE


def scale_to_100(df: pd.DataFrame) -> pd.DataFrame:
    df = clean_allocation(df)
    s = allocation_total(df)
    if s <= 0:
        raise HoldingsFileError("allocations sum to zero")
    df["Allocation %"] = (df["Allocation %"] * 100.0 / s).round(4)
    return df


def load_portfolio(source: Union[str, Path, bytes, None] = None) -> tuple[float, pd.DataFrame]:
    """Return (total investment, allocation table) from a path or uploaded bytes.
    No default file -> built-in example."""
    if source is None:
        source = DEFAULT_PATH
        if not Path(source).exists():
            return FALLBACK_TOTAL, FALLBACK.copy()
    try:
        raw = _rename(pd.read_csv(io.BytesIO(source) if isinstance(source, bytes) else source))
    except Exception as e:  # noqa: BLE001
        raise HoldingsFileError(f"could not read CSV: {e}") from e
    if "Amount" in raw.columns:
        if "Ticker" not in raw.columns:
            raise HoldingsFileError("missing column Ticker")
        amounts = pd.to_numeric(raw["Amount"], errors="coerce")
        if amounts.isna().any() or (amounts < 0).any():
            raise HoldingsFileError("every Amount must be a number of 0 or more")
        total = float(amounts.sum())
        if total <= 0:
            raise HoldingsFileError("amounts sum to zero")
        df = pd.DataFrame({"Ticker": raw["Ticker"], "Allocation %": amounts * 100.0 / total})
        return total, clean_allocation(df)
    if "Allocation %" in raw.columns:
        return DEFAULT_TOTAL, clean_allocation(raw)
    raise HoldingsFileError("expected columns Ticker and Amount (or Ticker and Allocation %)")


def portfolio_to_csv(total: float, df: pd.DataFrame) -> bytes:
    df = clean_allocation(df)
    out = pd.DataFrame({"Ticker": df["Ticker"], "Amount": (df["Allocation %"] * total / 100.0).round(2)})
    return out.to_csv(index=False).encode("utf-8")


def save_portfolio(total: float, df: pd.DataFrame, path: Union[str, Path] = DEFAULT_PATH) -> None:
    Path(path).write_bytes(portfolio_to_csv(total, df))


def allocation_detail(total: float, df: pd.DataFrame, prices: dict[str, float]) -> pd.DataFrame:
    """Amount and implied (fractional) shares per ticker at current prices."""
    df = clean_allocation(df)
    rows = []
    for _, r in df.iterrows():
        amount = total * r["Allocation %"] / 100.0
        price: Optional[float] = prices.get(r["Ticker"])
        rows.append({
            "Ticker": r["Ticker"],
            "Allocation %": r["Allocation %"],
            "Amount": amount,
            "Price": price,
            "Shares": (amount / price) if price else None,
        })
    return pd.DataFrame(rows)
