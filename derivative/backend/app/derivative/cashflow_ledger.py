"""Dated signed commodity-related cash flows in one explicit currency.

This is an accounting primitive, not a settlement-calendar, FX, or margin
rule engine. Sources and amounts must already come from validated terms.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from .pricing_analytic import _number


CATEGORIES = frozenset({
    "BUSINESS", "EXISTING_PROTECTION", "NEW_STRATEGY", "PREMIUM",
    "FEE", "FUNDING",
})


@dataclass(frozen=True)
class Cashflow:
    flow_id: str
    source_id: str
    payment_date: date
    currency: str
    category: str
    amount: float  # positive is received; negative is paid


@dataclass(frozen=True)
class DatedTotal:
    payment_date: date
    amount: float
    present_value: float


@dataclass(frozen=True)
class CashflowSummary:
    currency: str
    nominal_total: float
    present_value: float
    dated_totals: tuple[DatedTotal, ...]


def validate_cashflows(flows: Sequence[Cashflow]) -> tuple[tuple[Cashflow, ...], str]:
    """Reject ambiguous identity, currency or invalid signed amounts."""
    if not isinstance(flows, (list, tuple)) or not flows:
        raise ValueError("at least one cash flow is required")
    ids: set[str] = set()
    currency: str | None = None
    for flow in flows:
        if not isinstance(flow, Cashflow):
            raise ValueError("cash flow must be a Cashflow record")
        if (not isinstance(flow.flow_id, str) or not flow.flow_id or
                not isinstance(flow.source_id, str) or not flow.source_id):
            raise ValueError("cash flow and source IDs are required")
        if flow.flow_id in ids:
            raise ValueError("duplicate cash flow ID")
        ids.add(flow.flow_id)
        if type(flow.payment_date) is not date:
            raise ValueError("payment_date must be an actual date")
        if not isinstance(flow.currency, str) or not flow.currency:
            raise ValueError("cash flow currency is required")
        if currency is not None and flow.currency != currency:
            raise ValueError("mixed currencies require sourced FX conversion")
        currency = flow.currency
        if flow.category not in CATEGORIES:
            raise ValueError("unknown cash flow category")
        _number("cash flow amount", flow.amount)
    assert currency is not None
    return tuple(flows), currency


def summarize_cashflows(
    flows: Sequence[Cashflow], discount_factors: Mapping[date, float],
) -> CashflowSummary:
    """Group signed flows by actual payment date and discount once."""
    checked, currency = validate_cashflows(flows)
    if not isinstance(discount_factors, Mapping):
        raise ValueError("explicit dated discount factors are required")
    dates = {flow.payment_date for flow in checked}
    if set(discount_factors) != dates:
        raise ValueError("discount factors must match payment dates exactly")
    totals = []
    for payment_date in sorted(dates):
        discount = _number("discount factor", discount_factors[payment_date],
                           positive=True)
        amount = _number("dated amount", math.fsum(
            flow.amount for flow in checked if flow.payment_date == payment_date))
        pv = _number("dated present value", amount * discount)
        totals.append(DatedTotal(payment_date, amount, pv))
    nominal = _number("nominal total", math.fsum(x.amount for x in totals))
    present = _number("present value", math.fsum(x.present_value for x in totals))
    return CashflowSummary(currency, nominal, present, tuple(totals))
