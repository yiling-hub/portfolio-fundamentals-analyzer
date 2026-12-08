"""Synthetic-fixture tests for portfolio look-through fundamentals.

Hand-checked two-stock example (weights 50/50, portfolio worth 100):
  A: MC 100, NI 5 (P/E 20), BE 50 (P/B 2),  debt 25
  B: MC 100, NI 2 (P/E 50), BE 10 (P/B 10), debt 20
The portfolio owns 50% of each company:
  NI 2.5 + 1 = 3.5   BE 25 + 5 = 30   debt 12.5 + 10 = 22.5   value 100
  P/E = 100/3.5 = 28.571   P/B = 100/30 = 3.333
  ROE = 3.5/30 = 11.667%   D/E = 22.5/30 = 0.75   earnings per 1,000 = 35
Arithmetic weighted averages would give P/E 35 and P/B 6, which are wrong.
"""
from datetime import date, datetime, timezone

import pytest

from data.fundamentals_normalizer import normalize_finnhub
from portfolio.fundamentals_aggregator import (
    analyze_portfolio,
    calculate_fundamental_coverage,
    calculate_lookthrough_earnings_per_1000,
    calculate_portfolio_debt_to_equity,
    calculate_portfolio_pb,
    calculate_portfolio_pe,
    calculate_portfolio_roe,
    constituent_rows,
    portfolio_eps_result,
)
from portfolio.fundamentals_models import ConstituentFundamentals as CF
from portfolio.fundamentals_models import Holding, MetricStatus, WeightBasis
from portfolio.fundamentals_validation import FundamentalsConfig
from portfolio.weights import WeightError, current_weights, target_weights

Q = date(2026, 9, 30)
TS = datetime(2026, 12, 1, tzinfo=timezone.utc)
W = {"A": 0.5, "B": 0.5}


def raw(t, mc, ni, be, debt, **kw):
    base = dict(market_cap=mc, net_income_ttm=ni, book_equity=be, total_debt=debt, period_end=Q,
                report_currency="USD", market_currency="USD", source="test", updated_at=TS)
    base.update(kw)
    return CF(t, **base)


def ratio(t, pe=None, pb=None, roe=None, de=None, **kw):
    base = dict(pe_ttm=pe, pb=pb, roe=roe, debt_to_equity=de, period_end=Q, source="test", updated_at=TS)
    base.update(kw)
    return CF(t, **base)


@pytest.fixture
def two_raw():
    return [raw("A", 100, 5, 50, 25), raw("B", 100, 2, 10, 20)]


@pytest.fixture
def two_ratio():
    return [ratio("A", pe=20, pb=2, roe=0.10, de=0.5), ratio("B", pe=50, pb=10, roe=0.20, de=2.0)]


# ---- core formulas ---------------------------------------------------------

def test_formulas_raw(two_raw):
    assert calculate_portfolio_pe(two_raw, W).value == pytest.approx(100 / 3.5)
    assert calculate_portfolio_pb(two_raw, W).value == pytest.approx(100 / 30)
    assert calculate_portfolio_roe(two_raw, W).value == pytest.approx(3.5 / 30)
    assert calculate_portfolio_debt_to_equity(two_raw, W).value == pytest.approx(0.75)
    assert calculate_lookthrough_earnings_per_1000(two_raw, W).value == pytest.approx(35.0)


def test_ratio_path_matches_raw_path(two_raw, two_ratio):
    for f in (calculate_portfolio_pe, calculate_portfolio_pb, calculate_portfolio_roe,
              calculate_portfolio_debt_to_equity, calculate_lookthrough_earnings_per_1000):
        assert f(two_ratio, W).value == pytest.approx(f(two_raw, W).value)


def test_not_arithmetic_weighted_average(two_ratio):
    pe = calculate_portfolio_pe(two_ratio, W).value
    pb = calculate_portfolio_pb(two_ratio, W).value
    assert pe != pytest.approx(0.5 * 20 + 0.5 * 50)
    assert pb != pytest.approx(0.5 * 2 + 0.5 * 10)
    roe = calculate_portfolio_roe(two_ratio, W).value
    assert roe != pytest.approx(0.5 * 0.10 + 0.5 * 0.20)


def test_doc_ratio_formula_equivalence(two_ratio):
    # Spec formula: sum(w*ROE/PB) / sum(w/PB) and sum(w*DE/PB) / sum(w/PB)
    roe = sum(0.5 * c.roe / c.pb for c in two_ratio) / sum(0.5 / c.pb for c in two_ratio)
    de = sum(0.5 * c.debt_to_equity / c.pb for c in two_ratio) / sum(0.5 / c.pb for c in two_ratio)
    assert calculate_portfolio_roe(two_ratio, W).value == pytest.approx(roe)
    assert calculate_portfolio_debt_to_equity(two_ratio, W).value == pytest.approx(de)


def test_contributions_trace_back_to_holdings(two_raw):
    r = calculate_portfolio_pe(two_raw, W)
    assert r.contributions == pytest.approx({"A": 2.5 / 3.5, "B": 1 / 3.5})


# ---- EPS ---------------------------------------------------------------------

def test_eps_never_reported_as_portfolio_eps(two_raw):
    eps = portfolio_eps_result()
    assert eps.value is None and eps.status is MetricStatus.NOT_MEANINGFUL
    hold = [Holding("A", 1, 10), Holding("B", 1, 10)]
    res = analyze_portfolio(two_raw, hold)
    assert res["eps"].value is None
    assert "EPS" not in res["earnings_per_1000"].name
    assert "not EPS" in res["earnings_per_1000"].methodology


# ---- negative earnings / book equity -----------------------------------------

def test_loss_maker_stays_in_aggregate():
    cs = [raw("A", 100, 5, 50, 25), raw("L", 100, -3, 40, 10)]
    r = calculate_portfolio_pe(cs, {"A": .5, "L": .5})
    # look-through earnings 2.5 - 1.5 = 1.0 on value 100
    assert r.value == pytest.approx(100.0)
    assert r.status is MetricStatus.VALID and r.coverage_weight == 1.0
    assert any("negative earnings" in w for w in r.warnings)
    # dropping the loss-maker would have understated P/E at 20
    assert r.value > 20


def test_aggregate_losses_not_meaningful():
    cs = [raw("A", 100, 1, 50, 25), raw("L", 100, -5, 40, 10)]
    WL = {"A": .5, "L": .5}
    r = calculate_portfolio_pe(cs, WL)
    assert r.value is None and r.status is MetricStatus.NOT_MEANINGFUL
    e = calculate_lookthrough_earnings_per_1000(cs, WL)
    assert e.value == pytest.approx(-20.0)
    assert any("negative" in w for w in e.warnings)


def test_negative_book_equity():
    cs = [raw("A", 100, 5, 50, 25), raw("N", 100, 4, -10, 30)]
    WN = {"A": .5, "N": .5}
    pb = calculate_portfolio_pb(cs, WN)
    assert pb.value == pytest.approx(100 / 20)  # BE 25 - 5 = 20
    assert any("non-positive book equity" in w for w in pb.warnings)
    cs2 = [raw("A", 100, 5, 5, 25), raw("N", 100, 4, -60, 30)]
    for f in (calculate_portfolio_pb, calculate_portfolio_roe, calculate_portfolio_debt_to_equity):
        r = f(cs2, WN)
        assert r.value is None and r.status is MetricStatus.NOT_MEANINGFUL


def test_company_level_ratios_not_meaningful_when_negative():
    cs = [raw("A", 100, 5, 50, 25), raw("L", 100, -3, -40, 10)]
    rows = {r["ticker"]: r for r in constituent_rows(cs, [Holding("A", 1, 1), Holding("L", 1, 1)])}
    assert rows["A"]["pe"] == pytest.approx(20)
    assert rows["L"]["pe"] is None and rows["L"]["pb"] is None


# ---- missing data / coverage -------------------------------------------------

def test_partial_coverage_renormalizes_and_flags():
    cs = [raw("A", 100, 5, 50, 25), raw("B", 100, 2, 10, 20), ratio("C", pb=3)]  # C lacks earnings
    w = {"A": 0.45, "B": 0.45, "C": 0.10}
    r = calculate_portfolio_pe(cs, w)
    assert r.status is MetricStatus.PARTIAL
    assert r.coverage_weight == pytest.approx(0.90)
    assert r.value == pytest.approx(100 / 3.5)  # A, B renormalized to 50/50
    assert "C" in r.excluded and "earnings yield" in r.excluded["C"]
    assert any("renormalized" in x for x in r.warnings)


def test_low_coverage_hides_value():
    cs = [raw("A", 100, 5, 50, 25)]
    r = calculate_portfolio_pe(cs, {"A": 0.5, "Z": 0.5})
    assert r.value is None and r.status is MetricStatus.UNAVAILABLE
    assert r.excluded["Z"] == "no fundamentals data"
    lenient = calculate_portfolio_pe(cs, {"A": 0.5, "Z": 0.5}, cfg=FundamentalsConfig(coverage_threshold=0.5))
    assert lenient.value == pytest.approx(20) and lenient.status is MetricStatus.PARTIAL


def test_coverage_function(two_raw):
    cov = calculate_fundamental_coverage(two_raw + [ratio("C")], {"A": .4, "B": .4, "C": .2},
                                         ("earnings_yield", "book_to_market"))
    assert cov.ratio == pytest.approx(0.8) and cov.covered == ["A", "B"]


# ---- periods and currencies --------------------------------------------------

def test_stale_and_missing_periods_excluded():
    cs = [raw("A", 100, 5, 50, 25), raw("S", 100, 2, 10, 20, period_end=date(2025, 6, 30)),
          raw("M", 100, 2, 10, 20, period_end=None)]
    r = calculate_portfolio_pe(cs, {"A": .8, "S": .1, "M": .1})
    assert "older" in r.excluded["S"] and r.excluded["M"] == "missing reporting period"
    assert r.coverage_weight == pytest.approx(0.8)


def test_currency_mismatch_falls_back_to_ratios():
    adr = raw("T", 1000, 1400, 4500, 900, report_currency="TWD", market_currency="USD", pe_ttm=25, pb=5)
    r = calculate_portfolio_pe([adr], {"T": 1.0})
    assert r.value == pytest.approx(25)  # not 1000/1400
    assert any("TWD" in w for w in r.warnings)
    no_ratio = raw("U", 1000, 1400, 4500, 900, report_currency="TWD", market_currency="USD")
    r2 = calculate_portfolio_pe([no_ratio], {"U": 1.0})
    assert r2.value is None and r2.status is MetricStatus.UNAVAILABLE


# ---- financials ----------------------------------------------------------------

def test_financials_excluded_from_de_only(two_raw):
    bank = raw("K", 100, 10, 80, 900, sector="Banking")
    w = {"A": 0.4, "B": 0.4, "K": 0.2}
    de = calculate_portfolio_debt_to_equity(two_raw + [bank], w)
    assert de.value == pytest.approx(0.75) and de.status is MetricStatus.VALID
    assert de.coverage_weight == pytest.approx(1.0)
    assert any("Financials excluded" in x for x in de.warnings)
    pe = calculate_portfolio_pe(two_raw + [bank], w)
    assert "K" in pe.contributions  # still part of P/E
    incl = calculate_portfolio_debt_to_equity(two_raw + [bank], w,
                                              cfg=FundamentalsConfig(exclude_financials_from_de=False))
    assert incl.value > 2


# ---- weights -----------------------------------------------------------------

def test_current_vs_target_weights(two_raw):
    hold = [Holding("A", shares=30, price=10, target_weight=50), Holding("B", shares=10, price=10, target_weight=50)]
    assert current_weights(hold) == pytest.approx({"A": 0.75, "B": 0.25})
    assert target_weights(hold) == pytest.approx({"A": 0.5, "B": 0.5})
    cur = analyze_portfolio(two_raw, hold, WeightBasis.CURRENT)
    tgt = analyze_portfolio(two_raw, hold, WeightBasis.TARGET)
    assert tgt["pe"].value == pytest.approx(100 / 3.5)
    assert cur["pe"].value == pytest.approx(1 / (0.75 * 0.05 + 0.25 * 0.02))
    assert cur["pe"].weight_basis is WeightBasis.CURRENT and tgt["pe"].weight_basis is WeightBasis.TARGET
    assert cur["pe"].weight_basis.label == "Based on current weights"


def test_weight_errors():
    with pytest.raises(WeightError):
        current_weights([Holding("A", 1, None)])
    with pytest.raises(WeightError):
        target_weights([Holding("A", 1, 1, target_weight=None)])


# ---- metadata ----------------------------------------------------------------

def test_every_result_carries_metadata(two_raw):
    hold = [Holding("A", 1, 10), Holding("B", 1, 10)]
    for key, m in analyze_portfolio(two_raw, hold).items():
        if key == "eps":
            continue
        assert m.source == "test" and m.updated_at == TS
        assert "2026-09-30" in m.reporting_period and m.methodology
        assert m.coverage_weight == pytest.approx(1.0)


# ---- normalizer ----------------------------------------------------------------

def test_finnhub_normalizer_units():
    metric = {"metric": {"peTTM": 30.0, "pbQuarterly": 40.0, "roeTTM": 150.0,
                         "totalDebt/totalEquityQuarterly": 1.5, "epsTTM": 6.5,
                         "marketCapitalization": 3_000_000.0},
              "series": {"quarterly": {"eps": [{"period": "2026-09-27", "v": 1.6},
                                               {"period": "2026-06-28", "v": 1.5}]}}}
    profile = {"currency": "USD", "finnhubIndustry": "Banking"}
    c, notes = normalize_finnhub("jpm", metric, profile, TS)
    assert c.ticker == "JPM" and c.roe == pytest.approx(1.5) and c.market_cap == pytest.approx(3e12)
    assert c.period_end == date(2026, 9, 27) and c.is_financial
    assert c.net_income_ttm is None  # never invented
    missing, _ = normalize_finnhub("X", {"metric": {}}, {})
    assert missing.pe_ttm is None and missing.period_end is None
