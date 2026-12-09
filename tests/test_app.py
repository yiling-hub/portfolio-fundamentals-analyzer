"""Headless smoke test of the Streamlit dashboard in demo mode."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def _values(at):
    return [m.value for m in at.markdown if m.value.startswith("###")]


def test_demo_dashboard_and_weight_toggle():
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["source"] = "Demo (synthetic)"
    at.run()
    assert not at.exception
    cur = _values(at)
    assert "### Not directly comparable" in cur and len(cur) == 6
    assert any("Partial coverage" in m.value for m in at.markdown)
    assert any("Based on current weights" in c.value for c in at.caption)

    at.radio(key="basis").set_value("Target Weights").run()
    assert not at.exception
    assert _values(at) != cur
    assert any("Target-weighted estimate" in c.value for c in at.caption)
    assert any("Coverage" in c.value and "Data as of" in c.value for c in at.caption)


def test_live_mode_shows_allocation_controls():
    at = AppTest.from_file(APP, default_timeout=120)
    at.session_state["source"] = "Yahoo Finance (live)"
    at.run()  # network may be unavailable here; the page must not crash
    assert not at.exception
    assert any(h.value == "Your portfolio" for h in at.subheader)
    assert at.number_input[0].value == 10_000
    assert any("add up to 100%" in s.value for s in at.success)
    assert not any(r.key == "basis" for r in at.radio)  # no current/target toggle in allocation mode


def test_allocation_not_100_blocks_and_offers_scaling():
    import pandas as pd
    at = AppTest.from_file(APP, default_timeout=120)
    at.session_state["source"] = "Yahoo Finance (live)"
    at.session_state["alloc_df"] = pd.DataFrame({"Ticker": ["AAPL", "NVDA"], "Allocation %": [25.0, 45.0]})
    at.session_state["total"] = 5000.0
    at.session_state["editor_version"] = 0
    at.run()
    assert not at.exception
    assert any("70.00%" in e.value for e in at.error)
    [b for b in at.button if b.label == "Scale to 100%"][0].click().run()
    assert any("add up to 100%" in s.value for s in at.success)
