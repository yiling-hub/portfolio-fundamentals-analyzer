"""Load and save the user's holdings as a small CSV, so they are typed once, not every visit.

File format (header required):

    Ticker,Shares,Target weight %
    AAPL,20,25
"""
from __future__ import annotations

import io
from pathlib import Path
from typing import Union

import pandas as pd

COLUMNS = ["Ticker", "Shares", "Target weight %"]
DEFAULT_PATH = Path(__file__).resolve().parents[1] / "portfolio.csv"

FALLBACK = pd.DataFrame(
    {"Ticker": ["AAPL", "MSFT", "NVDA", "JPM", "TSM"], "Shares": [20.0, 8.0, 25.0, 10.0, 12.0],
     "Target weight %": [25.0, 25.0, 20.0, 15.0, 15.0]}
)


class HoldingsFileError(ValueError):
    pass


def clean_holdings(df: pd.DataFrame) -> pd.DataFrame:
    """Validate columns and types; drop blank rows; upper-case tickers."""
    # accept small header variations such as "ticker" or "Target Weight %"
    rename = {c: col for c in df.columns for col in COLUMNS if c.strip().lower() == col.lower()}
    df = df.rename(columns=rename)
    missing = [c for c in ("Ticker", "Shares") if c not in df.columns]
    if missing:
        raise HoldingsFileError(f"missing column(s): {', '.join(missing)}. Expected: {', '.join(COLUMNS)}")
    if "Target weight %" not in df.columns:
        df["Target weight %"] = None
    df = df[COLUMNS].copy()
    df = df[df["Ticker"].notna()]
    df["Ticker"] = df["Ticker"].astype(str).str.strip().str.upper()
    df = df[~df["Ticker"].isin(["", "NAN", "NONE"])]
    for col in ("Shares", "Target weight %"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    bad = df[df["Shares"].isna() | (df["Shares"] < 0)]
    if not bad.empty:
        raise HoldingsFileError(f"invalid share count for: {', '.join(bad['Ticker'])}")
    return df.reset_index(drop=True)


def load_holdings(source: Union[str, Path, bytes, None] = None) -> pd.DataFrame:
    """Read holdings from a path or uploaded bytes. Missing default file -> built-in example."""
    if source is None:
        source = DEFAULT_PATH
        if not Path(source).exists():
            return FALLBACK.copy()
    try:
        raw = pd.read_csv(io.BytesIO(source) if isinstance(source, bytes) else source)
    except Exception as e:  # noqa: BLE001
        raise HoldingsFileError(f"could not read CSV: {e}") from e
    return clean_holdings(raw)


def holdings_to_csv(df: pd.DataFrame) -> bytes:
    return clean_holdings(df).to_csv(index=False).encode("utf-8")


def save_holdings(df: pd.DataFrame, path: Union[str, Path] = DEFAULT_PATH) -> None:
    Path(path).write_bytes(holdings_to_csv(df))
