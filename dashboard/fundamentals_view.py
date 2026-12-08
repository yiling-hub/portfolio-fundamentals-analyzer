"""Constituent-level (company) ratios and coverage table (Streamlit)."""
from __future__ import annotations

import pandas as pd
import streamlit as st


def _fmt(v, kind):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "—"
    if kind == "x":
        return f"{v:,.1f}x"
    if kind == "%":
        return f"{v:.1%}"
    if kind == "num":
        return f"{v:,.2f}"
    return str(v)


def constituents_frame(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Ticker": [r["ticker"] for r in rows],
            "Weight": [_fmt(r["weight"], "%") for r in rows],
            "P/E": [_fmt(r["pe"], "x") for r in rows],
            "P/B": [_fmt(r["pb"], "x") for r in rows],
            "ROE": [_fmt(r["roe"], "%") for r in rows],
            "EPS (TTM)": [_fmt(r["eps"], "num") for r in rows],
            "D/E": [_fmt(r["de"], "x") + (" (fin.)" if r["financial"] else "") for r in rows],
            "Fundamental Data Date": [r["period_end"].isoformat() if r["period_end"] else "—" for r in rows],
            "Status": [r["status"] for r in rows],
            "Notes": [r["notes"] for r in rows],
        }
    )


def render_constituents(rows: list[dict]) -> None:
    st.subheader("Constituents Breakdown (company-level ratios)")
    st.caption(
        "These are each company's own ratios. They are not averaged into the portfolio "
        "figures above. '—' means not provided or not meaningful (e.g. P/E with negative earnings)."
    )
    st.dataframe(constituents_frame(rows), hide_index=True, width="stretch")
