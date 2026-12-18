"""Date-level cash demand from explicitly supplied settlement movements.

Refundable margin and collateral belong here as cash movements, not as
enterprise P&L expenses. This tool does not derive any venue margin rule.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from .pricing_analytic import _number


EVENT_KINDS = frozenset({
    "MARGIN", "COLLATERAL", "VARIATION_MARGIN", "PREMIUM", "FEE", "OTHER",
})


@dataclass(frozen=True)
class LiquidityEvent:
    event_id: str
    source_id: str
    payment_date: date
    currency: str
    kind: str
    amount: float  # positive cash in, negative cash out


@dataclass(frozen=True)
class DatedBalance:
    payment_date: date
    net_movement: float
    closing_balance: float


@dataclass(frozen=True)
class LiquidityNeed:
    currency: str
    initial_cash: float
    peak_external_funding: float
    dated_balances: tuple[DatedBalance, ...]


def calculate_liquidity_need(
    events: Sequence[LiquidityEvent], initial_cash: float,
) -> LiquidityNeed:
    """Return largest negative end-of-day cash balance as funding need."""
    start = _number("initial cash", initial_cash, nonnegative=True)
    if not isinstance(events, (tuple, list)) or not events:
        raise ValueError("dated liquidity movements are required")
    seen: set[str] = set()
    currency = None
    by_date: dict[date, list[float]] = {}
    for event in events:
        if not isinstance(event, LiquidityEvent):
            raise ValueError("each movement must be a LiquidityEvent")
        if (not isinstance(event.event_id, str) or not event.event_id or
                not isinstance(event.source_id, str) or not event.source_id or
                event.event_id in seen):
            raise ValueError("unique event and source IDs are required")
        seen.add(event.event_id)
        if type(event.payment_date) is not date:
            raise ValueError("payment date must be an actual date")
        if not isinstance(event.currency, str) or not event.currency:
            raise ValueError("currency is required")
        if currency is not None and event.currency != currency:
            raise ValueError("mixed currencies require explicit FX conversion")
        currency = event.currency
        if event.kind not in EVENT_KINDS:
            raise ValueError("unknown cash movement kind")
        by_date.setdefault(event.payment_date, []).append(
            _number("cash movement", event.amount))
    balances = []
    cumulative = start
    peak = 0.0
    for payment_date in sorted(by_date):
        movement = _number("dated cash movement", math.fsum(by_date[payment_date]))
        cumulative = _number("closing balance", math.fsum((cumulative, movement)))
        peak = max(peak, -cumulative)
        balances.append(DatedBalance(payment_date, movement, cumulative))
    assert currency is not None
    return LiquidityNeed(currency, start, peak, tuple(balances))
