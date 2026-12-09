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


def test_live_mode_shows_holdings_controls():
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()  # default source = Yahoo; network may be unavailable, must not crash
    assert not at.exception
    assert any(h.value == "Holdings" for h in at.subheader)
    assert any(h.value == "Your holdings" for h in at.sidebar.header)
