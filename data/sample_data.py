"""Synthetic demo basket. Fictional tickers and made-up numbers, chosen so every
edge case shows up in the dashboard. Not real company data."""
from __future__ import annotations

from datetime import date, datetime, timezone

from portfolio.fundamentals_models import ConstituentFundamentals, Holding

_TS = datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc)
_Q = date(2026, 9, 30)


def demo_constituents() -> list[ConstituentFundamentals]:
    return [
        # Profitable tech company, full raw data
        ConstituentFundamentals("CHIPX", market_cap=3.0e12, net_income_ttm=8.0e10, book_equity=1.2e11,
                                total_debt=1.0e10, eps_ttm=3.25, period_end=_Q, report_currency="USD",
                                market_currency="USD", sector="Technology", source="Demo (synthetic)", updated_at=_TS),
        # Ratio-only constituent (what Finnhub typically returns)
        ConstituentFundamentals("SOFTY", pe_ttm=35.0, pb=11.0, roe=0.32, debt_to_equity=0.25, eps_ttm=12.10,
                                market_cap=3.2e12, period_end=_Q, sector="Technology",
                                source="Demo (synthetic)", updated_at=_TS),
        # Loss-maker: kept in the aggregate with negative E/P
        ConstituentFundamentals("ROCKT", market_cap=6.0e10, net_income_ttm=-1.5e9, book_equity=1.5e10,
                                total_debt=8.0e9, eps_ttm=-1.10, period_end=_Q, report_currency="USD",
                                market_currency="USD", sector="Industrials", source="Demo (synthetic)", updated_at=_TS),
        # Negative book equity (buybacks), positive earnings
        ConstituentFundamentals("BURGR", market_cap=2.0e11, net_income_ttm=8.5e9, book_equity=-4.0e9,
                                total_debt=4.0e10, eps_ttm=11.80, period_end=_Q, report_currency="USD",
                                market_currency="USD", sector="Consumer Discretionary", source="Demo (synthetic)", updated_at=_TS),
        # Bank: excluded from D/E by methodology
        ConstituentFundamentals("BANKO", market_cap=6.0e11, net_income_ttm=5.5e10, book_equity=3.3e11,
                                total_debt=1.9e12, eps_ttm=19.0, period_end=_Q, report_currency="USD",
                                market_currency="USD", sector="Banking", source="Demo (synthetic)", updated_at=_TS),
        # ADR: statements in TWD, market cap in USD -> raw amounts refused, ratios used
        ConstituentFundamentals("FABTW", market_cap=1.0e12, net_income_ttm=1.4e12, book_equity=4.5e12,
                                pe_ttm=24.0, pb=7.0, debt_to_equity=0.20, eps_ttm=9.40, period_end=_Q,
                                report_currency="TWD", market_currency="USD", sector="Technology",
                                source="Demo (synthetic)", updated_at=_TS),
        # Stale reporting period -> excluded
        ConstituentFundamentals("OLDCO", pe_ttm=15.0, pb=2.0, roe=0.13, debt_to_equity=0.6, eps_ttm=4.0,
                                period_end=date(2025, 12, 31), sector="Utilities",
                                source="Demo (synthetic)", updated_at=_TS),
    ]


def demo_holdings() -> list[Holding]:
    return [
        Holding("CHIPX", shares=60, price=125.0, target_weight=20),
        Holding("SOFTY", shares=12, price=430.0, target_weight=20),
        Holding("ROCKT", shares=80, price=22.0, target_weight=10),
        Holding("BURGR", shares=12, price=290.0, target_weight=10),
        Holding("BANKO", shares=14, price=210.0, target_weight=15),
        Holding("FABTW", shares=20, price=190.0, target_weight=20),
        Holding("OLDCO", shares=15, price=60.0, target_weight=5),
    ]
