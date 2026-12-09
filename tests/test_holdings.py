import pandas as pd
import pytest

from data.holdings_store import (
    HoldingsFileError, allocation_detail, allocation_ok, clean_allocation, load_portfolio,
    portfolio_to_csv, save_portfolio, scale_to_100,
)


def test_amounts_become_total_and_percent():
    total, df = load_portfolio(b"Ticker,Amount\naapl,3000\nMSFT,1000\n")
    assert total == 4000
    assert list(df["Ticker"]) == ["AAPL", "MSFT"] and list(df["Allocation %"]) == [75, 25]
    assert allocation_ok(df)


def test_round_trip(tmp_path):
    df = pd.DataFrame({"Ticker": ["NVDA", "JPM", None], "Allocation %": [60, 40, None]})
    path = tmp_path / "p.csv"
    save_portfolio(5000, df, path)
    assert path.read_text().splitlines() == ["Ticker,Amount", "NVDA,3000.0", "JPM,2000.0"]
    total, back = load_portfolio(path)
    assert total == 5000 and list(back["Allocation %"]) == [60, 40]


def test_percent_file_uses_default_total():
    total, df = load_portfolio(b"ticker,allocation %\nTSM,100\n")
    assert total == 10_000 and df.loc[0, "Ticker"] == "TSM"


def test_sum_check_and_scaling():
    df = pd.DataFrame({"Ticker": ["A", "B", "C"], "Allocation %": [25, 25, 20]})  # 70%
    assert not allocation_ok(df)
    fixed = scale_to_100(df)
    assert allocation_ok(fixed) and fixed["Allocation %"].iloc[0] == pytest.approx(35.7143, abs=1e-3)


def test_bad_input_rejected():
    for bad in (b"Symbol,Qty\nAAPL,1\n", b"Ticker,Amount\nAAPL,abc\n", b"Ticker,Amount\nAAPL,0\n"):
        with pytest.raises(HoldingsFileError):
            load_portfolio(bad)
    with pytest.raises(HoldingsFileError):
        clean_allocation(pd.DataFrame({"Ticker": ["A", "a"], "Allocation %": [50, 50]}))
    with pytest.raises(HoldingsFileError):
        portfolio_to_csv(100, pd.DataFrame({"Ticker": ["A"], "Allocation %": [-5]}))


def test_detail_amounts_and_shares():
    df = pd.DataFrame({"Ticker": ["AAPL", "XYZ"], "Allocation %": [60, 40]})
    d = allocation_detail(10_000, df, {"AAPL": 300.0})
    assert list(d["Amount"]) == [6000, 4000]
    assert d.loc[0, "Shares"] == pytest.approx(20) and pd.isna(d.loc[1, "Shares"])


def test_default_file_present():
    total, df = load_portfolio()
    assert total > 0 and allocation_ok(df)
