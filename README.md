# Custom Portfolio · Portfolio-Level Fundamental Analysis

Look-through fundamentals for a user-built stock basket (a Custom Portfolio / ETF-like Basket, **not** a legally issued ETF): portfolio P/E, P/B, ROE and Debt-to-Equity, plus the look-through earnings attributable to every 1,000 invested.

```bash
pip install -r requirements.txt
streamlit run app.py                    # live data from Yahoo Finance by default (free, no API key)
python -m pytest -q                     # run the 40 tests
python inspect_yahoo.py AAPL JPM TSM    # check the fields Yahoo returns
FINNHUB_API_KEY=xxx python inspect_finnhub.py AAPL JPM TSM   # check Finnhub fields before using live data
```

## Your portfolio

Enter a **total investment** and split it across tickers by **allocation %** (must add up to 100%; a *Scale to 100%* button fixes a table that doesn't). The app shows the dollar amount and the implied (fractional) number of shares at today's price for each holding. Portfolio weights are the allocation percentages.

The portfolio is saved as `portfolio.csv` with one dollar amount per ticker (`Ticker,Amount`); total and percentages are worked out from it. In the app you can **Save as default**, **Download portfolio CSV**, or **Load a portfolio CSV**. On Streamlit Community Cloud a saved file lasts only until the app restarts: commit `portfolio.csv` to GitHub to change the default permanently.

## Tracking history

Each fetch is a snapshot of one moment, so the portfolio in `portfolio.csv` is also recorded every weekday:

- `.github/workflows/daily_snapshot.yml` runs `snapshot.py` at 21:30 UTC on weekdays (after the US close), or on demand from the Actions tab.
- `snapshot.py` computes the portfolio metrics with Finnhub (repository secret `FINNHUB_API_KEY`) and appends one row to `history/portfolio_history.csv` and one row per holding to `history/constituent_history.csv`. A rerun on the same day replaces that day's row; a day with too little data is not saved.
- Every row records the basket it was computed for (tickers and %), and the chart warns when the tracked portfolio changed.
- The app's **Tracking history** section charts portfolio P/E, P/B, ROE, D/E and earnings per $1,000 over time, plus each holding's price and ratios.

Because the workflow commits to the repository, run `git pull` before pushing local changes.

## Methodology

If a portfolio worth V holds weight w_i in company i (market cap MC_i), it owns the fraction w_i·V / MC_i of that company, so its look-through share of any amount X_i is V·w_i·X_i / MC_i. Each company is first reduced to three **unitless, additive** quantities:

| Input | Definition | Preferred source → fallback |
|---|---|---|
| E/P (earnings yield) | net income / market cap | raw amounts → 1 / vendor P/E → vendor ROE × B/M |
| B/M (book-to-market) | shareholders' equity / market cap | raw amounts → 1 / vendor P/B |
| D/M (debt-to-market) | total debt / market cap | raw amounts → vendor D/E × B/M |

| Portfolio metric | Formula | Meaning |
|---|---|---|
| Portfolio P/E | 1 / Σ(w·E/P) | look-through market value / look-through earnings |
| Portfolio P/B | 1 / Σ(w·B/M) | look-through market value / look-through equity |
| Portfolio ROE | Σ(w·E/P) / Σ(w·B/M) | look-through net income / look-through equity (equivalent to Σ(w·ROE/PB) / Σ(w/PB)) |
| Portfolio D/E | Σ(w·D/M) / Σ(w·B/M) | look-through total debt / look-through equity |
| Earnings per 1,000 invested | 1000 · Σ(w·E/P) | an estimate of earnings exposure, **not EPS** |

None of these is the arithmetic weighted average of the constituents' ratios. The tests include a hand-checked two-stock example: the correct portfolio P/E is 28.6x, while the simple weighted average gives 35x, which is wrong.

**No portfolio EPS.** EPS is a per-share figure. Share counts differ across companies, and a custom basket has no share count of its own, so the dashboard shows "Not directly comparable" with an explanation.

## Design decisions

1. **Loss-making companies stay in.** The model stores E/P rather than P/E: a loss-maker has a negative E/P and is simply added in. Dropping loss-makers would overstate portfolio earnings and understate P/E. Portfolio P/E shows "Not meaningful" only when total look-through earnings are ≤ 0. The same applies to B/M: companies with negative book equity stay in the aggregate.
2. **Explicit partial-coverage rule.** Holdings missing the data a metric needs are excluded and the remaining weights are renormalized. The result is flagged PARTIAL, with a note that this assumes the excluded holdings resemble the covered ones.
3. **Coverage threshold of 80%** (adjustable in the sidebar). Below it, no portfolio value is shown.
4. **Financials excluded from D/E.** Bank and insurer debt is operating funding; including it badly distorts portfolio D/E. Coverage is then measured against non-financial holdings, and the rule can be switched off in the sidebar. P/E, P/B and ROE still include financials.
5. **Currency rules depend on the data type.** Ratios are unitless and need no common currency. Raw amounts are used only when the statement currency equals the market-cap currency. For ADRs (e.g. TSM: statements in TWD, market cap in USD) the vendor ratios are used instead, with a warning.
6. **Weights exclude cash**, as stated in the UI.

Other rules:
- A holding whose reporting period is more than 200 days older than the newest one in the basket, or has no reporting period, is excluded.
- |P/E| above 1,000 or P/B above 100 is flagged as a possible outlier, with a warning, but not excluded.
- Every result carries value, status (valid / partial / unavailable / not_meaningful), coverage_weight, methodology, reporting_period, currency, source, updated_at (the oldest data among covered holdings), warnings, the excluded holdings with reasons, and each holding's share of the numerator, for traceability.

## Project structure

```
portfolio/
  fundamentals_models.py      # ConstituentFundamentals, MetricResult, Holding, WeightBasis ...
  fundamentals_validation.py  # period, currency and outlier checks; derives E/P, B/M, D/M
  fundamentals_aggregator.py  # calculate_portfolio_pe/pb/roe/debt_to_equity, earnings_per_1000, coverage
  weights.py                  # current_weights / target_weights (never mixed)
  tracking.py                 # snapshot rows, history files
data/
  yahoo.py                    # Yahoo Finance (yfinance) fetch + field mapping
  fundamentals.py             # Finnhub requests + 12-hour disk cache
  fundamentals_normalizer.py  # Finnhub fields → internal model (with unit conversion)
  sample_data.py              # synthetic demo data (fictional companies)
  holdings_store.py           # load / save / validate the portfolio CSV (amounts, allocation %)
dashboard/
  portfolio_fundamentals.py   # portfolio metric cards + EPS explanation card
  fundamentals_view.py        # constituents breakdown table
  history_view.py             # tracking history charts
app.py                        # Streamlit entry point
snapshot.py                   # daily snapshot of portfolio.csv into history/
portfolio.csv                 # tracked portfolio: Ticker, Amount
inspect_yahoo.py              # prints raw Yahoo responses to verify the field mapping
inspect_finnhub.py            # prints raw Finnhub responses to verify the field mapping
tests/
```

## Data sources

The sidebar offers three sources:

- **Yahoo Finance (live)**, the default: fetched through yfinance, free and with no sign-up. It provides price, market cap, P/E, P/B, ROE, D/E, EPS, and the last four quarters of net income plus the latest shareholders' equity and total debt. When raw amounts are available they are used first, for more accurate results.
  - yfinance is not an official Yahoo API: fields may change and frequent requests may be rate-limited. Data is cached for 5 minutes, and the sidebar has a Refresh button.
  - Units are converted: Yahoo's `debtToEquity` is a percentage (150 means 1.5x) and `returnOnEquity` is a decimal.
- **Finnhub (live)**: requires an API key; see the next section.
- **Demo (synthetic)**: fictional companies and numbers that show how each edge case is handled.

## Before using Finnhub

The field names and units in `data/fundamentals_normalizer.py` follow Finnhub's public documentation and **have not yet been verified against a live account response**:

- `marketCapitalization` is in millions;
- `roeTTM` is a percentage (150 means 150%);
- `totalDebt/totalEquityQuarterly` is a plain ratio;
- the reporting period is taken from `series.quarterly`.

Run `inspect_finnhub.py` first and adjust `FINNHUB_FIELD_MAP` to match the actual output. Finnhub's metric endpoint provides ratios only, not raw net income or equity, so Finnhub mode uses the ratio-derived path. Fields that cannot be fetched stay empty; nothing is invented or substituted.

## Integrating into an existing portfolio simulator

- The modules in `portfolio/` do not depend on Streamlit and can be copied over directly.
- Convert your holdings into `Holding(ticker, shares, price, target_weight)`, then call `analyze_portfolio(...)` and `constituent_rows(...)`.
- In the dashboard, call `render_portfolio_fundamentals(results)` and `render_constituents(rows)`.
