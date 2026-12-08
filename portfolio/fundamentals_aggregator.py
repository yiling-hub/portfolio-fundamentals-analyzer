"""Portfolio-level look-through fundamentals for a user-built custom portfolio.

If a portfolio worth V holds weight w_i in company i (market cap MC_i), it owns the
fraction w_i * V / MC_i of that company, so its look-through share of any amount X_i is
V * w_i * X_i / MC_i. Every portfolio ratio is therefore a ratio of weighted sums of the
unitless inputs E/P, B/M and D/M (V cancels):

    Portfolio P/E  = 1 / sum(w * E/P)
    Portfolio P/B  = 1 / sum(w * B/M)
    Portfolio ROE  = sum(w * E/P) / sum(w * B/M)      (look-through NI / look-through equity)
    Portfolio D/E  = sum(w * D/M) / sum(w * B/M)      (look-through debt / look-through equity)
    Earnings per 1,000 invested = 1000 * sum(w * E/P)

None of these is the arithmetic weighted average of the constituents' ratios.

Coverage: holdings without the inputs a metric needs are excluded and the remaining weights
are renormalized to 1. That assumes the excluded holdings resemble the covered ones, so the
result is flagged PARTIAL, and below ``coverage_threshold`` no number is shown at all.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from .fundamentals_models import (
    ConstituentFundamentals,
    CoverageResult,
    DerivedInputs,
    Holding,
    MetricResult,
    MetricStatus,
    WeightBasis,
)
from .fundamentals_validation import FundamentalsConfig, derive_inputs, is_financial, latest_period
from .weights import weights_for

EPS = 1e-12

RENORM_WARNING = (
    "Weights renormalized over covered holdings; this assumes the excluded holdings "
    "have fundamentals similar to the covered ones."
)


@dataclass
class _Prepared:
    weights: dict[str, float]
    by_ticker: dict[str, ConstituentFundamentals]
    derived: dict[str, DerivedInputs]
    excluded_all: dict[str, str]  # constituent-level exclusions (no data, stale period ...)


def _prepare(
    constituents: list[ConstituentFundamentals], weights: dict[str, float], cfg: FundamentalsConfig
) -> _Prepared:
    by_ticker = {c.ticker: c for c in constituents}
    held = [by_ticker[t] for t in weights if t in by_ticker]
    reference = latest_period(held)
    derived: dict[str, DerivedInputs] = {}
    excluded: dict[str, str] = {}
    for t in weights:
        c = by_ticker.get(t)
        if c is None:
            excluded[t] = "no fundamentals data"
            continue
        d, reason = derive_inputs(c, reference, cfg)
        derived[t] = d
        if reason:
            excluded[t] = reason
    return _Prepared(weights, by_ticker, derived, excluded)


def calculate_fundamental_coverage(
    constituents: list[ConstituentFundamentals],
    weights: dict[str, float],
    required_fields: tuple[str, ...],
    cfg: Optional[FundamentalsConfig] = None,
    eligible: Optional[Callable[[ConstituentFundamentals], bool]] = None,
    _prep: Optional[_Prepared] = None,
) -> CoverageResult:
    """Weight of holdings that have every derived input in ``required_fields``.

    ``required_fields`` uses DerivedInputs attribute names: earnings_yield,
    book_to_market, debt_to_market. Holdings failing ``eligible`` are outside the
    metric's universe (e.g. financials for D/E) and are not counted in total_weight.
    """
    cfg = cfg or FundamentalsConfig()
    prep = _prep or _prepare(constituents, weights, cfg)
    covered, excluded = [], {}
    covered_w = total_w = 0.0
    for t, w in prep.weights.items():
        c = prep.by_ticker.get(t)
        if eligible is not None and c is not None and not eligible(c):
            continue
        total_w += w
        if t in prep.excluded_all:
            excluded[t] = prep.excluded_all[t]
            continue
        d = prep.derived[t]
        missing = [f for f in required_fields if getattr(d, f) is None]
        if missing:
            excluded[t] = "missing " + ", ".join(m.replace("_", " ") for m in missing)
            continue
        covered.append(t)
        covered_w += w
    return CoverageResult(covered_w, total_w, covered, excluded)


def _meta(prep: _Prepared, tickers: list[str]) -> tuple[str, str, Optional[object]]:
    cs = [prep.by_ticker[t] for t in tickers]
    periods = sorted({c.period_end for c in cs if c.period_end})
    bases = sorted({c.period_basis for c in cs})
    if periods:
        span = periods[0].isoformat() if len(periods) == 1 else f"{periods[0].isoformat()} to {periods[-1].isoformat()}"
        period = f"{'/'.join(bases)}; periods ending {span}"
    else:
        period = "unknown"
    source = ", ".join(sorted({c.source for c in cs}))
    stamps = [c.updated_at for c in cs if c.updated_at]
    return period, source, (min(stamps) if stamps else None)  # oldest data = freshness


def _metric(
    name: str,
    prep: _Prepared,
    basis: WeightBasis,
    cfg: FundamentalsConfig,
    required: tuple[str, ...],
    numerator: Callable[[DerivedInputs], float],
    denominator: Optional[Callable[[DerivedInputs], float]],
    finalize: Callable[[float, Optional[float]], tuple[Optional[float], MetricStatus, Optional[str]]],
    methodology: str,
    unit: str,
    currency: str = "",
    eligible: Optional[Callable[[ConstituentFundamentals], bool]] = None,
    universe_note: Optional[str] = None,
) -> MetricResult:
    cov = calculate_fundamental_coverage([], prep.weights, required, cfg, eligible, _prep=prep)
    res = MetricResult(
        name=name, value=None, status=MetricStatus.UNAVAILABLE, coverage_weight=cov.ratio,
        methodology=methodology, weight_basis=basis, currency=currency,
        excluded=dict(cov.excluded), unit=unit,
    )
    if universe_note:
        res.warnings.append(universe_note)
    if cov.total_weight <= EPS:
        res.warnings.append("No holdings in this metric's universe.")
        return res

    res.reporting_period, res.source, res.updated_at = _meta(prep, cov.covered)
    for t in cov.covered:
        res.warnings.extend(f"{t}: {n}" for n in prep.derived[t].notes)

    if cov.ratio + EPS < cfg.coverage_threshold:
        res.warnings.insert(
            0,
            f"Coverage {cov.ratio:.0%} is below the {cfg.coverage_threshold:.0%} threshold; "
            "no portfolio value shown.",
        )
        return res

    w = {t: prep.weights[t] / cov.covered_weight for t in cov.covered}
    parts = {t: w[t] * numerator(prep.derived[t]) for t in cov.covered}
    num = sum(parts.values())
    den = None if denominator is None else sum(w[t] * denominator(prep.derived[t]) for t in cov.covered)
    if abs(num) > EPS:
        res.contributions = {t: p / num for t, p in parts.items()}

    value, status, note = finalize(num, den)
    res.value = value
    if note:
        res.warnings.insert(0, note)
    if status is MetricStatus.VALID and cov.ratio < 1 - 1e-9:
        status = MetricStatus.PARTIAL
        res.warnings.insert(0, RENORM_WARNING)
    res.status = status
    return res


def _reciprocal(label: str):
    def fin(num, _den):
        if num <= EPS:
            return None, MetricStatus.NOT_MEANINGFUL, (
                f"Aggregate look-through {label} is zero or negative, so the portfolio ratio is not meaningful."
            )
        return 1.0 / num, MetricStatus.VALID, None
    return fin


def _over_equity(num, den):
    if den is None or den <= EPS:
        return None, MetricStatus.NOT_MEANINGFUL, (
            "Aggregate look-through book equity is zero or negative, so the ratio is not meaningful."
        )
    return num / den, MetricStatus.VALID, None


def _bind(prep_or_none, constituents, weights, cfg):
    cfg = cfg or FundamentalsConfig()
    return (prep_or_none or _prepare(constituents, weights, cfg)), cfg


def calculate_portfolio_pe(constituents, weights, basis=WeightBasis.CURRENT, cfg=None, _prep=None) -> MetricResult:
    prep, cfg = _bind(_prep, constituents, weights, cfg)
    return _metric(
        "Portfolio P/E", prep, basis, cfg, ("earnings_yield",),
        lambda d: d.earnings_yield, None, _reciprocal("earnings"),
        "1 / sum(w_i x E/P_i): look-through market value / look-through TTM earnings. "
        "Loss-making holdings stay in with negative E/P.",
        unit="x",
    )


def calculate_portfolio_pb(constituents, weights, basis=WeightBasis.CURRENT, cfg=None, _prep=None) -> MetricResult:
    prep, cfg = _bind(_prep, constituents, weights, cfg)
    return _metric(
        "Portfolio P/B", prep, basis, cfg, ("book_to_market",),
        lambda d: d.book_to_market, None, _reciprocal("book equity"),
        "1 / sum(w_i x B/M_i): look-through market value / look-through book equity.",
        unit="x",
    )


def calculate_portfolio_roe(constituents, weights, basis=WeightBasis.CURRENT, cfg=None, _prep=None) -> MetricResult:
    prep, cfg = _bind(_prep, constituents, weights, cfg)
    return _metric(
        "Portfolio ROE", prep, basis, cfg, ("earnings_yield", "book_to_market"),
        lambda d: d.earnings_yield, lambda d: d.book_to_market, _over_equity,
        "sum(w_i x E/P_i) / sum(w_i x B/M_i) = look-through net income / look-through "
        "shareholders' equity (equivalent to sum(w x ROE/PB) / sum(w / PB)).",
        unit="%",
    )


def calculate_portfolio_debt_to_equity(constituents, weights, basis=WeightBasis.CURRENT, cfg=None, _prep=None) -> MetricResult:
    prep, cfg = _bind(_prep, constituents, weights, cfg)
    eligible, note = None, None
    if cfg.exclude_financials_from_de:
        eligible = lambda c: not is_financial(c, cfg)  # noqa: E731
        fin = [t for t in prep.weights if t in prep.by_ticker and is_financial(prep.by_ticker[t], cfg)]
        if fin:
            fw = sum(prep.weights[t] for t in fin)
            note = (
                f"Financials excluded by methodology ({', '.join(fin)}; {fw:.0%} of portfolio): "
                "bank and insurer debt is operating funding, not leverage comparable to other companies. "
                "Coverage is measured against non-financial holdings."
            )
    return _metric(
        "Portfolio Debt-to-Equity", prep, basis, cfg, ("debt_to_market", "book_to_market"),
        lambda d: d.debt_to_market, lambda d: d.book_to_market, _over_equity,
        "sum(w_i x D/M_i) / sum(w_i x B/M_i) = look-through total debt / look-through "
        "shareholders' equity. Debt means total debt (not total liabilities).",
        unit="x", eligible=eligible, universe_note=note,
    )


def calculate_lookthrough_earnings_per_1000(
    constituents, weights, basis=WeightBasis.CURRENT, cfg=None, currency="USD", _prep=None
) -> MetricResult:
    prep, cfg = _bind(_prep, constituents, weights, cfg)

    def fin(num, _den):
        v = 1000.0 * num
        return v, MetricStatus.VALID, (
            "Look-through earnings are negative: the holdings lose money in aggregate." if v < 0 else None
        )

    return _metric(
        f"Look-through Earnings per {currency} 1,000 invested", prep, basis, cfg, ("earnings_yield",),
        lambda d: d.earnings_yield, None, fin,
        "1000 x sum(w_i x E/P_i): estimated annual (TTM) company earnings attributable to "
        f"{currency} 1,000 invested at these weights. An estimate of earnings exposure, not EPS.",
        unit=currency, currency=currency,
    )


EPS_EXPLANATION = (
    "EPS is net income per company share. Share counts and share prices differ across "
    "companies, so averaging NVDA, AAPL and MSFT EPS by investment weight gives a number "
    "with no economic meaning. A custom basket has no share count of its own, so no "
    "standard portfolio EPS exists. See Look-through Earnings per 1,000 invested instead."
)


def portfolio_eps_result(basis=WeightBasis.CURRENT) -> MetricResult:
    return MetricResult(
        name="Portfolio EPS", value=None, status=MetricStatus.NOT_MEANINGFUL, coverage_weight=0.0,
        methodology="Not directly comparable for a custom basket.", weight_basis=basis,
        warnings=[EPS_EXPLANATION],
    )


def analyze_portfolio(
    constituents: list[ConstituentFundamentals],
    holdings: list[Holding],
    basis: WeightBasis = WeightBasis.CURRENT,
    cfg: Optional[FundamentalsConfig] = None,
    currency: str = "USD",
) -> dict[str, MetricResult]:
    cfg = cfg or FundamentalsConfig()
    weights = weights_for(holdings, basis)
    prep = _prepare(constituents, weights, cfg)
    return {
        "pe": calculate_portfolio_pe(constituents, weights, basis, cfg, _prep=prep),
        "pb": calculate_portfolio_pb(constituents, weights, basis, cfg, _prep=prep),
        "roe": calculate_portfolio_roe(constituents, weights, basis, cfg, _prep=prep),
        "de": calculate_portfolio_debt_to_equity(constituents, weights, basis, cfg, _prep=prep),
        "earnings_per_1000": calculate_lookthrough_earnings_per_1000(
            constituents, weights, basis, cfg, currency, _prep=prep
        ),
        "eps": portfolio_eps_result(basis),
    }


def constituent_rows(
    constituents: list[ConstituentFundamentals],
    holdings: list[Holding],
    basis: WeightBasis = WeightBasis.CURRENT,
    cfg: Optional[FundamentalsConfig] = None,
) -> list[dict]:
    """Company-level ratios for the breakdown table. Company P/E and P/B are shown as
    None (not meaningful) when earnings or book equity are not positive."""
    cfg = cfg or FundamentalsConfig()
    weights = weights_for(holdings, basis)
    prep = _prepare(constituents, weights, cfg)
    rows = []
    for t, w in sorted(weights.items(), key=lambda kv: -kv[1]):
        c = prep.by_ticker.get(t)
        d = prep.derived.get(t)
        ey = d.earnings_yield if d else None
        bm = d.book_to_market if d else None
        dm = d.debt_to_market if d else None
        roe = (ey / bm) if (ey is not None and bm and bm > 0) else (c.roe if c else None)
        de = (dm / bm) if (dm is not None and bm and bm > 0) else None
        rows.append({
            "ticker": t,
            "weight": w,
            "pe": (1 / ey) if ey and ey > 0 else None,
            "pb": (1 / bm) if bm and bm > 0 else None,
            "roe": roe,
            "eps": c.eps_ttm if c else None,
            "de": de,
            "sector": c.sector if c else None,
            "financial": is_financial(c, cfg) if c else False,
            "period_end": c.period_end if c else None,
            "updated_at": c.updated_at if c else None,
            "source": c.source if c else None,
            "status": prep.excluded_all.get(t, "ok"),
            "notes": "; ".join(d.notes) if d else "",
        })
    return rows
