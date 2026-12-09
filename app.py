"""Custom Portfolio — Portfolio-Level Fundamental Analysis.

Run:  streamlit run app.py
"""
from __future__ import annotations

import os

import pandas as pd
import streamlit as st

from dashboard.fundamentals_view import render_constituents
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

from data.holdings_store import HoldingsFileError, holdings_to_csv, load_holdings, save_holdings

# Holdings are kept in session state so they survive reruns; portfolio.csv is the saved copy.
if "holdings_df" not in st.session_state:
    try:
        st.session_state.holdings_df = load_holdings()
    except HoldingsFileError as e:
        st.warning(f"portfolio.csv could not be read ({e}); using the example holdings.")
        st.session_state.holdings_df = load_holdings(b"Ticker,Shares\nAAPL,1\n")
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

basis_label = st.radio(
    "Weighting basis", ["Current Weights", "Target Weights"], horizontal=True, key="basis",
    help="Current = holding market value / total equity holdings market value (cash excluded). "
         "Target = weights set in the Portfolio Builder.",
)
basis = WeightBasis.CURRENT if basis_label.startswith("Current") else WeightBasis.TARGET

constituents, holdings, errors = [], [], {}

if source.startswith("Demo"):
    st.info("Demo mode: fictional tickers and made-up numbers that exercise every edge case.")
    constituents, holdings = demo_constituents(), demo_holdings()
    with st.expander("Holdings"):
        st.dataframe(
            pd.DataFrame([{"Ticker": h.ticker, "Shares": h.shares, "Price": h.price,
                           "Target weight %": h.target_weight} for h in holdings]),
            hide_index=True,
        )
else:
    st.subheader("Holdings")
    st.caption("Market data refreshes automatically. Only edit this table when you buy or sell; "
               "then Save, or Download the CSV to keep a copy.")
    edited = st.data_editor(
        st.session_state.holdings_df, num_rows="dynamic", hide_index=True,
        key=f"holdings_{st.session_state.editor_version}",
    )
    with st.sidebar:
        st.header("Your holdings")
        up = st.file_uploader("Load a holdings CSV", type="csv",
                              help="Columns: Ticker, Shares, Target weight %")
        if up is not None and st.session_state.get("loaded_upload") != up.file_id:
            try:
                st.session_state.holdings_df = load_holdings(up.getvalue())
                st.session_state.loaded_upload = up.file_id
                st.session_state.editor_version += 1
                st.rerun()
            except HoldingsFileError as e:
                st.error(f"Could not load that file: {e}")
        try:
            csv_bytes = holdings_to_csv(edited)
            st.download_button("Download holdings CSV", csv_bytes, "portfolio.csv", "text/csv")
            if st.button("Save as default (portfolio.csv)"):
                save_holdings(edited)
                st.success("Saved. On Streamlit Cloud this lasts until the app restarts; "
                           "commit portfolio.csv to GitHub to make it permanent.")
        except HoldingsFileError as e:
            st.error(f"Holdings table has a problem: {e}")
    rows = edited.dropna(subset=["Ticker"])
    tickers = tuple(dict.fromkeys(str(t).strip().upper() for t in rows["Ticker"] if str(t).strip()))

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
        from data.fundamentals import FinnhubClient, FinnhubError, load_fundamentals

        @st.cache_data(ttl=300, show_spinner="Fetching from Finnhub…")
        def fetch_fh(tickers: tuple[str, ...], key: str):
            client = FinnhubClient(api_key=key)
            cons, errs = load_fundamentals(list(tickers), client)
            prices = {}
            for t in tickers:
                try:
                    prices[t] = client.quote(t)
                except Exception as e:  # noqa: BLE001 - shown to the user
                    try:  # fall back to Yahoo's price, which works from cloud servers
                        import yfinance as yf
                        p = float(yf.Ticker(t).fast_info.last_price)
                        if p > 0:
                            prices[t] = p
                            errs.setdefault(t, "price from Yahoo")
                            continue
                    except Exception:  # noqa: BLE001
                        pass
                    errs.setdefault(t, f"price: {e}")
            return cons, errs, prices

        try:
            constituents, errors, prices = fetch_fh(tickers, api_key)
        except FinnhubError as e:
            st.error(str(e))
            st.stop()

    for _, r in rows.iterrows():
        t = str(r["Ticker"]).strip().upper()
        if not t:
            continue
        holdings.append(Holding(t, shares=float(r["Shares"] or 0), price=prices.get(t),
                                target_weight=None if pd.isna(r["Target weight %"]) else float(r["Target weight %"])))
    if errors:
        st.warning("Data notes: " + " · ".join(f"{t}: {e}" for t, e in errors.items()))
    if basis is WeightBasis.CURRENT:
        unpriced = [h.ticker for h in holdings if not h.price]
        if unpriced and len(unpriced) < len(holdings):
            st.warning(f"No price for {', '.join(unpriced)}: left out of current weights.")
            holdings = [h for h in holdings if h.price]
    if prices:
        st.caption("Prices: " + " · ".join(f"{t} {p:,.2f}" for t, p in prices.items()))

try:
    results = analyze_portfolio(constituents, holdings, basis, cfg)
    rows = constituent_rows(constituents, holdings, basis, cfg)
except WeightError as e:
    st.error(f"Cannot compute {basis_label.lower()}: {e}")
    st.stop()

render_portfolio_fundamentals(results)
render_constituents(rows)
