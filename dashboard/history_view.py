"""History charts of the tracked portfolio (portfolio.csv), from the daily snapshots."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from portfolio.tracking import load_history

PORTFOLIO_METRICS = {
    "Portfolio P/E": ("pe", 1.0),
    "Portfolio P/B": ("pb", 1.0),
    "Portfolio ROE (%)": ("roe", 100.0),
    "Portfolio Debt-to-Equity": ("de", 1.0),
    "Earnings per $1,000 invested": ("earnings_per_1000", 1.0),
}
HOLDING_METRICS = {"Price (USD)": ("price", 1.0), "P/E": ("pe", 1.0), "P/B": ("pb", 1.0), "ROE (%)": ("roe", 100.0)}


def render_history(ph: pd.DataFrame | None = None, ch: pd.DataFrame | None = None) -> None:
    st.subheader("Tracking history")
    if ph is None or ch is None:
        ph, ch = load_history()
    if ph.empty:
        st.info("No snapshots yet. A scheduled job records the tracked portfolio (portfolio.csv on "
                "GitHub) every weekday after the US close; the chart appears from the first snapshot.")
        return

    ph = ph.sort_values("date")
    first, last = ph["date"].iloc[0].date(), ph["date"].iloc[-1].date()
    st.caption(f"Tracked portfolio: portfolio.csv on GitHub · {len(ph)} daily snapshot(s) "
               f"from {first} to {last} · source {ph['source'].iloc[-1]}")
    baskets = ph["portfolio"].nunique()
    if baskets > 1:
        changes = ph.loc[ph["portfolio"] != ph["portfolio"].shift(), "date"].iloc[1:]
        st.warning("The tracked portfolio changed on " + ", ".join(str(d.date()) for d in changes)
                   + ". Values before and after a change describe different baskets.")

    label = st.selectbox("Portfolio metric", list(PORTFOLIO_METRICS))
    col, mult = PORTFOLIO_METRICS[label]
    series = (ph.set_index("date")[col] * mult).rename(label)
    st.line_chart(series, height=280)
    if len(ph) == 1:
        st.caption("Only one snapshot so far: the line grows by one point each trading day.")

    if not ch.empty:
        hlabel = st.selectbox("Compare holdings by", list(HOLDING_METRICS))
        hcol, hmult = HOLDING_METRICS[hlabel]
        wide = ch.pivot_table(index="date", columns="ticker", values=hcol, aggfunc="last") * hmult
        st.line_chart(wide, height=280)
