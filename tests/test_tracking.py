from datetime import date

import pandas as pd
import pytest

from portfolio.fundamentals_aggregator import analyze_portfolio, constituent_rows
from portfolio.fundamentals_models import ConstituentFundamentals as CF
from portfolio.fundamentals_models import Holding, WeightBasis
from portfolio.tracking import append_snapshot, load_history, portfolio_signature, snapshot_rows

Q = date(2026, 9, 30)


def _snap(day, tmp_path, pe_a=20.0, alloc=None):
    cons = [CF("A", pe_ttm=pe_a, pb=2, roe=0.1, debt_to_equity=0.5, period_end=Q, source="t"),
            CF("B", pe_ttm=50, pb=10, roe=0.2, debt_to_equity=2.0, period_end=Q, source="t")]
    alloc = alloc if alloc is not None else pd.DataFrame({"Ticker": ["A", "B"], "Allocation %": [50.0, 50.0]})
    holdings = [Holding(t, price=10.0, target_weight=p) for t, p in zip(alloc["Ticker"], alloc["Allocation %"])]
    res = analyze_portfolio(cons, holdings, WeightBasis.ALLOCATION)
    rows = constituent_rows(cons, holdings, WeightBasis.ALLOCATION)
    prow, crows = snapshot_rows(day, res, rows, alloc, {"A": 10.0, "B": 12.0}, "test")
    append_snapshot(prow, crows, tmp_path)
    return prow


def test_allocation_basis_matches_target_maths():
    prow_pe = 1 / (0.5 / 20 + 0.5 / 50)
    cons = [CF("A", pe_ttm=20, period_end=Q), CF("B", pe_ttm=50, period_end=Q)]
    res = analyze_portfolio(cons, [Holding("A", target_weight=50), Holding("B", target_weight=50)],
                            WeightBasis.ALLOCATION)
    assert res["pe"].value == pytest.approx(prow_pe)
    assert res["pe"].weight_basis.label == "Based on your allocation"


def test_history_appends_and_same_day_replaces(tmp_path):
    _snap(date(2026, 12, 8), tmp_path)
    _snap(date(2026, 12, 9), tmp_path, pe_a=25.0)
    _snap(date(2026, 12, 9), tmp_path, pe_a=30.0)  # rerun same day
    ph, ch = load_history(tmp_path)
    assert list(ph["date"].dt.date) == [date(2026, 12, 8), date(2026, 12, 9)]
    assert ph["pe"].iloc[1] == pytest.approx(1 / (0.5 / 30 + 0.5 / 50))
    assert len(ch) == 4 and set(ch["ticker"]) == {"A", "B"}
    assert ph["portfolio"].iloc[0] == "A 50|B 50"


def test_signature_marks_portfolio_change(tmp_path):
    _snap(date(2026, 12, 8), tmp_path)
    _snap(date(2026, 12, 9), tmp_path, alloc=pd.DataFrame({"Ticker": ["A", "B"], "Allocation %": [70.0, 30.0]}))
    ph, _ = load_history(tmp_path)
    assert ph["portfolio"].nunique() == 2
    assert portfolio_signature(pd.DataFrame({"Ticker": ["X"], "Allocation %": [100.0]})) == "X 100"


def test_history_view_renders(tmp_path):
    from streamlit.testing.v1 import AppTest
    _snap(date(2026, 12, 8), tmp_path)
    _snap(date(2026, 12, 9), tmp_path, pe_a=25.0)

    def page(d):
        from dashboard.history_view import render_history
        from portfolio.tracking import load_history
        render_history(*load_history(d))

    at = AppTest.from_function(page, args=(str(tmp_path),), default_timeout=60)
    at.run()
    assert not at.exception
    assert any("2 daily snapshot" in c.value for c in at.caption)
