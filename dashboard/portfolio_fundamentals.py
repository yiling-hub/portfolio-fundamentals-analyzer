"""Portfolio-level metric cards (Streamlit)."""
from __future__ import annotations

import streamlit as st

from portfolio.fundamentals_aggregator import EPS_EXPLANATION
from portfolio.fundamentals_models import MetricResult, MetricStatus

STATUS_LABEL = {
    MetricStatus.VALID: ":green[● Valid]",
    MetricStatus.PARTIAL: ":orange[● Partial coverage]",
    MetricStatus.UNAVAILABLE: ":gray[● Unavailable]",
    MetricStatus.NOT_MEANINGFUL: ":gray[● Not meaningful]",
}


def format_value(m: MetricResult) -> str:
    if m.value is None:
        return "N/A" if m.status is MetricStatus.UNAVAILABLE else "Not meaningful"
    if m.unit == "x":
        return f"{m.value:,.1f}x"
    if m.unit == "%":
        return f"{m.value:.1%}"
    return f"{m.unit} {m.value:,.2f}"


def _card(m: MetricResult) -> None:
    with st.container(border=True):
        st.caption(f"PORTFOLIO-LEVEL · {m.weight_basis.label}")
        st.markdown(f"**{m.name}**")
        st.markdown(f"### {format_value(m)}")
        st.markdown(STATUS_LABEL[m.status])
        fresh = m.updated_at.strftime("%Y-%m-%d %H:%M UTC") if m.updated_at else "unknown"
        st.caption(
            f"Coverage {m.coverage_weight:.0%} of holdings · {m.reporting_period or 'period unknown'} · "
            f"Source {m.source or 'n/a'} · Data as of {fresh}"
        )
        with st.expander("Methodology & warnings"):
            st.write(m.methodology)
            for w in m.warnings:
                st.write(f"- {w}")
            if m.excluded:
                st.write("**Excluded holdings**")
                for t, why in m.excluded.items():
                    st.write(f"- {t}: {why}")
            if m.contributions:
                st.write("**Share of look-through numerator**")
                st.dataframe(
                    {"Ticker": list(m.contributions), "Share": [f"{v:.1%}" for v in m.contributions.values()]},
                    hide_index=True,
                )


def _eps_panel(m: MetricResult) -> None:
    with st.container(border=True):
        st.caption("PORTFOLIO-LEVEL")
        st.markdown("**Portfolio EPS**")
        st.markdown("### Not directly comparable")
        st.markdown(STATUS_LABEL[m.status])
        st.caption(EPS_EXPLANATION)


def render_portfolio_fundamentals(results: dict[str, MetricResult]) -> None:
    st.subheader("Portfolio Fundamentals (look-through)")
    row1 = st.columns(3)
    for col, key in zip(row1, ("pe", "pb", "roe")):
        with col:
            _card(results[key])
    row2 = st.columns(3)
    for col, key in zip(row2, ("de", "earnings_per_1000")):
        with col:
            _card(results[key])
    with row2[2]:
        _eps_panel(results["eps"])
