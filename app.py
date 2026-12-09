"""Custom Portfolio — Portfolio-Level Fundamental Analysis.

Run:  streamlit run app.py
"""
from __future__ import annotations

import os

import pandas as pd
import streamlit as st

from dashboard.fundamentals_view import render_constituents
from dashboard.history_view import render_history
from dashboard.portfolio_fundamentals import render_portfolio_fundamentals
from data.sample_data import demo_constituents, demo_holdings
from portfolio.fundamentals_aggregator import analyze_portfolio, constituent_rows
from portfolio.fundamentals_models import Holding, WeightBasis
from portfolio.fundamentals_validation import FundamentalsConfig
from portfolio.weights import WeightError

st.set_page_config(page_title="Custom Portfolio Fundamentals", layout="wide")
st.title("Custom Portfolio · Fundamental Analysis")
st.caption(
    "A user-built ETF-like basket, not a legally issued ETF. Portfolio figures are "
    "look-through aggregates of the holdings, not averages of company ratios."
)

from data.holdings_store import (
    HoldingsFileError, allocation_detail, allocation_ok, allocation_total, clean_allocation,
    load_portfolio, portfolio_to_csv, save_portfolio, scale_to_100,
)

# The portfolio lives in session state so it survives reruns; portfolio.csv is the saved copy.
if "alloc_df" not in st.session_state:
    try:
        st.session_state.total, st.session_state.alloc_df = load_portfolio()
    except HoldingsFileError as e:
        st.warning(f"portfolio.csv could not be read ({e}); using the example portfolio.")
        st.session_state.total, st.session_state.alloc_df = load_portfolio(b"Ticker,Amount\nAAPL,10000\n")
    st.session_state.editor_version = 0

SOURCES = ["Yahoo Finance (live)", "Finnhub (live)", "Demo (synthetic)"]


def _secret(name: str):
    """Read a key from Streamlit secrets (Manage app -> Settings -> Secrets) without failing locally."""
    try:
        return st.secrets.get(name)
    except Exception:  # noqa: BLE001 - no secrets file when running locally
        return None


APP_FINNHUB_KEY = _secret("FINNHUB_API_KEY") or os.environ.get("FINNHUB_API_KEY")

with st.sidebar:
    st.header("Data")
    source = st.radio("Fundamentals source", SOURCES, key="source", index=1 if APP_FINNHUB_KEY else 0)
    api_key = None
    if source.startswith("Finnhub"):
        if APP_FINNHUB_KEY:
            api_key = APP_FINNHUB_KEY
            st.caption("Using this app's Finnhub key.")
        else:
            api_key = st.text_input("Finnhub API key", type="password")
    if source.startswith("Yahoo"):
        st.caption("Free, no key. Unofficial: fields can change and Yahoo may rate-limit.")
    if not source.startswith("Demo") and st.button("Refresh data"):
        st.cache_data.clear()
    threshold = st.slider("Minimum coverage to show a portfolio value", 0.5, 1.0, 0.80, 0.05)
    excl_fin = st.checkbox("Exclude financials from Debt-to-Equity", value=True)

cfg = FundamentalsConfig(coverage_threshold=threshold, exclude_financials_from_de=excl_fin)

constituents, holdings, errors = [], [], {}
total = None

if source.startswith("Demo"):
    basis_label = st.radio(
        "Weighting basis", ["Current Weights", "Target Weights"], horizontal=True, key="basis",
        help="Current = holding market value / total equity holdings market value (cash excluded). "
             "Target = target weights of the demo basket.",
    )
    basis = WeightBasis.CURRENT if basis_label.startswith("Current") else WeightBasis.TARGET
    st.info("Demo mode: fictional tickers and made-up numbers that exercise every edge case.")
    constituents, holdings = demo_constituents(), demo_holdings()
    with st.expander("Holdings"):
        st.dataframe(
            pd.DataFrame([{"Ticker": h.ticker, "Shares": h.shares, "Price": h.price,
                           "Target weight %": h.target_weight} for h in holdings]),
            hide_index=True,
        )
else:
    basis = WeightBasis.ALLOCATION
    st.subheader("Your portfolio")
    st.caption("Enter how much you invest in total and split it by percentage. "
               "Prices and fundamentals update automatically.")
    total = st.number_input("Total investment (USD)", min_value=0.0, step=1000.0,
                            value=float(st.session_state.total), format="%.2f")
    st.session_state.total = total
    edited = st.data_editor(
        st.session_state.alloc_df, num_rows="dynamic", hide_index=True,
        key=f"alloc_{st.session_state.editor_version}",
        column_config={
            "Ticker": st.column_config.TextColumn("Ticker", help="Stock symbol, e.g. AAPL"),
            "Allocation %": st.column_config.NumberColumn(
                "Allocation %", min_value=0.0, max_value=100.0, step=0.5, format="%.2f %%"),
        },
    )
    try:
        alloc = clean_allocation(edited)
    except HoldingsFileError as e:
        st.error(f"Portfolio table has a problem: {e}")
        st.stop()
    alloc_sum = allocation_total(alloc)
    sum_col, fix_col = st.columns([3, 1])
    if allocation_ok(alloc):
        sum_col.success(f"Allocations add up to 100% of ${total:,.2f}.")
    else:
        sum_col.error(f"Allocations add up to {alloc_sum:.2f}%, not 100%. "
                      f"{'Add' if alloc_sum < 100 else 'Remove'} {abs(100 - alloc_sum):.2f} points, "
                      "or scale them.")
        if fix_col.button("Scale to 100%"):
            st.session_state.alloc_df = scale_to_100(alloc)
            st.session_state.editor_version += 1
            st.rerun()

    with st.sidebar:
        st.header("Your portfolio")
        up = st.file_uploader("Load a portfolio CSV", type="csv",
                              help="Columns: Ticker, Amount (USD). Allocation % is worked out from the amounts.")
        if up is not None and st.session_state.get("loaded_upload") != up.file_id:
            try:
                st.session_state.total, st.session_state.alloc_df = load_portfolio(up.getvalue())
                st.session_state.loaded_upload = up.file_id
                st.session_state.editor_version += 1
                st.rerun()
            except HoldingsFileError as e:
                st.error(f"Could not load that file: {e}")
        st.download_button("Download portfolio CSV", portfolio_to_csv(total, alloc), "portfolio.csv", "text/csv")
        if st.button("Save as default (portfolio.csv)"):
            save_portfolio(total, alloc)
            st.success("Saved. On Streamlit Cloud this lasts until the app restarts; "
                       "commit portfolio.csv to GitHub to make it permanent.")

    if not allocation_ok(alloc) or alloc.empty or total <= 0:
        st.info("Fix the allocation above to see the portfolio fundamentals.")
        st.stop()

    tickers = tuple(alloc["Ticker"])

    if source.startswith("Yahoo"):
        from data.yahoo import fetch_yahoo

        @st.cache_data(ttl=300, show_spinner="Fetching from Yahoo Finance…")
        def fetch(tickers: tuple[str, ...]):
            cons, prices, errs = fetch_yahoo(list(tickers))
            return cons, errs, prices

        constituents, errors, prices = fetch(tickers)
    else:
        if not api_key:
            st.warning("Enter a Finnhub API key in the sidebar.")
            st.stop()
        from data.fundamentals import FinnhubError, fetch_finnhub

        @st.cache_data(ttl=300, show_spinner="Fetching from Finnhub…")
        def fetch_fh(tickers: tuple[str, ...], key: str):
            return fetch_finnhub(list(tickers), key)

        try:
            constituents, errors, prices = fetch_fh(tickers, api_key)
        except FinnhubError as e:
            st.error(str(e))
            st.stop()

    if errors:
        st.warning("Data notes: " + " · ".join(f"{t}: {e}" for t, e in errors.items()))

    detail = allocation_detail(total, alloc, prices)
    st.dataframe(
        detail, hide_index=True, width="stretch",
        column_config={
            "Allocation %": st.column_config.NumberColumn(format="%.2f %%"),
            "Amount": st.column_config.NumberColumn("Amount (USD)", format="dollar"),
            "Price": st.column_config.NumberColumn("Price (USD)", format="dollar"),
            "Shares": st.column_config.NumberColumn("Shares at this price", format="%.4f"),
        },
    )
    holdings = [
        Holding(row["Ticker"],
                shares=float(row["Shares"]) if pd.notna(row["Shares"]) else 0.0,
                price=float(row["Price"]) if pd.notna(row["Price"]) else None,
                target_weight=float(row["Allocation %"]))
        for _, row in detail.iterrows()
    ]

try:
    results = analyze_portfolio(constituents, holdings, basis, cfg)
    rows = constituent_rows(constituents, holdings, basis, cfg)
except WeightError as e:
    st.error(f"Cannot compute weights: {e}")
    st.stop()

render_portfolio_fundamentals(results)
e1k = results["earnings_per_1000"].value
if total and e1k is not None:
    st.info(f"For your ${total:,.0f}: about ${total / 1000 * e1k:,.0f} of the companies' annual (TTM) "
            "earnings is attributable to you.")
render_constituents(rows)
render_history()
