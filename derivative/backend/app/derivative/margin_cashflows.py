"""Convert sourced collateral balances to refundable dated cash movements.

Required balances come from a separately validated venue or OTC rule. The
adapter does not infer margin rates, intraday calls or eligible collateral.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from .liquidity import LiquidityEvent, LiquidityNeed, calculate_liquidity_need
from .pricing_analytic import _number


@dataclass(frozen=True)
class CollateralRequirement:
    requirement_id: str
    source_id: str
    payment_date: date
    required_balance: float


def schedule_collateral_movements(
    requirements: Sequence[CollateralRequirement], currency: str,
) -> tuple[LiquidityEvent, ...]:
    """Post an increase in required balance; return a decrease."""
    if (not isinstance(requirements, (list, tuple)) or not requirements or
            not isinstance(currency, str) or not currency):
        raise ValueError("dated requirements and currency are required")
    previous_date = None
    previous_balance = 0.0
    seen: set[str] = set()
    movements = []
    for requirement in requirements:
        if not isinstance(requirement, CollateralRequirement):
            raise ValueError("requirement record is required")
        if (not isinstance(requirement.requirement_id, str) or
                not requirement.requirement_id or
                not isinstance(requirement.source_id, str) or
                not requirement.source_id or
                requirement.requirement_id in seen):
            raise ValueError("unique requirement and source IDs are required")
        seen.add(requirement.requirement_id)
        if (type(requirement.payment_date) is not date or
                previous_date is not None and requirement.payment_date <= previous_date):
            raise ValueError("requirement dates must strictly increase")
        balance = _number("required collateral balance",
                          requirement.required_balance, nonnegative=True)
        movement = previous_balance - balance
        if not math.isfinite(movement):
            raise ValueError("collateral movement is not finite")
        movements.append(LiquidityEvent(
            requirement.requirement_id, requirement.source_id,
            requirement.payment_date, currency, "COLLATERAL", movement))
        previous_balance = balance
        previous_date = requirement.payment_date
    return tuple(movements)


def collateral_liquidity_need(
    requirements: Sequence[CollateralRequirement], currency: str, *,
    initial_cash: float,
) -> LiquidityNeed:
    return calculate_liquidity_need(
        schedule_collateral_movements(requirements, currency), initial_cash)
