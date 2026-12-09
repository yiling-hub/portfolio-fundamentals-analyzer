"""Normalized data models for constituent fundamentals and portfolio-level results.

Design note
-----------
Internally every constituent is reduced to three *unitless, per-dollar-of-market-value*
quantities. They can be added across companies with portfolio weights, and they stay
meaningful when a company has negative earnings or negative book equity:

    earnings_yield  E/P   = net income / market cap      (= 1 / P/E)
    book_to_market  B/M   = book equity / market cap     (= 1 / P/B)
    debt_to_market  D/M   = total debt / market cap      (= D/E x B/M)

A ratio such as P/E becomes undefined or flips sign around zero earnings. E/P does not,
so a loss-making company can stay inside the aggregate instead of being dropped (dropping
it would overstate portfolio earnings and understate portfolio P/E).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Optional


class MetricStatus(str, Enum):
    VALID = "valid"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"
    NOT_MEANINGFUL = "not_meaningful"


class WeightBasis(str, Enum):
    CURRENT = "current"  # holding market value / total equity holdings market value
    TARGET = "target"    # user-defined target weights from the Portfolio Builder
    ALLOCATION = "allocation"  # total investment split by allocation % (same maths as TARGET)

    @property
    def label(self) -> str:
        return {
            WeightBasis.CURRENT: "Based on current weights",
            WeightBasis.TARGET: "Target-weighted estimate",
            WeightBasis.ALLOCATION: "Based on your allocation",
        }[self]


@dataclass
class ConstituentFundamentals:
    """One company's fundamentals after vendor fields have been mapped and unit-converted.

    Raw amounts (market_cap, net_income_ttm, book_equity, total_debt) are in
    ``report_currency`` / ``market_currency`` units; ratios are plain decimals
    (ROE 0.15 means 15%). Any field may be None when the vendor does not supply it.
    """

    ticker: str
    # raw amounts
    market_cap: Optional[float] = None
    net_income_ttm: Optional[float] = None
    book_equity: Optional[float] = None
    total_debt: Optional[float] = None
    # vendor ratios
    pe_ttm: Optional[float] = None
    pb: Optional[float] = None
    roe: Optional[float] = None
    debt_to_equity: Optional[float] = None
    eps_ttm: Optional[float] = None
    # metadata
    period_end: Optional[date] = None
    period_basis: str = "TTM"
    report_currency: Optional[str] = None  # currency of the financial statements
    market_currency: Optional[str] = None  # currency of the price / market cap
    sector: Optional[str] = None
    is_financial: bool = False
    source: str = "unknown"
    updated_at: Optional[datetime] = None


@dataclass
class DerivedInputs:
    """Per-constituent unitless inputs and how each was obtained (for traceability)."""

    ticker: str
    earnings_yield: Optional[float] = None
    book_to_market: Optional[float] = None
    debt_to_market: Optional[float] = None
    ey_method: Optional[str] = None
    bm_method: Optional[str] = None
    dm_method: Optional[str] = None
    notes: list[str] = field(default_factory=list)


@dataclass
class Holding:
    ticker: str
    shares: float = 0.0
    price: Optional[float] = None
    target_weight: Optional[float] = None  # decimal or percent, normalized later

    @property
    def market_value(self) -> Optional[float]:
        if self.price is None:
            return None
        return self.shares * self.price


@dataclass
class CoverageResult:
    covered_weight: float
    total_weight: float
    covered: list[str]
    excluded: dict[str, str]  # ticker -> reason

    @property
    def ratio(self) -> float:
        return 0.0 if self.total_weight <= 0 else self.covered_weight / self.total_weight


@dataclass
class MetricResult:
    name: str
    value: Optional[float]
    status: MetricStatus
    coverage_weight: float
    methodology: str
    weight_basis: WeightBasis
    reporting_period: str = ""
    currency: str = ""
    source: str = ""
    updated_at: Optional[datetime] = None
    warnings: list[str] = field(default_factory=list)
    excluded: dict[str, str] = field(default_factory=dict)
    # ticker -> share of the look-through numerator this holding contributes
    contributions: dict[str, float] = field(default_factory=dict)
    unit: str = ""
