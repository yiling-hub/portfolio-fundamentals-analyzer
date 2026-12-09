import pandas as pd
import pytest

from data.holdings_store import HoldingsFileError, holdings_to_csv, load_holdings, save_holdings


def test_round_trip(tmp_path):
    df = pd.DataFrame({"Ticker": [" aapl", "MSFT", None], "Shares": [10, 5, None], "Target weight %": [60, 40, None]})
    path = tmp_path / "p.csv"
    save_holdings(df, path)
    back = load_holdings(path)
    assert list(back["Ticker"]) == ["AAPL", "MSFT"] and list(back["Shares"]) == [10, 5]


def test_upload_bytes_and_header_variants():
    df = load_holdings(b"ticker,shares\nnvda,3\n")
    assert list(df.columns) == ["Ticker", "Shares", "Target weight %"]
    assert df.loc[0, "Ticker"] == "NVDA" and pd.isna(df.loc[0, "Target weight %"])


def test_bad_files_rejected():
    with pytest.raises(HoldingsFileError):
        load_holdings(b"Symbol,Qty\nAAPL,1\n")
    with pytest.raises(HoldingsFileError):
        load_holdings(b"Ticker,Shares\nAAPL,abc\n")
    with pytest.raises(HoldingsFileError):
        holdings_to_csv(pd.DataFrame({"Ticker": ["A"], "Shares": [-1]}))


def test_default_file_present():
    df = load_holdings()
    assert len(df) >= 1 and set(df.columns) == {"Ticker", "Shares", "Target weight %"}
